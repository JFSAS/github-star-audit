"""Render an evidence-first investigation, without inferring intent or identities."""
from collections import Counter
from network import seconds


def ratio(n, total):
    return f'{n:,}/{total:,}（{n/total:.1%}）' if total else '未知'


def table(rows, top):
    if not rows:
        return ['没有可列出的共同目标（至少两人），缺数不作零处理。']
    lines = ['| 项目 | 共同账号 / 可查人数 | 对照组 | 24h 峰值人数 | 最早至最晚（UTC） |',
             '|---|---:|---:|---:|---|']
    for row in rows[:top]:
        share = ratio(row['accounts'], row['observed'])
        control = ratio(row['control_hits'], row['control_observed']) if row['control_observed'] else '—'
        lines.append(f"| [{row['project']}]({row['url']}) | {share} | {control} | {row['peak_24h']} | "
                     f"{row['earliest'][:10]} 至 {row['latest'][:10]} |")
    return lines


def leaderboard(a, top):
    r, g, coverage = a['rankings'], a['groups'], a['star_coverage']
    rows = r['shared_stars']
    lines = ['## 二、这批账号还共同给哪些项目点了 Star？', '',
             f"近期候选组的 Star 列表可查 {coverage['recent']}/{len(g['recent'])} 人，对照组可查 {coverage['control']}/{len(g['control'])} 人。"
             '每人最近最多 100 个可见目标，以账号和仓库数字 ID 去重，排除被查项目。', '']
    if rows:
        first = rows[0]
        lines.append(f"至少两人共同点星的其他项目有 **{len(rows):,} 个**，以下按共同人数列前 {min(len(rows),top)} 个。")
        if first['control_observed']:
            delta = 100*(first['share'] - first['control_share'])
            lines.append(f"排在第一的 **{first['project']}**，候选组与对照组可见比例相差 {delta:+.1f} 个百分点。"
                         '这里的分母是各组列表可查人数，不是该项目总 Star 数。')
    elif r['all_stars']:
        rows = r['all_stars']
        lines.append('**候选组无可列结果。以下仅为全部点星样本的共同项目，不代表异常群体。**')
    else:
        rows = r['recent_events']
        scope = '候选组' if g['recent'] else '全部点星样本'
        lines.append(f'**可见 Star 列表未形成榜单。以下仅为{scope}的历史 WatchEvent，不代表仍在点星。**')
    return lines + [''] + table(rows,top) + ['',
        '共同兴趣、平台推荐、同一推广渠道都能造成重合。榜单展示账号行为，不能据此认定上榜项目购买了 Star。']


