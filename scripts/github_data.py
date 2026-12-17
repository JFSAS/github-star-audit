"""Read-only public GitHub snapshots. Authentication stays in the collector."""
import gzip
import json
import re
import ssl
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection, RemoteDisconnected
from queue import LifoQueue
from threading import Event, Lock
from urllib.parse import quote, urlsplit
from urllib.request import getproxies, proxy_bypass

HOST = 'api.github.com'
WORKERS = 3


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def pick(row, *keys):
    return {key: row.get(key) for key in keys}


def target_path(target):
    target = target.strip()
    if '://' in target:
        url = urlsplit(target)
        if url.scheme != 'https' or url.netloc.lower() not in ('github.com', 'www.github.com'):
            raise ValueError('仅支持 github.com 的 HTTPS 地址')
        target = url.path
    parts = target.strip('/').split('/')[:2]
    if len(parts) == 2:
        parts[1] = parts[1].removesuffix('.git')
    if not re.fullmatch('[a-zA-Z0-9-]+', parts[0]) or (len(parts) == 2 and
            (parts[1] in ('.', '..') or not re.fullmatch(r'[\w.-]+', parts[1], re.ASCII))):
        raise ValueError('需要 GitHub 用户名、owner/repo 或仓库网址')
    return '/'.join(parts)


