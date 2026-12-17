"""Compute cohort evidence from normalized public snapshots only."""
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from itertools import combinations
from statistics import median


@lru_cache(maxsize=65536)
def seconds(t):
    return int(datetime.fromisoformat(t.replace('Z', '+00:00')).timestamp())


def peak(times):
    """Densest half-open rolling 24h, earliest on ties; one timestamp per actor."""
    timeline = sorted((seconds(t), n) for n, t in times.items())
    lo = start = count = 0
    for hi, (t, _) in enumerate(timeline):
        while t - timeline[lo][0] >= 86400:
            lo += 1
        if hi + 1 - lo > count:
            start, count = lo, hi + 1 - lo
    return [n for _, n in timeline[start:start+count]]


def timelines(users, field, exclude):
    result = {}
    names = {}
    for uid, user in users.items():
        rows = user.get(field)
        if rows is None:
            continue
        entries = {}
        for e in rows:
            if field == 'events' and e['type'] != 'WatchEvent':
                continue
            rid = e['repo']
            if rid != exclude:
                names[rid] = e['name']
                if rid not in entries or e['at'] < entries[rid]:
                    entries[rid] = e['at']
        result[uid] = entries
    return result, names


def rank(group, other, edges, names):
    # A failed fetch is not an empty history. Restrict each denominator to observed accounts.
    group, other = group & edges.keys(), other & edges.keys()
    shared = defaultdict(dict)
    for uid in sorted(group):
        for rid, at in edges[uid].items():
            shared[rid][uid] = at
    control = Counter(rid for uid in other for rid in edges[uid])
    rows = []
    for rid, hits in shared.items():
        if len(hits) < 2:
            continue
        rows.append(dict(repo_id=rid, project=names[rid], url='https://github.com/' + names[rid],
            accounts=len(hits), observed=len(group), share=round(len(hits)/len(group), 5),
            control_hits=control[rid], control_observed=len(other),
            control_share=round(control[rid]/len(other), 5) if other else None,
            earliest=min(hits.values()), latest=max(hits.values()), peak_24h=len(peak(hits)), actors=list(hits)))
    return sorted(rows, key=lambda row: (-row['accounts'], row['project'].lower(), row['repo_id']))


def order(group, times, edges):
    """Use strict timestamp pairs. Equal target times have no reference ordering."""
    counts, comparable, aligned, ties, close = [], 0, 0, 0, 0
    strongest = None
    for a, b in combinations(sorted(group & edges.keys(), key=lambda n: (times[n], n)), 2):
        common = edges[a].keys() & edges[b].keys()
        counts.append(len(common))
        if times[a] == times[b]:
            continue
        same = opposite = 0
        for rid in common:
            x, y = edges[a][rid], edges[b][rid]
            if x == y:
                ties += 1
                continue
            same += x < y
            opposite += x > y
            close += abs(seconds(x)-seconds(y)) <= 300
        total = same + opposite
        comparable += total
        aligned += same
        if total >= 10 and (strongest is None or (max(same, opposite)/total, total) >
                (strongest['consistency'], strongest['n'])):
            strongest = dict(pair=[a, b], same=same, reverse=opposite, n=total, consistency=max(same, opposite)/total)
    return dict(pairs=len(counts), median=median(counts) if counts else None,
                comparable=comparable, same=aligned, ties=ties, within_5min=close, strongest=strongest)


def characteristics(group, users):
    rows = [users[n] for n in group if n in users]
    registrations = sorted((u['created'], u['actor']) for u in rows if u.get('created'))
    near = [[a,b,seconds(t2)-seconds(t1)] for (t1,a),(t2,b) in zip(registrations,registrations[1:])
            if seconds(t2)-seconds(t1) <= 60]
    events = Counter(e['type'] for u in rows for e in (u.get('events') or []))
    return dict(size=len(group), profiles=len(registrations), zero_followers=sum(u.get('followers') == 0 for u in rows),
                only_forks=sum(u.get('only_forks') is True for u in rows),
                fork_known=sum(u.get('only_forks') is not None for u in rows),
                events=dict(events), close_registrations=near,
                registration_days=dict(Counter(t[:10] for t,_ in registrations).most_common(10)))


