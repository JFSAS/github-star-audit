"""Single-repository investigation with aggregate charts and linked evidence."""
from collections import Counter

from network import seconds


def ratio(n, total):
    return f'{n:,}/{total:,}（{n/total:.1%}）' if total else '未知'


def bar(n, high):
    return '`' + '█' * max(1, round(n/high*16)) + '`' if n else '—'


def timeline(a, metric, charts):
    rows = [(day, d) for day,d in a['daily'].items() if d.get(metric)]
    if not rows:
        return ['无可用时间记录。']
    star = metric == 'sample'
    high = max(d[metric] for _,d in rows)
    lines = [charts.timeline(metric, a['daily']), ''] if charts else []
    if len(rows)>14:
        rows = sorted(sorted(rows, key=lambda r:-r[1][metric])[:10])
        lines += ['下表按人数取最高的 10 个活跃日，按时间排列。', '']
    titles = ['日期（UTC）','可见点星账号','已评分','关联候选','候选占已评分'] if star else ['日期（UTC）','新增可见 Fork']
    if not charts:
        titles.append('人数分布')
    lines += ['| '+' | '.join(titles)+' |', '|---|'+'---:|'*(len(titles)-1)]
    for day,d in rows:
        cells = [day,str(d[metric])]
        if star:
            n,k = d.get('scored',0),d.get('linked',0)
            cells.extend([str(n), str(k) if n else '—', f'{k/n:.1%}' if n else '—'])
        if not charts:
            cells.append(bar(d[metric],high))
        lines.append('| '+' | '.join(cells)+' |')
    return lines


def activity(group, users):
    rows = [users[n] for n in group if n in users]
    active = [u for u in rows if u.get('events')]
    only = sum(all(e['type'] in ('WatchEvent','ForkEvent') for e in u['events']) for u in active)
    pushes = sum(any(e['type']=='PushEvent' for e in u['events']) for u in active)
    return len(active),only,pushes


def forks(s, a, users, charts):
    ids = set(a['groups']['fork_peak'])
    window = [f for f in s['forks'] if f['actor'] in ids]
    if not window:
        return ['## 二、Fork 增长与账号画像', '', '未取得可比较的公开 Fork 记录。']
    start,end = min(f['at'] for f in window),max(f['at'] for f in window)
    hours, rest = divmod(seconds(end)-seconds(start),3600)
    lines = [f'## 二、最密集的 24 小时内有 {len(ids)} 个账号 Fork', '',
             f'从 {start} 到 {end}，首尾相隔 {hours} 小时 {rest//60} 分钟。该窗口占已查 Fork 的 **{ratio(len(window),len(s["forks"]))}**。', '']
    lines += timeline(a,'forks',charts)
    profile = a['activity']['fork_peak']
    events = profile['events']
    available,only,push = activity(ids,users)
    checked = sum(f['status']!='unknown' for f in window)
    copies = sum(f['status']=='copy' for f in window)
    lines += ['', '### 这批 Fork 账号有什么特征？', '', '| 检查项 | 结果 |', '|---|---:|',
              f"| 公开仓库全为 Fork / 可判定 | {ratio(profile['only_forks'],profile['fork_known'])} |",
              f'| 所有公开分支可对应上游 / 可判定 | {ratio(copies,checked)} |',
              f"| 无关注者 / 资料可查 | {ratio(profile['zero_followers'],profile['profiles'])} |",
              f'| 公开活动仅有 Star、Fork / 有事件 | {ratio(only,available)} |',
              f'| 有公开 Push / 有事件 | {ratio(push,available)} |']
    if events:
        stars,forks_n = events.get('WatchEvent',0),events.get('ForkEvent',0)
        lines += ['', f'在这批账号最近的 {sum(events.values()):,} 条公开事件中，有 {stars:,} 次 Star、{forks_n:,} 次 Fork、'
                  f"{events.get('PushEvent',0):,} 次 Push、{events.get('PullRequestEvent',0):,} 次 PR 事件。"]
    return lines


