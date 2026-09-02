# SAIGE 当前实验总结、原因分析与重跑指南

更新时间：2026-09-01

## 1. 当前结果

### Easy v1（初始 26 对）

- Single 宏平均 45.45%，SAIGE 45.16%，差值 -0.29 个百分点。
- Single 微平均 53.86%，SAIGE 52.89%，差值 -0.97 个百分点。
- SAIGE 总生成时间少约 28.1%，但 10/26 次没有真正创建子代理，且 17/52 次受到安装或评分基础设施异常影响。
- 因此该轮只能支持“SAIGE 更快、正确率基本持平略低”，不能作为干净的最终效果比较。

### Easy v6 full-fixed（修复评分和集成门禁后的 26 对）

数据文件：`E:\SAIGE\nl2repo-runs\easy-validation-v6\saige-v6-full-fixed-campaign-summary.json`

- Single 宏平均 51.38%，SAIGE 48.64%，差值 -2.75 个百分点。
- Single 微平均 60.76%，SAIGE 58.90%，差值 -1.85 个百分点。
- SAIGE 胜 5、负 7、平 14。
- Single 平均 1355 秒，SAIGE 平均 1758 秒；当前强化版 SAIGE 慢约 29.7%。
- 26 对均得到有效评分，基础设施失败为 0，说明 v6 的评分可信度明显高于 v1。
- SAIGE 共记录 73 次 `spawn_agent`。旧判定把 5 个实际存在 contract 报告的运行误记为 treatment invalid；runner 已改为接受非空且没有显式失败状态的 contract。此修复影响处理有效性统计，不改变功能分数。

性能差距高度集中：`requests-html` 单项差值为 -56.10 个百分点，约贡献总体宏平均差距的 79%；排除该异常大负样本后，其余 25 项的平均差值约为 -0.59 个百分点。其他主要负样本是 `jsonlines`（-11.11pp）、`trimming`（-10pp）、`retrying`（-8.70pp）和 `fuzzywuzzy`（-4.23pp）。正向样本包括 `records`（+12.90pp）、`frontmatter`（+3.64pp）、`google-images-download`（+3.33pp）、`justext`（+3.28pp）和 `pytestify`（+1.64pp）。

## 2. 性能差异的主要原因

1. **任务结构决定多代理是否有收益。** 论文指出，多代理适合稀疏依赖、长链条、可并行探索和信息综合；紧耦合、顺序状态机和精确格式兼容更适合单代理。当前正向任务大多具有独立资源、模块或审计边界，负向任务更多涉及共享状态、参数传播和大量交叉语义。
2. **分解边界预测仍不够准。** SAIGE 的理论收益来自正确预测 bridge edge。错误分解会增加交接、重复理解和集成成本；强制过多 reviewer 也会把本来紧耦合的任务变成低价值多代理工作。
3. **v6 用正确性门禁换掉了 v1 的速度优势。** contract、packaging reviewer、wheel/sdist、clean install/import 和完整集成检查提高了可信度，但使 SAIGE 平均耗时由优势变成劣势。门禁应按风险触发，而不是所有任务执行同样重量的流程。
4. **独立审计能发现问题，但不能自动保证修复深度。** 26 次 gate 全部声称通过，官方功能分数仍只有 48.64%，说明自建门禁与官方语义之间还有覆盖缺口，尤其是复杂状态、错误契约、精确文本格式和兼容性行为。
5. **单次运行方差仍未被控制。** 当前 full-fixed 每项只有一对运行。论文使用 pass@1/pass@3 等指标；要区分方法差异与模型随机性，代表任务至少需要 3 次配对重复。

## 3. 已落地的总体优化

