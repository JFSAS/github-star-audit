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


def save(out, s, analysis, top, charts):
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
    (out / 'report.md').write_text(report(s, analysis, top, charts),encoding='utf-8')


def positive(text):
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError('需要正整数')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', nargs='?', help='owner/repo, GitHub URL or unambiguous owner')
    parser.add_argument('--replay', type=Path, help='offline snapshot.json')
    parser.add_argument('--png', action='store_true', help='embed PNG charts (requires Pillow 10.1+)')
    parser.add_argument('--out', type=Path, help='new directory only')
    parser.add_argument('--top', type=positive, default=20, help='rows per Markdown ranking')
    parser.add_argument('--min-common', type=positive, default=3, help='median shared Star targets')
    parser.add_argument('--pages', type=positive, default=10, help='max pages per REST list')
    parser.add_argument('--limit', type=positive, default=300, help='max forks and direct stargazers each')
    parser.add_argument('--accounts', type=positive, default=600, help='max distinct accounts to expand')
    parser.add_argument('--budget', type=positive, default=2000, help='max GitHub API requests')
    args = parser.parse_args()
    if bool(args.target) == bool(args.replay):
        parser.error('请给出一个仓库或 --replay，不能同时使用')
    if args.out and args.out.exists():
        parser.error('输出目录已存在，请指定新目录')
    os.umask(0o077)
    try:
        charts = None
        if args.png:
            try:
                from charts import Charts
            except ImportError:
                parser.error('生成 PNG 需 Pillow 10.1+；可用 uv run --with "Pillow>=10.1" 运行')
        s = load(args.replay) if args.replay else collect(args)
        if s.get('schema') != 'github-star-audit/v1':
            parser.error('快照版本不匹配')
        a = analyze(s, args.min_common)
        out = args.out or Path('github-star-audit-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
        if args.png:
            charts = Charts(out, s['repo']['full_name'])
        save(out, s, a, args.top, charts)
        print(out.resolve() / 'report.md')
        print(f"候选组共同点星仓库 {len(a['rankings']['shared_stars'])} 个；采集缺口 {len(s['gaps'])} 项。")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