def stars(s, a, users, charts):
    sample = a['groups']['sample']
    scored = len(a['groups']['recent'])+len(a['groups']['control'])
    lines = ['## 三、Star 的时间分布和注册时间', '',
             f"来源：{a['source']}，共 {len(sample)} 人，{scored} 人可评分，{len(sample)-scored} 人未评分。"
             '按 UTC 汇总，每个账号只计一次，不是每日净增曲线。']
    if a['source']=='WatchEvent':
        times = [e['at'] for e in s['events']]
        lines.append(f'最近 {len(times)} 条仓库事件覆盖 {min(times)} 至 {max(times)}，首尾日可能不完整。')
    lines += [''] + timeline(a,'sample',charts)
    key = 'recent' if a['groups']['recent'] else 'sample'
    x = a['activity'][key]
    available,only,push = activity(a['groups'][key],users)
    label = '点星候选组' if key=='recent' else '点星样本'
    lines += ['', f"{label}中，无关注者 {ratio(x['zero_followers'],x['profiles'])}。有公开活动的 {available} 人里，"
              f'{push} 人有 Push，{only} 人只有 Star 或 Fork。仅凭零关注者或无公开提交不能判断账号性质。']
    pairs = x['close_registrations']
    if pairs:
        lines += ['', '### 注册时间相差不超过一分钟的账号示例', '',
                  '| 账号 A / 注册时间 | 账号 B / 注册时间 | 相差 | 共同点星的其他项目 |', '|---|---|---:|---:|']
        for left,right,gap in sorted(pairs,key=lambda row:row[2])[:5]:
            x,y = users[left],users[right]
            common = '未知'
            if x.get('stars') is not None and y.get('stars') is not None:
                common = len(({e['repo'] for e in x['stars']} & {e['repo'] for e in y['stars']}) - {s['repo']['id']})
            lines.append(f"| [{x['login']}](https://github.com/{x['login']}) · {x['created']} | "
                         f"[{y['login']}](https://github.com/{y['login']}) · {y['created']} | {gap} 秒 | {common} |")
    return lines


def leaderboard(a, top, charts):
    ranks = a['rankings']
    source,scope = 'shared_stars','点星候选组'
    if not ranks[source]:
        source,scope = 'all_stars','全部点星样本'
    if not ranks[source]:
        source = 'recent_events'
        scope = ('点星候选组' if a['groups']['recent'] else '全部点星样本') + '的历史事件'
    rows = ranks[source]
    lines = ['### 这批账号还共同给哪些项目点了 Star？','']
    if not rows:
        return lines+['没有可列出的共同目标（至少两人）。列表缺失不等于没有其他点星。']
    lines += [f"范围为**{scope}**，{rows[0]['observed']} 人列表可查，共 {len(rows):,} 个项目至少两人点星。"
              '按账号和仓库数字 ID 去重，排除被查仓库。分母是本组列表可查人数，不是上榜仓库的 Star 总数。','']
    if source != 'shared_stars':
        lines += ['这不是异常项目名单。历史事件也不能证明账号仍在点星。','']
    rows = rows[:top]
    if charts:
        lines += [charts.ranking(rows,scope),'']
    lines += ['| 项目 | 共同点星账号数 | 组内占比 | 其他可评分账号 | 24h 峰值 | 日期范围（UTC） |',
              '|---|---:|---:|---:|---:|---|']
    for r in rows:
        control = ratio(r['control_hits'],r['control_observed']) if r['control_observed'] else '—'
        count = str(r['accounts']) if charts else f"{bar(r['accounts'],rows[0]['accounts'])} {r['accounts']}"
        lines.append(f"| [{r['project']}]({r['url']}) | {count} | {r['accounts']/r['observed']:.1%} | {control} | "
                     f"{r['peak_24h']} | {r['earliest'][:10]} 至 {r['latest'][:10]} |")
    return lines + ['', f'[完整共同点星榜]({source}.csv)。共同兴趣和推荐渠道也会造成重合，不能据此认定上榜项目参与买量。']