- **实验可信度：** 使用独立 grading venv，区分 build/install/collection/functional failure，支持基础设施重试与 grade-only 重评分。
- **真实 treatment：** 启动前检查 agent tool，记录实际 spawn 次数、contract、集成门禁和结构化 root result，禁止静默退化为 Single。
- **论文一致的渐进分解：** 先独立 contract，再只委派输入清楚、路径独立、可验收的高价值子任务；深度限制为 1，并限制并发规模。
- **按需消息获取：** 子代理把紧凑证据写入 `.mails`，根代理在集成点按需读取，避免提前推送全部上下文。
- **根代理集成门禁：** 构建 wheel/sdist、审计产物、全新环境安装、仓库外 import、依赖检查、自测与 contract review。
- **运行记录：** 冻结并记录 prompt/config/spec hash、Codex 二进制 hash、退出原因、超时、spawn 与门禁字段。
- **判定兼容：** contract 只要非空且没有明确 `failure/terminated` 即证明独立 contract agent 已执行；格式不规范仍可由结构化结果字段单独审计。

下一轮重点不是继续增加代理数，而是降低错误分解和固定门禁开销：对紧耦合任务只保留 contract + 一个最高风险 reviewer；对资源型或模块独立任务才增加实现代理。重点针对 `requests-html`、`jsonlines`、`trimming` 做失败聚类和最小复现，再决定是否扩大全量。

## 4. 怎么重新跑

在 PowerShell 中执行：

```powershell
cd E:\SAIGE\SAIGE\experiments\nl2repo\scripts
```

推荐在 Windows 上使用 `.cmd` 入口。它不受 PowerShell Execution Policy
影响，参数采用 Python 的 `--kebab-case` 形式。

```powershell
.\run_easy_validation.cmd --mode smoke --dry-run
.\run_easy_validation.cmd --mode smoke --campaign-id saige-v7-smoke --max-parallel 1
```

如果继续使用 `.ps1`，可仅对该次子进程绕过策略，不修改系统永久设置：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run_easy_validation.ps1 -Mode smoke -DryRun
```

先只预览命令，不消耗模型额度：

```powershell
.\run_easy_validation.ps1 -Mode smoke -DryRun
```

先跑 3 个代表任务的一轮配对冒烟：

```powershell
.\run_easy_validation.ps1 -Mode smoke -CampaignId saige-v7-smoke -MaxParallel 1
```

冒烟正常后，跑 6 个分层任务、每项 3 次配对重复：

```powershell
.\run_easy_validation.ps1 -Mode confirm -CampaignId saige-v7-confirm -Repeats 3 -MaxParallel 1
```

只验证优化后的 SAIGE，不跑 Single：

```powershell
.\run_easy_validation.ps1 -Mode confirm -Method saige -CampaignId saige-v7-saige-only -Repeats 3
```

针对主要 bad case：

```powershell
.\run_easy_validation.ps1 -Mode smoke -Task requests-html,jsonlines,trimming -CampaignId saige-v7-badcases
```

最后才跑全部 26 个 Easy task 的 Single/SAIGE 配对：

```powershell
.\run_easy_validation.ps1 -Mode full -CampaignId saige-v7-full -MaxParallel 1
```

中断后用同一个 campaign id 恢复：

```powershell
.\run_easy_validation.ps1 -Mode full -CampaignId saige-v7-full -MaxParallel 1 -Resume
```

只重新评分旧 `easy-v1` workspace，不调用模型：

```powershell
.\run_easy_validation.ps1 -Mode regrade -MaxParallel 1
```

每轮结束后查看 `E:\SAIGE\nl2repo-runs\easy-validation-v6\<campaign>-campaign-summary.json`。重点比较 macro/micro pass rate、paired delta、有效 treatment 数、平均耗时、spawn 次数和 infrastructure failure；不要只看平均分。

## 5. 运行前检查

- Docker Desktop 正在运行。
- `E:\SAIGE\nl2repo-runs\codex-bin\codex-0.150.0-alpha.8.exe` 存在。
- Single 和 SAIGE 的 Codex home 已配置并能访问相同模型。
- 新实验使用新的 `CampaignId`；只有恢复同一实验才加 `-Resume`。
- 先保持 `MaxParallel 1`，确认稳定后再提高到 2；过高并行会混入主机资源竞争。