def analyze(snapshot, min_common):
    target = snapshot['repo']['id']
    users = {u['actor']: u for u in snapshot['users']}
    watches = {}
    for e in snapshot['events']:
        if e['type'] == 'WatchEvent' and e['repo'] == target:
            watches[e['actor']] = max(e['at'], watches.get(e['actor'], ''))
    forks = {f['actor']: f['at'] for f in snapshot['forks']}
    current = {x['actor']: x['at'] for x in snapshot['current']}
    for n, u in users.items():
        for edge in u.get('stars') or []:
            if edge['repo'] == target:
                current[n] = edge['at']
    recent, event_names = timelines(users, 'events', target)
    stars, names = timelines(users, 'stars', target)
    parents, parent_names = timelines(users, 'forks', target)
    # Prefer a complete direct list over a short repository event window.
    direct = {x['actor']: x['at'] for x in snapshot['current']}
    complete = snapshot['coverage']['stargazers'] and len(direct) == snapshot['repo']['stargazers_count']
    sample_time = direct if complete else (watches or current)
    sampled = set(sample_time)
    source = '完整 Star 名单' if complete else ('WatchEvent' if watches else '可见 Star 关系')
    ref_source = 'Fork'
    ref_time = forks
    fork_peak = peak(forks)
    burst = fork_peak
    if len(burst) < 5:
        ref_source, ref_time = source, sample_time
        burst = peak(ref_time)
    refs = {n for n in burst if recent.get(n)}
    scores, linked = {}, set()
    for n, projects in recent.items():
        peers = refs - {n}
        if len(refs) < 5 or not users[n]['events']:
            continue
        score = median(len(projects.keys() & recent[p].keys()) for p in peers)
        scores[n] = score
        events = users[n]['events']
        if score >= min_common and len(events) >= 10 and all(
                e['type'] in ('WatchEvent','ForkEvent') for e in events):
            linked.add(n)
    cohort = sampled & linked
    control = (sampled & scores.keys()) - cohort
    confirmed = linked & current.keys()
    linked_forks = linked & forks.keys()
    daily = defaultdict(Counter)
    for n, at in sample_time.items():
        daily[at[:10]]['sample'] += 1
        daily[at[:10]]['scored'] += n in scores
        daily[at[:10]]['linked'] += n in cohort
    for n, at in forks.items():
        daily[at[:10]]['forks'] += 1
    groups = dict(recent=cohort, control=control, confirmed=confirmed, linked_forks=linked_forks,
                  reference=refs, sample=sampled, current=set(current), linked=linked, fork_peak=fork_peak)
    rankings = dict(shared_stars=rank(cohort, control, stars, names),
                    confirmed_stars=rank(confirmed, (current.keys() & scores.keys())-confirmed, stars, names),
                    shared_forks=rank(cohort, control, parents, parent_names),
                    all_stars=rank(sampled, set(), stars, names),
                    recent_events=rank(cohort if cohort else sampled, control if cohort else set(), recent, event_names),
                    fork_group=rank(linked_forks, (forks.keys() & scores.keys())-linked_forks, parents, parent_names))
    days = {k:dict(v) for k,v in sorted(daily.items())}
    ranges = [ref_time[n] for n in burst]
    return dict(min_common=min_common, source=source, ref_source=ref_source,
        peak=dict(size=len(burst), start=min(ranges, default=None), end=max(ranges, default=None), actors=burst),
        groups={k:sorted(v) for k,v in groups.items()}, scores=scores, daily=days,
        star_coverage={k:len(v & stars.keys()) for k,v in groups.items()},
        activity={k:characteristics(groups[k], users) for k in
                  ('recent','control','confirmed','reference','linked_forks','fork_peak','sample')},
        ordering=dict(stars=order(cohort, sample_time, recent), control=order(control, sample_time, recent),
                      forks=order(linked_forks, forks, parents),
                      visible=order(cohort or sampled, sample_time, stars),
                      visible_control=order(control, sample_time, stars) if cohort else None),
        rankings=rankings)