def network(s, a, users, top, charts):
    groups = a['groups']
    ordering = a['ordering']
    lines = ['## 四、跨项目账号关联', '',
             f"核查 {len(users):,} 个账号，取得 {sum(len(u.get('stars') or []) for u in users.values()):,} 条可见 Star 关系、"
             f"{sum(len(u.get('forks') or []) for u in users.values()):,} 条可确认父仓库的 Fork 关系、"
             f"{sum(len(u.get('events') or []) for u in users.values()):,} 条近期公开事件。", '',
             f"以 {a['ref_source']} 最密集的 24 小时为参照窗口，{a['peak']['size']} 人中有 {len(groups['reference'])} 人可用。"
             '逐人排除本人及被查项目，计算与各参照账号共同点星目标数的中位数。']
    if len(groups['reference'])<5:
        lines += ['', '**有效参照不足 5 人，未评分。** 下方只描述可见样本，不把未评分写作零异常。']
    if groups['recent']:
        lines += ['', '| 指标 | 关联候选组 | 其他可评分点星账号 |', '|---|---:|---:|']
        stats = []
        for key,kind in [('recent','visible'),('control','visible_control')]:
            group = groups[key]
            scores = [a['scores'][n] for n in group]
            bounds = '—' if not scores else f'{min(scores):g}–{max(scores):g}' if min(scores)!=max(scores) else f'{min(scores):g}'
            available,only,_ = activity(group,users)
            med = ordering[kind]['median']
            stats.append([len(group),bounds,'—' if med is None else f'{med:g}',ratio(only,available)])
        for title,left,right in zip(['点星样本人数','与参照组共同点星数的中位数范围（事件）','组内两两共同点星项目数中位数（列表）','仅 Star、Fork 活动 / 有事件'],*stats):
            lines.append(f'| {title} | {left} | {right} |')
        extra = len(set(groups['confirmed'])-set(groups['recent']))
        if extra:
            lines += ['', f'沿其他来源另核实 {extra} 个样本外候选仍有可见 Star 关系。不同来源按数字账号 ID 去重。']
    lines += ['']+leaderboard(a,top,charts)+['','### 跨项目操作顺序是否固定？','']
    for label,o in [('候选组可见 Star 列表' if groups['recent'] else '全部样本可见 Star 列表',ordering['visible']),
                    ('关联 Fork 的其他上游',ordering['forks'])]:
        if not o['pairs']:
            continue
        lines.append(f"- {label}：{o['pairs']:,} 对账号，共同目标数中位数 {o['median']:g}。同序 / 可比较次数为 "
                     f"{ratio(o['same'],o['comparable'])}，其中可比较记录中间隔不超过五分钟的有 {o['within_5min']:,} 次。")
    lines.append('每个账号对在每个其他仓库计一次，排除同秒记录。比较并不独立，整体接近一半也不能排除局部协同。')
    return lines


def development(s, a, top):
    counts = Counter(f['status'] for f in s['forks'])
    authors = Counter(p['author'] for p in s['prs'] if p['author'])
    owner = s['repo']['full_name'].lower().split('/')[0]
    internal = sum(n for name,n in authors.items() if name.lower()==owner)
    lines = ['## 五、这些 Fork 有没有实际开发？', '',
             f"核查 {len(s['forks'])} 个 Fork 的 {sum(len(f['branches']) for f in s['forks']):,} 个公开分支，"
             f"与 {len(s['commits']):,} 个可见上游提交比对。{counts['copy']} 个 Fork 与上游版本一致，"
             f"{counts['distinct_tree']} 个存在不同文件树，{counts['unknown']} 个无法判定。", '',
             f"可见 PR 来自 {len(authors)} 个已知账号，仓库所有者同名账号提交 {internal} 个。"
             '副本不排除曾贡献代码或私下开发。文件树不同还应区分代码、配置、同步和上游历史改写。']
    changed = [f for f in s['forks'] if f['status']=='distinct_tree']
    if changed:
        lines += ['', '不同文件树示例：', '']
        for f in changed[:10]:
            head = next(b for b in f['branches'] if b['status']=='distinct_tree')
            lines.append(f"- [{f['name']}](https://github.com/{f['name']}/commit/{head['sha']})："
                         f"`{head['sha'][:10]}`，同名作者在上游提交 {authors[f['login']]} 个 PR。")
    if a['rankings']['fork_group']:
        lines += ['', '### 关联 Fork 账号还共同 Fork 了哪些上游？', '', '| 项目 | 共同账号 / 可查人数 |','|---|---:|']
        for row in a['rankings']['fork_group'][:top]:
            lines.append(f"| [{row['project']}]({row['url']}) | {ratio(row['accounts'],row['observed'])} |")
    return lines