def timing(s, a, users):
    p = a['peak']
    times = [e['at'] for e in s['events']]
    lines = ['## 三、增长集中在哪段时间？', '']
    if p['size']:
        h, rem = divmod(seconds(p['end']) - seconds(p['start']), 3600)
        lines.append(f"最密集的滚动 24 小时窗口里，**{p['size']} 个账号**发生了 {a['ref_source']} 行为。"
                     f"从 {p['start']} 到 {p['end']}，首尾相距 {h} 小时 {rem//60} 分钟。")
        if a['ref_source'] == 'Fork':
            burst_ids = set(p['actors'])
            statuses = Counter(f['status'] for f in s['forks'] if f['actor'] in burst_ids)
            lines.append(f"这段时间的 Fork 中，{statuses['copy']} 个与上游公开版本一致，"
                         f"{statuses['distinct_tree']} 个文件树不同，{statuses['unknown']} 个未知。")
    else:
        lines.append('缺少带时间的有效样本，无法确定增长窗口。')
    if times:
        lines.append(f"仓库最近可见 {len(times)} 条事件，覆盖 {min(times)} 至 {max(times)}。首尾日可能不完整。")
    lines += ['', f"点星样本来源：{a['source']}。同一账号只计最近一次，按 UTC 自然日汇总；不是完整净增曲线。", '',
              '| 日期 | 点星样本 | 可评分 | 关联候选 | 候选 / 可评分 | 新增 Fork（可见） |',
              '|---|---:|---:|---:|---:|---:|']
    for day, d in a['daily'].items():
        k, v = d.get('linked',0), d.get('scored',0)
        fraction = f'{k/v:.1%}' if v else '—'
        if 'sample' in d:
            lines.append(f"| {day} | {d['sample']} | {v} | {k} | {fraction} | {d.get('forks',0)} |")
        else:
            lines.append(f"| {day} | — | — | — | — | {d['forks']} |")
    lines += ['', '## 四、账号画像与注册时间', '',
              '| 组别 | 人数 | 零关注者 / 资料可查 | 全为 Fork / 可判定 | 近期事件数 | 非 Star/Fork 事件 |',
              '|---|---:|---:|---:|---:|---:|']
    for k, label in [('reference','窗口参照组'),('recent','近期点星候选'),('control','其他可评分点星账号'),('confirmed','可见 Star 关系候选'),('linked_forks','Fork 候选')]:
        x = a['activity'][k]
        total = sum(x['events'].values())
        other = total - x['events'].get('WatchEvent',0) - x['events'].get('ForkEvent',0)
        lines.append(f"| {label} | {x['size']} | {ratio(x['zero_followers'],x['profiles'])} | "
                     f"{ratio(x['only_forks'],x['fork_known'])} | {total:,} | {other:,} |")
    lines += ['', '各组有重叠，不能相加。仅 Star/Fork 是筛选条件，不算第二份独立证据。']
    active = a['activity']['confirmed']['events']
    if active:
        lines.append(f"有可见 Star 关系的候选账号共留下 {sum(active.values()):,} 条近期公开事件："
                     f"{active.get('WatchEvent',0):,} 次点星、{active.get('ForkEvent',0):,} 次 Fork。")
    pairs = a['activity']['recent']['close_registrations']
    if pairs:
        lines += ['', '近期候选按注册时间排序，以下为相邻注册时间相差不超过一分钟的例子（最多五对）。单看时间接近不足以归因。', '',
                  '| 账号 A / 注册时间 | 账号 B / 注册时间 | 相差 | 共同点星的其他项目 |', '|---|---|---:|---:|']
        for left, right, gap in sorted(pairs, key=lambda r:r[2])[:5]:
            def display(u):
                return f"[{u['login']}](https://github.com/{u['login']}) · {u['created']}"
            x,y = users[left],users[right]
            common = '未知'
            if x.get('stars') is not None and y.get('stars') is not None:
                common = len(({e['repo'] for e in x['stars']} & {e['repo'] for e in y['stars']}) - {s['repo']['id']})
            lines.append(f'| {display(x)} | {display(y)} | {gap} 秒 | {common} |')
    return lines


def sequence(a):
    lines = ['## 五、跨项目操作顺序是否固定？', '',
             '| 范围 | 账号对数 | 共同目标数中位数 | 同序 / 可比较次数 | 其他目标同秒次数 |',
             '|---|---:|---:|---:|---:|']
    for key,label in [('stars','候选点星事件'),('control','对照点星事件'),('forks','候选 Fork 的其他上游')]:
        o = a['ordering'][key]
        lines.append(f"| {label} | {o['pairs']:,} | {o['median'] if o['pairs'] else '—'} | "
                     f"{ratio(o['same'],o['comparable'])} | {o['ties']} |")
    lines += ['', '顺序按“账号对 × 其他仓库”计数，排除任一端同秒的情况；这些比较并不独立。这里用近期事件，而不是第二节的 Star 列表。']
    o = a['ordering']['stars']
    if not o['comparable']:
        lines.append('没有足够的可比较点星记录，不能判断顺序。')
    elif abs(o['same']/o['comparable'] - .5) <= .05:
        lines.append('总体同序与逆序接近各半，未见整个候选组保持统一顺序。这不排除小群体协同，也不能证明使用了随机调度。')
    if o['strongest']:
        best = o['strongest']
        lines.append(f"在至少有 10 个其他可比较项目的账号对中，顺序最一致的一对有 {best['same']} 次同序、"
                     f"{best['reverse']} 次逆序。这是事后选出的极值，不能代表全体。")
    return lines


