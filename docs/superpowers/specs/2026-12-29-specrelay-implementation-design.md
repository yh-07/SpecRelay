---
doc: specrelay-implementation-design
version: 1.0.0
date: 2026-12-29
status: approved
source: SpecRelay-Detailed-Design-v1.0.md
---

# SpecRelay 实现规格（实现设计决策 + 里程碑验收）

本文件是 `SpecRelay-Detailed-Design-v1.0.md`（下称“设计”）的实现层规格。
设计中的 SR-xxx 需求全部有效；本文件只记录实现决策、已解决的歧义和验收方式。
二者冲突时以设计为准，但本文件明确列出的歧义裁决视为对设计的解释。

## 1. 范围

实现设计 §12 的全部里程碑 **M1–M9**：

- `tools/relay/` Python 包（仅标准库）+ `unittest` 单测/集成测试
- 三种锁后端（planning-git / lockfile / git-branch）
- 三种 VCS 后端（git / none / repo-multigit）
- 全部命令（init、register、doctor、boot、claim、release、block、scope、submit、board、merge、lint、prune、drop、bump、kb）
- `relay init` 模板（AGENTS.md、指向文件、docs、OpenSpec config/schema/templates、procedures）
- OpenSpec 真机验证（本机安装并锁定版本），README

非目标：设计 §0.3 所列内容不变；不修改 `prototype/` 与设计文档。

## 2. 已确认决策

| ID | 决策 |
|---|---|
| D-1 | 实现放在仓库根 `tools/relay/`，与设计 §3.1 目标布局一致 |
| D-2 | 按设计 §12 里程碑自底向上、每里程碑 TDD + 独立提交 |
| D-3 | 本仓库是产品仓库，不生成规划仓库结构；测试用 `tempfile` 临时目录 |
| D-4 | `config.json` 模板在 `relaylib/templates/config.json`，由 `relay init` 写入目标 PR |
| D-5 | 开发环境 Windows 11 + Python 3.13 + git 2.50 + Node 24；Linux 行为靠 pathlib/无 shell 依赖保证，CI 不在本次范围 |
| D-6 | 本机安装 OpenSpec，锁定实际安装版本；`packets/` 目录型产物支持情况在 M9 实测，不支持则启用 SR-OS-3 降级 |
| D-7 | repo-multigit 在 Windows 用桩脚本（PATH 中的 `repo`）测试；真实 `repo` 验证标记为 Linux-only 待办 |
| D-8 | 本仓库 `git init -b main`；设计文档与实现规格先提交到 main，实现里程碑在 `impl/relay-v1` 分支提交，完成后再并入 main |

## 3. 交付布局

```text
tools/relay/
├── relay.py                 # 薄壳
├── relaylib/{__init__,cli,config,project,fm,docs,state,tokens,lint,util}.py
├── relaylib/lock/{base,planning_git,lockfile,git_branch}.py
├── relaylib/vcs/{base,git,repo_multigit,none}.py
├── relaylib/commands/*.py   # 每命令一模块
├── relaylib/templates/      # init 模板源
└── tests/{unit,integration}/
```

`relay.py` 只做 `sys.path` 注入与 `relaylib.cli.main()`。`tests/__init__.py` 负责把
`tools/relay` 加入 `sys.path`，保证 `python -m unittest discover -s tools/relay/tests` 可运行。

## 4. 关键实现决策与歧义裁决

### 4.1 通用

- I-1 `RelayError(exit_code, message)`：2=用法/配置，3=环境；命令内检查失败用 1。
- I-2 所有写文件经 `util.atomic_write`（临时文件 + `os.replace`）；JSON 用 UTF-8、`ensure_ascii=False`。
- I-3 所有外部命令经 `util.run(args, cwd, timeout)`，`args` 为 list；默认 120 s，verify 默认 1800 s，packet 可设 `verify_timeout`。
- I-4 claim 时间使用带本地时区偏移的 ISO 8601（`datetime.now().astimezone().isoformat(timespec="seconds")`）；日期用本地日期。
- I-5 `--json` 输出包含 `relay_output: 1`；文本输出为英文、每行 ≤ 120 字符。
- I-6 路径一律 `pathlib.Path`；输出/存储中的相对路径用 POSIX 形式。
- I-7 项目定位失败：退出码 2，列出登记项目，附 “ask the user”。

### 4.2 配置校验