def report(s, a, top, charts=None):
    repo,g,cov = s['repo'],a['groups'],s['coverage']
    name = repo['full_name']
    api = 'https://api.github.com/repos/'+name
    users = {u['actor']:u for u in s['users']}
    n = len(g['confirmed'])
    if not a['scores']:
        verdict = '参照或活动记录不足，默认规则未评分。不能据此排除或认定刷量。'
    elif len(g['recent'])>=2 and a['rankings']['shared_stars']:
        verdict = '一批账号反复给相同项目点星，存在集中操作迹象，值得进一步核查。'
    elif g['linked']:
        verdict = '有账号满足筛选条件，但尚不足以确认近期点星群体存在批量操作。'
    else:
        verdict = '可评分样本未发现符合条件的群体，不能排除观察范围外的活动。'
    lines = [f'# [{name}](https://github.com/{name}) · Star 与 Fork 调查报告', '',
             f'**判断：{verdict}**','']
    if n:
        scale = f"占采集时 Star 总数的 {n/repo['stargazers_count']:.2%}，" if repo['stargazers_count'] else ''
        lines += [f'核实 **{n} 个关联账号**仍有可见 Star 关系，{scale}这是可核实的关联规模，不是刷量比例。','']
    lines += ['## 一、项目基本情况','',f"核查日期：{s['start'][:10]}。时间均为 UTC，计数以采集期间为准。",'',
              '| 指标 | 核查结果 |','|---|---:|',f"| 创建时间 | {repo['created_at'][:10]} |",
              f"| Star | {repo['stargazers_count']:,} |",f"| Fork | {repo['forks_count']:,} |",
              f"| 历史 PR（可见） | {len(s['prs'])} |",f"| 已合并 PR | {sum(bool(x['merged']) for x in s['prs'])} |",
              f"| 历史 Issue（不含 PR） | {len(s['issues'])} |",
              f"| 文件树不同的 Fork | {sum(f['status']=='distinct_tree' for f in s['forks'])} |",
              f"| 关联 Fork 账号 | {len(g['linked_forks']) if a['scores'].keys() & {f['actor'] for f in s['forks']} else '未评分'} |",
              f"| 仍有可见 Star 关系的候选账号 | {n if a['scores'].keys() & set(g['current']) else '未评分'} |",'',
              f'来源：[仓库]({api}) · [Fork]({api}/forks?per_page=100) · [PR]({api}/pulls?state=all) · [公开事件]({api}/events?per_page=100)。','']
    lines += forks(s,a,users,charts)+['']+stars(s,a,users,charts)+['']+network(s,a,users,top,charts)+['']+development(s,a,top)
    missing = [label for k,label in [('stargazers','点星名单'),('forks','Fork 列表'),('history','上游历史'),('prs','PR'),('issues','Issue')] if not cov[k]]
    lines += ['', '## 六、最终判断与证据边界', '',
              '**公开记录不能证明作者买量。** 无法从公开互动确认实际控制人、付款、知情情况或私有活动。推广、推荐和自动归档也可能造成聚集。','',
              f"筛选条件为共同目标数中位数至少 {a['min_common']}、近期至少 10 条事件且仅 Star/Fork。其他可评分者不等于已确认真人。筛选和排名数据部分重合，并非独立验证。",'',
              f"扩展 {len(users)}/{cov['actors']} 个账号。每人最多 100 条近期事件、100 个可见点星目标、20 个公开自有仓库。"
              f"未确认完整或不适用：{'、'.join(missing) or '无'}。采集缺口 {len(s['gaps'])} 项。事件不代表仍在点星，未出现在列表中也不代表从未点星。"]
    return '\n'.join(lines)+'\n'