class API:
    def __init__(self, budget):
        self.budget = budget
        self.calls = 0
        self.lock = Lock()
        self.stop = Event()
        self.gaps = []
        try:
            auth = subprocess.run(['gh', 'auth', 'token', '--hostname', 'github.com'],
                                  capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            raise ValueError('GitHub CLI 认证超时') from None
        if auth.returncode or not auth.stdout.strip():
            raise ValueError('请先运行 gh auth login --hostname github.com')
        self._headers = {'User-Agent': 'github-star-audit', 'Accept-Encoding': 'gzip',
                         'Authorization': b'Bearer ' + auth.stdout.strip()}
        context = ssl.create_default_context()
        proxy = getproxies().get('https')
        self._pool = LifoQueue(WORKERS)
        for _ in range(WORKERS):
            if proxy and not proxy_bypass(HOST):
                p = urlsplit(proxy if '://' in proxy else 'http://' + proxy)
                if p.scheme != 'http' or not p.hostname or p.username is not None:
                    raise ValueError('HTTPS_PROXY 仅支持无需认证的 HTTP CONNECT 代理')
                conn = HTTPSConnection(p.hostname, p.port or 80, timeout=35, context=context)
                conn.set_tunnel(HOST, 443)
            else:
                conn = HTTPSConnection(HOST, timeout=35, context=context)
            # Sockets open lazily. LIFO keeps sequential REST and GraphQL calls on one socket.
            self._pool.put(conn)

    def close(self):
        self._headers.clear()
        while not self._pool.empty():
            self._pool.get_nowait().close()

    def _reserve(self):
        with self.lock:
            if self.stop.is_set():
                return False
            if self.calls >= self.budget:
                self.gaps.append('请求预算耗尽，未完成部分未知')
                self.stop.set()
                return False
            self.calls += 1
            return True

    def get(self, endpoint, *, query=None, star=False):
        if self.stop.is_set():
            return None
        path = '/' + endpoint.lstrip('/')
        headers = self._headers.copy()
        headers['Accept'] = 'application/vnd.github.star+json' if star else 'application/vnd.github+json'
        body = None
        if query:
            headers['Content-Type'] = 'application/json'
            body = json.dumps({'query': query}).encode()
        conn = self._pool.get()
        try:
            # A server can retire a keep-alive socket between calls. Retry only a
            # stale connection, once, for these read-only operations.
            reused = conn.sock is not None
            redirects = 0
            while self._reserve():
                try:
                    conn.request('POST' if query else 'GET', path, body, headers)
                    with conn.getresponse() as response:
                        data = response.read()
                except (RemoteDisconnected, BrokenPipeError, ConnectionResetError, ssl.SSLEOFError):
                    if not reused:
                        raise
                    conn.close()
                    reused = False
                    continue
                if not query and response.status in (301, 302, 307, 308) and redirects < 3:
                    url = urlsplit(response.getheader('Location', ''))
                    if (url.scheme, url.netloc) not in (('https', HOST), ('', '')) or not url.path.startswith('/'):
                        self.gaps.append(endpoint + ': 拒绝非 GitHub API 重定向')
                        return None
                    path = url.path + ('?' + url.query if url.query else '')
                    redirects += 1
                    continue
                break
            else:
                return None
        except (OSError, HTTPException) as exc:
            conn.close()
            self.gaps.append(f'{endpoint}: {type(exc).__name__}')
            return None
        finally:
            self._pool.put(conn)

        try:
            if response.getheader('Content-Encoding') == 'gzip':
                data = gzip.decompress(data)
            if response.status in (401, 429) or (response.status == 403 and (
                    response.getheader('X-RateLimit-Remaining') == '0' or
                    response.getheader('Retry-After') or b'rate limit' in data.lower())):
                self.stop.set()
                self.gaps.append('认证或限流：已停止后续请求')
            if response.status != 200:
                self.gaps.append(f'{endpoint}: {response.status}')
                return None
            result = json.loads(data)
        except (OSError, EOFError, ValueError):
            self.gaps.append(endpoint + ': 响应无效')
            return None
        if query and result.get('errors'):
            if any(e.get('type') == 'RATE_LIMITED' or 'rate limit' in e.get('message', '').lower()
                   for e in result['errors']):
                self.stop.set()
                self.gaps.append('GraphQL 限流：已停止后续请求')
            if not result.get('data'):
                self.gaps.append(endpoint + ': 无可用数据')
                return None
        return result

    def pages(self, path, limit, *, star=False, events=False):
        rows = []
        for page in range(1, limit + 1):
            join = '&' if '?' in path else '?'
            data = self.get(f'{path}{join}per_page=100&page={page}', star=star)
            if not isinstance(data, list):
                return rows, False
            rows.extend(data)
            # Public event pages can be shorter than 100 even when another page exists.
            if not data or (not events and len(data) < 100):
                return rows, True
        if not events:
            self.gaps.append(path + ': 触及分页上限，可能截断')
        return rows, False


def resolve(api, target, pages):
    name = target_path(target)
    if '/' not in name:
        repos, complete = api.pages(f'users/{name}/repos?type=owner', pages)
        choices = [r['full_name'] for r in repos if not r['fork'] and not r['private']]
        if not complete or len(choices) != 1:
            raise ValueError('无法唯一定位原创仓库，请指定 owner/repo。可见候选：' + ', '.join(choices[:20]))
        name = choices[0]
    repo = api.get('repos/' + name)
    if not repo or repo['private']:
        raise ValueError('无法读取公开仓库，请检查地址、gh 登录状态和配额')
    return pick(repo, 'id', 'full_name', 'created_at', 'stargazers_count', 'forks_count', 'default_branch')


def event_rows(rows, *, actor=None, repo=None):
    events = {}
    for e in rows:
        if not e.get('public', True) or (actor is not None and e['actor']['id'] != actor):
            continue
        if repo is not None and e['repo']['id'] != repo:
            continue
        events[e['id']] = dict(id=e['id'], type=e['type'], at=e['created_at'],
            actor=e['actor']['id'], login=e['actor']['login'], repo=e['repo']['id'], name=e['repo']['name'])
    return list(events.values())


def upstream(api, path, pages):
    branches, complete = api.pages(path + '/branches', pages)
    commits = {}
    for branch in branches:
        head = branch['commit']['sha']
        if head in commits:
            continue
        rows, full = api.pages(path + '/commits?sha=' + head, pages)
        complete &= full
        for c in rows:
            commits[c['sha']] = c['commit']['tree']['sha']
    return commits, complete and bool(commits)


def inspect_fork(api, fork, pages, commits, trees, full):
    path = 'repos/' + fork['full_name']
    branches, complete = api.pages(path + '/branches', pages)
    results = []
    seen = {}
    for b in branches:
        sha = b['commit']['sha']
        if sha not in seen:
            tree = commits.get(sha)
            if tree:
                status = 'upstream'
            else:
                detail = api.get(path + '/commits/' + sha)
                tree = detail['commit']['tree']['sha'] if detail else None
                status = 'same_tree' if tree in trees else 'distinct_tree' if tree and full else 'unknown'
            seen[sha] = dict(sha=sha, tree=tree, status=status)
        results.append(dict(branch=b['name'], **seen[sha]))
    states = {r['status'] for r in results}
    if 'distinct_tree' in states:
        verdict = 'distinct_tree'
    elif not complete or not results or 'unknown' in states:
        verdict = 'unknown'
    else:
        verdict = 'copy'
    return dict(id=fork['id'], name=fork['full_name'], actor=fork['owner']['id'],
                login=fork['owner']['login'], at=fork['created_at'], branches=results, status=verdict)


FIELDS = '''databaseId login createdAt followers{totalCount} following{totalCount}
repositories(first:20,privacy:PUBLIC,ownerAffiliations:[OWNER],orderBy:{field:CREATED_AT,direction:DESC}){
 totalCount nodes{createdAt isFork parent{databaseId nameWithOwner isPrivate}}}
starredRepositories(first:100,orderBy:{field:STARRED_AT,direction:DESC}){
 pageInfo{hasNextPage} edges{starredAt node{databaseId nameWithOwner isPrivate}}}'''


def public_edge(node, at):
    if node and node.get('databaseId') and node.get('isPrivate') is False:
        return dict(repo=node['databaseId'], name=node['nameWithOwner'], at=at)
    return None


def profile(row):
    repos = row.get('repositories')
    starred = row.get('starredRepositories')
    result = dict(created=row['createdAt'], followers=row['followers']['totalCount'],
                  following=row['following']['totalCount'], stars=None, forks=None, only_forks=None)
    if repos and repos.get('nodes') is not None:
        nodes = [n for n in repos['nodes'] if n]
        result['public_repos'] = repos['totalCount']
        result['forks'] = [x for n in nodes if n['isFork'] and
                           (x := public_edge(n.get('parent'), n['createdAt']))]
        result['surveyed'] = len(nodes)
        result['surveyed_forks'] = sum(n['isFork'] for n in nodes)
        if any(not n['isFork'] for n in nodes):
            result['only_forks'] = False
        elif nodes and len(nodes) == repos['totalCount']:
            result['only_forks'] = True
    if starred and starred.get('edges') is not None:
        result['stars'] = [x for e in starred['edges'] if e and
                           (x := public_edge(e.get('node'), e['starredAt']))]
        result['star_limit'] = starred['pageInfo']['hasNextPage']
    return result


def profiles(api, group):
    fields = ['a%d:user(login:%s){%s}' % (i, json.dumps(name), FIELDS)
              for i, (_, name) in enumerate(group)]
    res = api.get('graphql', query='query{' + ' '.join(fields) + '}')
    data = (res or {}).get('data') or {}
    if not data and len(group) > 1 and not api.stop.is_set():
        # Narrow expensive GraphQL batches once; don't retry missing users or rate limits.
        return {k: v for item in group for k, v in profiles(api, [item]).items()}
    rows = {}
    for i, (uid, name) in enumerate(group):
        row = data.get('a%d' % i)
        if row and row['databaseId'] == uid:
            rows[uid] = profile(row)
        else:
            api.gaps.append('用户资料缺失或 ID 不匹配：' + name)
    return rows


def collect(args):
    with closing(API(args.budget)) as api:
        return _collect(api, args)


def _collect(api, args):
    start = now()
    repo = resolve(api, args.target, args.pages)
    path = 'repos/' + repo['full_name']
    raw, _ = api.pages(path + '/events', 3, events=True)
    events = event_rows(raw, repo=repo['id'])
    raw, fork_full = api.pages(path + '/forks?sort=newest', args.pages)
    forks = list({r['id']: r for r in raw if not r['private']}.values())
    if len(forks) > args.limit:
        api.gaps.append('Fork 按最新创建截断')
        forks = forks[:args.limit]
        fork_full = False
    prs, pr_full = api.pages(path + '/pulls?state=all', args.pages)
    issues, issue_full = api.pages(path + '/issues?state=all', args.pages)
    stars, star_full = api.pages(path + '/stargazers', min(args.pages, (args.limit+99)//100), star=True)
    star_full &= len(stars) <= args.limit
    current = [dict(actor=x['user']['id'], login=x['user']['login'], at=x['starred_at'])
               for x in stars[:args.limit] if x.get('user') and x.get('starred_at')]
    star_full &= len({x['actor'] for x in current}) == repo['stargazers_count']
    fork_full &= len(forks) == repo['forks_count']
    commits, full = upstream(api, path, args.pages) if forks else ({}, False)
    trees = set(commits.values())
    with ThreadPoolExecutor(WORKERS) as pool:
        def inspect(f):
            return inspect_fork(api, f, args.pages, commits, trees, full)
        checked = list(pool.map(inspect, forks))
        actors = {x['actor']: x['login'] for x in checked}
        actors.update({e['actor']: e['login'] for e in events if e['type'] == 'WatchEvent'})
        actors.update({x['actor']: x['login'] for x in current})
        people = list(actors.items())[:args.accounts]
        if len(people) < len(actors):
            api.gaps.append('账号截断：依次优先 Fork、近期点星、可见 Star 列表')
        groups = [people[i:i+3] for i in range(0, len(people), 3)]
        info = {uid: d for chunk in pool.map(lambda g: profiles(api, g), groups) for uid, d in chunk.items()}

        def activity(item):
            uid, name = item
            raw = api.get('users/' + quote(name, safe='') + '/events/public?per_page=100')
            activity_rows = event_rows(raw, actor=uid) if isinstance(raw, list) else None
            if raw and not activity_rows:
                api.gaps.append('事件 ID 不匹配：' + name)
                activity_rows = None
            return dict(actor=uid, login=name, events=activity_rows, **info.get(uid, {}))
        users = list(pool.map(activity, people))
    return dict(schema='github-star-audit/v1', start=start, end=now(), repo=repo, events=events,
        current=current, forks=checked, users=users, commits=commits,
        prs=[dict(number=p['number'], author=(p.get('user') or {}).get('login'), merged=p['merged_at'],
                  state=p['state']) for p in {x['number']: x for x in prs}.values()],
        issues=sorted({i['number'] for i in issues if 'pull_request' not in i}),
        coverage=dict(forks=fork_full, history=full, prs=pr_full, issues=issue_full,
                      stargazers=star_full, actors=len(actors), requests=api.calls), gaps=sorted(set(api.gaps)))