- I-8 必需字段：`schema_version, project, workspace.vcs, workspace.isolation, lock.backend, roles`；其余取默认（`worktree_base=../wt`、`stale_hours=24`、`remote=origin`、`recent_deltas=5`、默认 budgets/allowed_docs/packet）。
- I-9 未知 key → WARN；缺失/枚举非法/`vcs`+`isolation` 组合非法 → 退出码 2。
- I-10 相对路径（`code_root`、`worktree_base`）以 PR 为基准解析。

### 4.3 submit / commit 顺序（设计 §7.10 与 §9.2 冲突）

设计 §7.10 要求 submit 时最新提交信息以 `<key>:` 开头，§9.2 却把 commit 放在 submit 之后。
**裁决**：executor 流程为 实现 → `git commit "<key>: <title>"` → `relay submit`。
submit 内部顺序仍为 verify → scope → 检查最新提交前缀 → 写 `submitted_at`。
AGENTS.md 与 procedures 模板按此措辞；“结束 context 前必须完成提交”。

### 4.4 锁

- I-11 `git-branch` 后端的锁就是分支：`release` 默认删除该任务分支（否则锁永不释放）；该后端下 `--delete-branch` 为无操作。其他后端 release 保留分支，`--delete-branch` 才删除。
- I-12 `planning-git` 的 claim 文件始终写在 PR 的 `claims/`；`lockfile` 同路径；`git-branch` 的分支在 CR，claim 文件写在 PR 的 `claims/`（信息性），删除分支前先删 claim 文件。
- I-13 `planning-git` 无网络/无远端：退出码 3，提示可切换 `lockfile`，不静默降级。
- I-14 STALE：claim 年龄 > `stale_hours` 且 workdir 最新提交时间早于 claim 时间（或无提交）→ STALE；仅 `release --force` 可回收。

### 4.5 VCS

- I-15 `git`+`inplace` 的 prepare 要求 CR 工作区干净（`git status --porcelain` 为空），主要用于单任务串行；并行请用 worktree。
- I-16 `none` 快照范围：`files_allowed` 中每个 glob 的静态前缀目录（glob 首个通配符之前的部分）及其父目录一层；快照记录相对 CR 路径 → SHA-256。
- I-17 `repo-multigit`+`copy` 的 integrate 只打印回拷清单（源 workdir → CR 各 project 路径），退出 0。
- I-18 `repo-multigit` 在 Windows：除非 PATH 中存在 `repo`（测试桩），否则 doctor/boot/claim 给出明确错误退出码 3。
- I-19 integrate 在 CR 主工作目录执行；merge 前要求任务分支的提交已存在，且 CR 工作区干净。

### 4.6 lint 细则

- I-20 L2 预算：`>100%` ERROR，`>85%` WARN；同时匹配多 glob 时取最严格（最小）上限。
- I-21 L4：DESIGN.md 必须有 `version`/`updated`；`## Recent deltas` 下的 `- ` 条目数 ≤ `recent_deltas`。
- I-22 L6：tasks.md 中每个任务必须有同名 packet；每个 packet 必须出现在 tasks.md；两侧 ID 集合相等。
- I-23 L7：只要 tasks.md 含任务且 analysis.md 不存在或非 `GATE: PASS` → ERROR。
- I-24 L8：packet 必填 key 非空；`files_allowed` 条目数 ≤ `packet.max_files_allowed`（默认 5）；8 个二级标题全部存在。
- I-25 L9：`spec_refs` 必须存在于 `openspec/specs/*/spec.md` 或本 change 的 `specs/*/spec.md`。
- I-26 L10：`depends_on` 仅引用本 change 内存在的任务 ID；DFS 检测环。
- I-27 L11：READY 集合两两比较 `files_allowed`。CR 可达：glob 展开实际文件取交集；不可达：比较 glob 静态前缀，前缀互为包含关系即视为相交。
- I-28 L12：`vcs=repo-multigit` 时 packet `projects` 非空，且每条 `files_allowed` 以某个 project 路径为前缀。
- I-29 L17：只检查形如含 `/` 或已知扩展名、且不含 `<>{}$*` 与空格的 backtick 片段；相对 CR 解析，不存在 → WARN。
- I-30 L16：claim 的 `key` 指向的 change/task 不存在 → ERROR。

### 4.7 init 与全局指针

- I-31 init 不覆盖已存在文件，逐项打印 created/skipped。
- I-32 `--global-pointer` 写入 `~/.claude/CLAUDE.md` 与 `~/.codex/AGENTS.md`（追加，不覆盖）；默认要求在 stdin 输入 `yes` 确认，非交互环境须加 `--yes`，否则退出码 2。
- I-33 procedures 模板：architect/executor/reviewer/integrator/archive/knowledge，每个 ≤ 60 行，引用 `relay boot/claim/submit/merge/block` 新流程。