def development(s, a, top):
    counts = Counter(f['status'] for f in s['forks'])
    authors = Counter(p['author'] for p in s['prs'] if p['author'])
    owner = s['repo']['full_name'].split('/')[0]
    internal = sum(n for name,n in authors.items() if name.lower()==owner.lower())
    lines = ['## 六、Fork 之后有没有实际开发？', '',
             f"检查了 {len(s['forks'])} 个 Fork 的 {sum(len(f['branches']) for f in s['forks'])} 个公开分支，"
             f"与 {len(s['commits'])} 个可见上游提交比对。**{counts['copy']} 个**与上游版本一致，"
             f"**{counts['distinct_tree']} 个**存在不同文件树，**{counts['unknown']} 个**无法判定。", '',
             f"可见 PR 来自 {len(authors)} 个已知账号，其中与仓库所有者同名的账号提交 {internal} 个。"
             '未合并不等于没有贡献，复制仓库也可能仅为保存版本或本地开发。']
    changed = [f for f in s['forks'] if f['status']=='distinct_tree']
    if changed:
        lines += ['', '文件树不同的例子（最多十个；还需排除历史改写、同步与仅配置修改）：', '']
        for f in changed[:10]:
            head = next(b for b in f['branches'] if b['status']=='distinct_tree')
            lines.append(f"- [{f['name']}](https://github.com/{f['name']}/commit/{head['sha']})："
                         f"`{head['sha'][:10]}`，同名作者在上游提交 {authors[f['login']]} 个 PR。")
    lines += ['', '### 这些关联 Fork 账号还共同 Fork 了哪些上游？', '',
              '每人最多查看最近 20 个公开自有仓库，只计能解析父仓库 ID 的关系。']
    return lines + [''] + table(a['rankings']['fork_group'],top)


