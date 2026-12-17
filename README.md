# GitHub Star Audit

**这个 GitHub 项目的 Star，是真人在点，还是 Bot 在刷？**

![人手和一排机械臂托起相同的星星，放大镜下的星星露出电路纹路](assets/star-audit.webp)

给 GitHub Star Audit 一个公开仓库地址，它会追踪点星时间、账号行为和 Fork 里的代码改动，帮你判断是否有批量刷星的迹象。每次核查都会生成一份**中文图表报告**和一份可离线复算的数据快照。

[命令行快速开始](#快速开始) · [安装为 Codex / OMP Skill](#安装为-skill) · [查看核查方法](#方法与限制)

## 从一颗 Star 追到一批账号

| 查看完整报告 | 公开数据里看到了什么？ | 怎么解读？ |
| --- | --- | --- |
| [PaperSearch](https://github.com/JFSAS/github-star-audit/issues/1) | 67 个 Fork 中，**51 个集中在不到 24 小时内**。这 51 个账号最近的 3,207 条公开事件全是 Star 或 Fork。 | 时间和行为同时高度集中，值得进一步核查。 |
| [NeoRead](https://github.com/JFSAS/github-star-audit/issues/2) | 核查 **926 个点星账号**，其中 85.3% 的账号对在可见记录中没有共同点过其他项目。 | 现有证据不足以把增长归因于批量刷星。 |

工具识别的是**群体行为模式**，不判定某个账号是真人还是 Bot，也不能证明作者买量。关联账号的比例不是假 Star 的比例。

## 核查内容

- **增长是否突然集中**：定位 Fork、Star 最密集的滚动 24 小时窗口，画出时间分布。
- **账号是否只点星、不开发**：对比注册时间、关注者和公开仓库，看近期公开活动是否只有 Star / Fork。
- **是否成批跨项目行动**：列出这批账号共同点过 Star 的其他项目，与同一仓库的其他可评分账号对照，并检查跨项目操作的先后顺序。
- **Fork 是否有实际开发**：比对公开分支头、上游提交和文件树，区分可对应副本、不同文件树和无法判定；统计全部状态的 PR 与非 PR Issue。

报告先给判断和项目指标，再依次展示 Fork 高峰、Star 分布、账号关联与共同点星榜，最后核对实际开发和证据边界，并附 GitHub 来源链接。已保存的快照可离线复算，调整筛选阈值无需重新请求 GitHub。

## 快速开始

需要 Python 3.9+（仅标准库）、Git 和已登录 github.com 的 [GitHub CLI](https://cli.github.com/)。不需要在脚本里填写访问令牌。命令示例适用于 macOS/Linux。

```bash
git clone https://github.com/JFSAS/github-star-audit.git
cd github-star-audit
gh auth status --hostname github.com  # 尚未登录时运行 gh auth login --hostname github.com
python3 scripts/audit.py OWNER/REPO --out ../audit-result
```

将 `OWNER/REPO` 替换成目标仓库，也可直接传 GitHub URL。作者主页仅在公开原创仓库唯一时自动解析。输出目录必须尚不存在，已有结果不会被覆盖。

默认使用 Markdown 表格和条形图。要生成可在 GitHub 或本地直接显示的 PNG，用 Pillow 10.1+ 复算已保存的数据，不需要重新请求 GitHub：

```bash
uv run --no-project --with 'Pillow>=10.1' python scripts/audit.py --replay ../audit-result/snapshot.json --png --out ../audit-charts
```

也可以安装 Pillow 后直接给在线命令加 `--png`。分享 `report.md` 时请一并保留同目录下的 PNG，发布到 Issue 时需替换为公开可访问的图片地址。快照、账号明细不需要上传。

## 安装为 Skill

在克隆的仓库根目录执行对应命令。符号链接指向当前目录，安装后请保留本地仓库。

```bash
# Codex
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
ln -s "$PWD" "${CODEX_HOME:-$HOME/.codex}/skills/github-star-audit"

# OMP
mkdir -p "$HOME/.omp/agent/skills"
ln -s "$PWD" "$HOME/.omp/agent/skills/github-star-audit"
```

如果目标路径已经存在，请使用原安装或先确认其来源，不要覆盖。新会话中输入：

```text
$github-star-audit https://github.com/OWNER/REPO
```

OMP 也可使用 `/skill:github-star-audit OWNER/REPO`。默认交付完整中文调查报告，包含时间分布图和共同点星榜。可用自然语言要求只看摘要或深入核查某个共同目标。

## 读取结果

| 文件 | 用途 |
| --- | --- |
| `report.md` | 结论、项目指标、共同点星榜、时间分布、账号画像、操作顺序、实际贡献与局限 |
| `shared_stars.csv` | 近期候选账号共同点星的其他仓库，默认报告列前 20，CSV 保留全部 |
| `confirmed_stars.csv` | 经其他来源补充、仍可见目标 Star 关系的候选组榜单 |
| `all_stars.csv` / `recent_events.csv` | 全部点星样本榜 / 历史事件榜；事件不代表当前仍点星 |
| `shared_forks.csv` / `fork_group.csv` | 点星候选 / Fork 候选共同 Fork 的父仓库 |
| `snapshot.json` / `analysis.json` | 规范化公开数据和采集缺口 / 分组、关联 ID 与计算结果 |

离线调整同一份快照的筛选参数，无需重新访问 GitHub：

```bash
python3 scripts/audit.py --replay ../audit-result/snapshot.json --min-common 5 --out ../audit-stricter
```

## 方法与限制

1. 优先取滚动 24 小时内 Fork 最密集的账号组；不足 5 人时取点星窗口。至少 5 名参照成员有其他点星记录才评分。
2. 排除目标仓库和账号自身，与参照成员逐对计算近期共同点星的仓库数。默认中位数至少 3、最近可见事件至少 10 条且只有 Star / Fork 的账号进入候选组。其他可评分账号作为对照，不代表已知真人。筛选与排名部分使用相同数据，不是独立统计验证。
3. 榜单按仓库和账号的数字 ID 去重，至少两人共同出现才列出。占比分母是对应组中列表可查的人数，不是该项目总 Star 数。时间均为 UTC。
4. GitHub 的公开事件有时间和条数限制。完整点星名单可能不可用，取消点星、改写上游历史、只在本地开发等都会影响解释。共享兴趣或同一推广渠道也会造成重合。

在线采集启动时通过 `gh` 取得当前 GitHub 登录凭据，仅在内存中用于访问 `api.github.com`。REST 和 GraphQL 共用最多 3 条 HTTPS 长连接；支持直连和无需认证的 HTTP CONNECT 代理。离线复算不调用 `gh`。

默认每人最多查 100 条近期公开事件、100 个可见点星目标和 20 个公开自有仓库。一次调查默认最多扩展 600 个账号，最多发起 2000 次 GitHub API 请求（含失效连接重连和重定向）；大仓库可先降低 `--limit`、`--accounts` 和 `--budget`。运行 `python3 scripts/audit.py --help` 查看参数。先看报告的覆盖限制与 `snapshot.json` 中的 `gaps`，不要把缺失当作零。

**分享前请检查报告中的账号示例。** 原始快照和分析明细含公开账号标识，建议保留在本地，公开分享优先使用汇总榜单。不要将关联线索用于指控个人或项目。

## License

[MIT](LICENSE)