### 4.8 OpenSpec 集成

- I-34 `openspec/config.yaml` 与 `schemas/relay/schema.yaml` 以原型为基线，按设计 §5.1/§5.2 更新
  （artifact 顺序 proposal→clarify→specs→design→analysis→tasks→packets）。
- I-35 M9 实测：`openspec schema which relay` 与 packets 目录生成。若 packets 不受支持：启用 SR-OS-3，
  删除 packets artifact，在 tasks instruction 中要求创建 `packets/T-xx.md`，relay lint 维持强一致性；
  结论写入 README 与 `docs/DECISIONS.md`（目标项目的模板，不是本仓库）。
- I-36 `openspec_version` 写入模板 config；doctor 不一致 → FAIL（退出码 1）。

## 5. 里程碑与验收

| M | 交付 | 验收 |
|---|---|---|
| M1 | 包骨架、util、config、fm、tokens、project、register、doctor | 单测；I-9 定位场景 |
| M2 | docs、state、lint L1–L10/L13–L17、prune、drop、bump | 单测；I-10 |
| M3 | lock 三后端 | I-1、I-2、I-3 |
| M4 | vcs git/none | I-4、I-7 |
| M5 | boot/claim/release/block/scope/submit/board | I-5 |
| M6 | merge、kb | I-6 |
| M7 | repo-multigit、L11/L12 | I-8 |
| M8 | init 模板与全局指针 | init 产物 lint 通过 |
| M9 | OpenSpec 安装/验证、Windows 全量测试、README | I-11、I-12；§11.3 可执行部分 |

每个里程碑结束：全量 `unittest` 通过 + 一次提交（`M<n>: <summary>`）。

## 6. 测试策略

- 单测覆盖设计 §11.1 全部条目，每个 lint 规则至少一个正例/反例。
- 集成测试 I-1~I-11 用 `tempfile.TemporaryDirectory()` + 真实 `git`；并发用 `multiprocessing`/`subprocess` 同时启动两个 `relay claim`。
- I-2 planning-git 用本地 bare 仓库作远端（`git init --bare` + 文件路径 remote），push 拒绝可稳定复现。
- I-8 repo-multigit 用临时目录中的 `repo` 桩脚本（Python 或 .cmd）模拟 `repo start`，并放置到 PATH 前部。
- I-12 在 `openspec` 不在 PATH 时 skip；M9 安装后默认执行。
- 所有测试不写本仓库内文件；不依赖网络（除 M9 安装 OpenSpec）。

## 7. 风险与缓解

| 风险 | 缓解 |
|---|---|
| OpenSpec 不支持 `packets/` 目录产物 | SR-OS-3 降级，lint 保持约束；记录结论 |
| Windows 与 Linux 路径/锁差异 | 全程 pathlib、`os.open(O_CREAT\|O_EXCL)`；CI 层面 Linux 验证列为后续 |
| planning-git push 竞态在本地 bare 仓库难以复现 | 用 pre-receive hook 强制拒绝非快进；必要时串行化测试 |
| lint L17 启发式误报 | 只检查明确路径形态，WARN 级，不影响退出码 |
| 时间相关测试不稳定 | 注入 `RELAY_NOW` 环境变量（仅测试用）覆盖当前时间 |
| 大目录 glob 展开慢 | 仅当 CR 可达且 READY 任务数 ≥2 时展开，并限制在 packet 静态前缀目录内 |

## 8. 待决问题状态

| ID | 状态 |
|---|---|
| Q1 | 由 M9 安装结果锁定版本，写入模板与 README |
| Q2 | M9 实测，不支持则 SR-OS-3 |
| Q3 | `push_cmd` 模板留空（手动） |
| Q4 | repo-multigit 默认 `integrate: gerrit` |
| Q5 | 不涉及本仓库；文档示例保留 |
| Q6 | 按设计默认（接口/并发相关必审，其余抽审） |

## 9. 验收标准

- 设计 §11.3：全部单测/集成测试通过；`relay doctor` 在 Windows 全 OK（repo 项 N/A）；用一个临时小 change 走完设计 §9 全流程（propose 文档可手工构造，不必调用模型）。
- 本仓库无第三方 Python 依赖；`python -m unittest discover -s tools/relay/tests` 绿色。