def report(s, a, top):
    repo, g, cov = s['repo'], a['groups'], s['coverage']
    name = repo['full_name']
    api = 'https://api.github.com/repos/' + name
    users = {u['actor']:u for u in s['users']}
    n = len(g['confirmed'])
    scored = len(g['recent']) + len(g['control'])
    if not scored:
        verdict = '可用于跨项目比较的样本不足，无法判断是否存在批量互动。'
    elif not g['linked']:
        verdict = '本次筛选没有找到符合条件的账号，不能据此排除批量互动。'
    elif len(g['recent']) >= 2 and a['rankings']['shared_stars']:
        verdict = '发现一批反复给相同项目点星的账号，值得核查是否存在集中操作。'
    else:
        verdict = '观察到符合筛选条件的账号，但近期点星群体的共同目标证据有限。'
    date = s['start'][:10] if s['start'][:10]==s['end'][:10] else s['start']+' 至 '+s['end']
    lines = [f'# [{name}](https://github.com/{name}) · Star 与 Fork 调查报告', '',
             f'**判断：{verdict}**', '',
             f"本次核查覆盖 {len(users)} 个账号。{len(g['sample'])} 个点星样本中，{scored} 个可评分，"
             f"其中 **{len(g['recent'])} 个**满足关联筛选；其余未评分 {len(g['sample'])-scored} 个。", '',
             f"沿 Fork 和点星记录交叉追溯，去重后核实 **{n} 个关联账号**在采集期间仍有可见 Star 关系。"
             f"与仓库 Star 计数相比为 {ratio(n,repo['stargazers_count'])}。**这是可核实的关联规模，不是刷量比例。**" if n else
             '未能确认候选账号仍有可见 Star 关系，不据此估算刷量比例。', '',
             '## 一、项目基本情况', '', f'核查日期：{date}。时间均为 UTC，以下为采集时可见数据。', '',
             '| 指标 | 结果 |','|---|---:|', f"| 创建时间 | {repo['created_at'][:10]} |",
             f"| [Star]({api}) | {repo['stargazers_count']:,} |", f"| [Fork]({api}/forks?per_page=100) | {repo['forks_count']:,} |",
             f"| [全部状态 PR]({api}/pulls?state=all) / 已合并 | {len(s['prs'])} / {sum(bool(x['merged']) for x in s['prs'])} |",
             f"| [非 PR Issue]({api}/issues?state=all) | {len(s['issues'])} |",
             f"| 关联 Fork 账号 / 已查 Fork | {len(g['linked_forks'])} / {len(s['forks'])} |",
             f"| 已核实可见 Star 关系（含非候选） | {len(g['current'])} |", '']
    lines += leaderboard(a,top) + [''] + timing(s,a,users) + [''] + sequence(a) + [''] + development(s,a,top)
    if 'baseline' in a:
        b = a['baseline']
        lines += ['', '## 七、与历史案例对照', '',
                  f"| 可见样本 | 本次 | {b.get('project') or '历史快照'} · {b.get('date') or '日期未知'} |",'|---|---:|---:|',
                  f"| 检查的 Fork | {len(s['forks'])} | {b.get('forks') if b.get('forks') is not None else '未知'} |",
                  f"| 全部状态 PR | {len(s['prs'])} | {b.get('prs') if b.get('prs') is not None else '未知'} |",
                  f"| 近期点星事件账号 | {len({e['actor'] for e in s['events'] if e['type']=='WatchEvent'})} | {b.get('watches') if b.get('watches') is not None else '未知'} |",
                  f"| 直接样本去重账号 | {b['now']} | {b['then']} |", '',
                  f"按数字账号 ID 核对，两个样本重合 **{len(b['shared'])} 人**。仅比较直接采集的点星和 Fork 账号，窗口不同，不能判定是否由同一批人控制。"]
    incomplete = [label for k,label in [('stargazers','完整点星名单'),('forks','Fork 列表'),('history','上游历史'),('prs','PR'),('issues','Issue')] if not cov[k]]
    lines += ['', '## 最终判断与证据边界', '',
              f"- **近期点星关联**：{len(g['recent'])} 名候选，共有 {len(a['rankings']['shared_stars']):,} 个至少两人点星的其他项目。",
              f"- **Fork 关联**：{len(g['linked_forks'])} 个账号符合行为筛选。与点星候选有交集，两项不能相加。",
              '- **能否认定作者买量？不能。** 公开行为无法识别付款、控制人或作者是否知情；发布推广、自动归档等也可能造成集中活动。', '',
              f"**方法**：取最密集的 24 小时 {a['ref_source']} 窗口，其中 {len(g['reference'])} 人有其他点星事件。至少 5 个有效参照才评分。"
              f"每人最多 100 条近期公开事件，排除自己和被查仓库后，与参照成员逐对计算共同点星项目数；中位数至少 {a['min_common']}、"
              '近期至少 10 条事件且只有 Star/Fork 才列入候选。对照组是其他可评分点星账号。选组与排名数据部分重合，不是独立检验。', '',
              f"**覆盖**：扩展 {len(users)}/{cov['actors']} 个账号。未确认完整或不适用：{'、'.join(incomplete) or '无'}。"
              f"[公开事件]({api}/events?per_page=100) 只代表历史活动，近期列表未出现不代表从未点星。采集缺口 {len(s['gaps'])} 项，详见 `snapshot.json` 的 `gaps`。", '',
              '**附件**：[近期候选完整榜](shared_stars.csv) · [可见关系候选榜](confirmed_stars.csv) · [全样本榜](all_stars.csv) · [历史事件榜](recent_events.csv) · [共同 Fork 榜](fork_group.csv)。`analysis.json` 保留分组和仓库对应的账号 ID，原始明细仅供本地复核。']
    return '\n'.join(lines)+'\n'
