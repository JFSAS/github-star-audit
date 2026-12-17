#!/usr/bin/env python3
"""GitHub Star/Fork public evidence audit, online or from an immutable snapshot."""
import argparse
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from github_data import collect
from network import analyze
from report import report


def load(path):
    with path.open(encoding='utf-8') as fp:
        return json.load(fp)


def actor_ids(s):
    if s.get('schema') == 'github-star-audit/v1':
        return ({x['actor'] for x in s['forks'] + s['current']} |
                {e['actor'] for e in s['events'] if e['type'] == 'WatchEvent'})
    if 'recent_star_events' in s and 'forks' in s:
        return ({e['actor_id'] for e in s['recent_star_events']} |
                {f['owner']['id'] for f in s['forks']})
    raise ValueError('历史对照需要本 Skill 的 snapshot.json 或带数字账号 ID 的旧版 Star/Fork evidence.json')


def comparison(s, previous, prior):
    ids = actor_ids(s)
    result = dict(now=len(ids), then=len(prior), shared=sorted(ids & prior))
    if previous.get('schema') == 'github-star-audit/v1':
        result.update(project=previous['repo']['full_name'], date=previous['start'][:10],
                      stars=previous['repo']['stargazers_count'], forks=len(previous['forks']),
                      prs=len(previous['prs']), watches=len({e['actor'] for e in previous['events']
                                                            if e['type'] == 'WatchEvent'}))
    else:
        summary = previous.get('summary', {})
        result.update(project=previous.get('repository'), date=previous.get('checked_date'),
                      forks=summary.get('forks_checked'), prs=summary.get('pull_requests_all_states'),
                      watches=summary.get('recent_star_accounts_checked'))
    return result


def save(out, s, analysis, top):
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, obj in [('snapshot',s), ('analysis',analysis)]:
        with (out / (name + '.json')).open('x',encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, separators=(',',':'))
    cols = ['repo_id','project','url','accounts','observed','share','control_hits','control_observed',
            'control_share','earliest','latest','peak_24h']
    for name, rows in analysis['rankings'].items():
        with (out / (name + '.csv')).open('x',encoding='utf-8-sig',newline='') as f:
            writer = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(rows)
    (out / 'report.md').write_text(report(s, analysis, top),encoding='utf-8')


def positive(text):
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError('需要正整数')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', nargs='?', help='owner/repo, GitHub URL or unambiguous owner')
    parser.add_argument('--replay', type=Path, help='offline snapshot.json')
    parser.add_argument('--baseline', type=Path, help='prior snapshot or legacy evidence with actor IDs')
    parser.add_argument('--out', type=Path, help='new directory only')
    parser.add_argument('--top', type=positive, default=20, help='rows per Markdown ranking')
    parser.add_argument('--min-common', type=positive, default=3, help='median shared Star targets')
    parser.add_argument('--pages', type=positive, default=10, help='max pages per REST list')
    parser.add_argument('--limit', type=positive, default=300, help='max forks and direct stargazers each')
    parser.add_argument('--accounts', type=positive, default=600, help='max distinct accounts to expand')
    parser.add_argument('--budget', type=positive, default=2000, help='max GitHub CLI requests')
    args = parser.parse_args()
    if bool(args.target) == bool(args.replay):
        parser.error('请给出一个仓库或 --replay，不能同时使用')
    if args.out and args.out.exists():
        parser.error('输出目录已存在，请指定新目录')
    os.umask(0o077)
    try:
        prior = load(args.baseline) if args.baseline else None
        prior_ids = actor_ids(prior) if prior is not None else None
        s = load(args.replay) if args.replay else collect(args)
        if s.get('schema') != 'github-star-audit/v1':
            parser.error('快照版本不匹配')
        a = analyze(s, args.min_common)
        if prior is not None:
            a['baseline'] = comparison(s, prior, prior_ids)
        out = args.out or Path('github-star-audit-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        save(out, s, a, args.top)
        print(out.resolve() / 'report.md')
        print(f"候选组共同点星仓库 {len(a['rankings']['shared_stars'])} 个；采集缺口 {len(s['gaps'])} 项。")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
