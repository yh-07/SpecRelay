---
doc: specrelay-implementation-design
version: 1.3.0
date: 2026-12-29
status: implemented
implementation_date: 2026-12-29
source: SpecRelay-Detailed-Design.md (v1.4.0)
---

# SpecRelay 实现规格（实现设计决策 + 里程碑验收）

本文件是 `SpecRelay-Detailed-Design.md`（v1.4，下称“设计”）的实现层规格。
设计中的 SR-xxx 需求全部有效；本文件只记录实现决策、已解决的歧义和验收方式。
二者冲突时以设计为准；本文件明确列出的裁决视为对设计的解释。

## 1. 范围

实现设计 §12 的全部里程碑 **M1–M9**：
`tools/relay/` Python 包（仅标准库）+ `unittest` 单测/集成测试 + 跨平台规则
（Windows/Linux）、三种锁后端、三种 VCS 后端、全部命令（含 `digest`）、
人工闸门 H1–H3、init 模板与入口脚本、OpenSpec 真机验证、双平台 CI 配置、README。

非目标：设计 §0.3。
`prototype/` 仅作为 M1–M7 的临时参照；M8 把它的规划仓库骨架吸收进
`relaylib/templates/` 后删除，仓库只保留一份实现与模板源。

## 2. 已确认决策

| ID | 决策 |
|---|---|
| P-1 | 实现放在仓库根 `tools/relay/`，与设计 §3.1 目标布局一致 |
| P-2 | 按设计 §12 里程碑自底向上、每里程碑 TDD + 独立提交 |
| P-3 | 本仓库是产品仓库，不生成规划仓库结构；测试用 `tempfile` 临时目录 |
| P-4 | 模板源在 `relaylib/templates/`，由 `relay init` 写入目标 PR |
| P-5 | 开发/验收环境为 Windows 11 + Python 3.13 + git 2.50 + Node 24；Linux 通过无 shell 依赖、pathlib、`-z` 解析保证，真实 Linux 执行依赖 CI/后续环境 |
| P-6 | 本机安装 OpenSpec，锁定实际版本；`packets/` 支持情况在 M9 实测，不支持则 SR-OS-3 |
| P-7 | repo-multigit 用 PATH 桩脚本测试；Windows 运行时按 SR-VCS-7 报错（退出码 3），真实 `repo` 验证列为 Linux-only 待办 |
| P-8 | `git init -b main`；设计与规格先提交 main，M1–M9 在 `impl/relay-v1` 分支提交，完成后并入 main |
| P-9 | 设计“变更说明”提到的 §15 在正文中并入 §3.3/§7/§9，无独立章节；按正文分散条款实现，不另行设计 |
| P-10 | v1.2 设计文档替代 v1.0；`prototype/` 只保留到 M8：骨架吸收进 `relaylib/templates/` 后删除，避免长期双份 |

## 3. 交付布局

```text
tools/relay/
├── relay.py                      # 薄壳
├── relaylib/{__init__,cli,config,project,fm,docs,state,tokens,paths,lint,util}.py
├── relaylib/lock/{base,planning_git,lockfile,git_branch}.py
├── relaylib/vcs/{base,git,repo,none}.py
├── relaylib/commands/{init,register,doctor,boot,claim,release,block,scope,submit,
│                      board,merge,lint,digest,prune,drop,bump,kb,session,common}.py
├── relaylib/templates/           # init 模板源（含 relay/relay.cmd/relay.ps1 与 .gitattributes）
└── tests/{unit,integration}/
.github/workflows/ci.yml          # M9 双平台矩阵
README.md                          # M9
```

`relay.py` 只做 `sys.path` 注入与 `relaylib.cli.main()`。`tests/__init__.py` 把
`tools/relay` 加入 `sys.path`；全量命令：
`python -m unittest discover -s tools/relay/tests`。

## 4. 关键实现决策与歧义裁决

### 4.1 通用

- G-1 `RelayError(exit_code, message)`：2=用法/配置，3=环境；检查失败用 1。
- G-2 所有写文件经 `util.atomic_write`（临时文件 + `os.replace`），显式
  `encoding="utf-8"`、`newline="\n"`；JSON 用 `ensure_ascii=False`。
- G-3 外部命令经 `util.run(args, cwd, timeout)`，list 参数、`shell=False`；默认 120 s，
  verify 默认 1800 s，可由 packet `verify_timeout` 覆盖。
- G-4 cli 启动时 `sys.stdout/stderr.reconfigure(encoding="utf-8", errors="replace")`
  （XP-e）；测试钩子 `RELAY_NOW`（ISO 时间）与 `RELAY_HOME`（替代 `~/.relay`）。
- G-5 `current_os()` 取 `linux|windows|darwin`；`host` 取 `socket.gethostname()`；
  `agent` 取环境变量 `RELAY_AGENT`，缺省 `unknown`。claim 记录 `agent/host/os`。
- G-6 时间一律带本地时区偏移 ISO 8601（秒精度）；日期用本地日期。
- G-7 `--json` 输出含 `relay_output: 1`；文本输出英文、简洁。
- G-8 相对路径输出/存储一律 POSIX（XP-a）；内部 `pathlib`，比较前 `as_posix()`。
- G-9 glob 一律 `fnmatch.fnmatchcase`（XP-b）。
- G-10 项目定位失败：退出码 2，列出登记项目并附 “ask the user”。
- G-11（R-1）链接 worktree 中的 PR 解析：向上找到的根若满足
  `git rev-parse --git-dir` ≠ `git rev-parse --git-common-dir`，则 PR 解析为**主 worktree**
  （common dir 的父目录），登记表有 `planning_root` 时以其为准。所有规划仓库 git 操作一律
  `git -C <PR>`；claim/lock/merge 写入前校验 PR 位于其主分支，否则退出码 2 并说明原因。

### 4.2 配置与登记表

- C-1 必需字段：`schema_version, project, workspace.vcs, workspace.isolation, lock.backend, roles`。
  默认值：`worktree_base=../wt`、`stale_hours=24`、`remote=origin`、`recent_deltas=5`、
  `human_gates=["H1","H2","H3"]`、默认 budgets/allowed_docs/packet、`knowledge.backend=none`。
- C-2 `human_gates` 必须包含 `H2`，否则退出码 2；Q7 的小改动可将它设为 `["H2"]`。
- C-3 未知 key → WARN；缺必需/枚举非法/`vcs`+`isolation` 组合非法/`integrate` 非法 → 退出码 2。
- C-4 config.json MUST NOT 含绝对路径（`workspace.code_root/worktree_base`）：检测到 → 退出码 2，
  提示改用本机登记表。
- C-5 登记表 `~/.relay/projects.json` 每机器一份，含 `planning_root/code_root/worktree_base`；
  解析优先级：登记表值 > config 相对路径（以 PR 为基准）> 缺省（CR=PR、worktree_base=PR/../wt）。
- C-6 未知顶层 key 的 WARN 在每条命令启动时输出到 stderr，不影响退出码。
- C-7 `vcs=repo-multigit` 且 `integrate` 缺省时按 Q4 取 `gerrit`。
- C-8（S-7）`relay register` 遇到已存在的项目名 → 退出码 2，除非 `--force`。
- C-9（S-1）可选 `human_approvers`（"Name <email>" 列表）；缺省不启用额外校验。

### 4.3 submit / commit 顺序

v1.2 §7.10 与 §9.2 已一致：executor 流程为 实现 → commit `"<key>: <title>"` → `relay submit`。
submit 顺序：verify（通用 + 本平台）→ scope → 最新提交前缀检查 → 写 `submitted_at`。

### 4.4 人工闸门（H1–H3）

- H-1 `analysis.md` 必须含一行 `HUMAN: H1=APPROVED H2=APPROVED H3=APPROVED by <name> <date>`；
  解析正则 `^HUMAN:\s*(.*)$`，逐项 `H([123])=([A-Z-]+)`，状态只认 `APPROVED`。
- H-2 L19：change 有 tasks 时，analysis.md 缺失或该行缺失或 `config.human_gates` 中任一闸门
  非 `APPROVED` → ERROR。
- H-3 claim 跳过未通过人工闸门的 change（列入原因“waiting for human approval”）。
- H-4 boot 的 `AWAITING-HUMAN` = 有 specs/design 但 required gates 未全部 APPROVED 的 change 数；
  board 列出这些 change；均不输出正文。
- H-5 H1/H2/H3 只是文档闸门，relay 不存储额外审批状态（以 analysis.md 为唯一来源）。
- H-6（S-1）可选 `human_approvers: ["Name <email>"]`。设置时 L19 额外要求 HUMAN 行由列表内
  的审批者提交（`git blame` 该行作者邮箱匹配）；未设置时行为不变。

### 4.5 锁

- L-1 `planning-git`：`git pull --ff-only` → claim 已存在则失败 → 写 claim → commit `claim <k>` →
  `git push`；push 被拒 → `git reset --hard @{u}` 回滚返回 False。无网络/无远端 → 退出码 3，
  提示改 `lockfile`，不静默降级（SR-LOCK-5）。
- L-2 `lockfile`：`os.open(O_CREAT|O_EXCL|O_WRONLY)`；网络路径检测（SR-LOCK-6）：
  Windows UNC（`\\` 前缀）或 POSIX `/proc/mounts` 中路径所在挂载类型为 nfs/cifs/smb →
  退出码 3 并建议 `planning-git`。
- L-3（R-2，取代旧裁决）`git-branch`：锁是专用 ref，不是工作分支：
  `git -C <CR> update-ref refs/relay/locks/<change>/<T> <HEAD-sha> ""`（old 为空 = 仅创建，
  已存在则失败，保证原子）。claim 文件仍写入 PR 的 `claims/`（信息性）。
  `release` 只删除锁 ref，工作分支 `task/<c>/<T>` 一律保留；`--delete-branch` 对所有后端
  显式删除工作分支。
- L-4 STALE：claim 年龄 > `stale_hours` 且 workdir 无晚于 claim 的提交 → STALE；
  `vcs=none` 时改为比较 `files_allowed` 前缀下文件的最新 mtime 与 `claimed_at`（S-3）；
  仅 `release --force` 可回收。
- L-5 `release` 无 `--force` 时要求 claim 的 `host` 与本机一致且 `agent` 与当前一致；
  否则退出码 1 并提示 `--force`。
- L-6（R-3）`block`：git 类在任务分支 `git commit --allow-empty -m "BLOCKED: <q>"`；所有后端
  同时更新 claim `blocked`。BLOCKED 仅在 claim 存在时派生，且只认 `claimed_at` 之后产生的
  提交（该窗口内最新提交以 `BLOCKED:` 开头）；无更新提交时取 claim.blocked。
  `release` 彻底清除 claim（删除 claim 文件/锁 ref）；重新 claim 从 `blocked=""` 开始。

### 4.6 VCS

- V-1 `git -C <wd> status --porcelain=v1 -z -uall`：按 NUL 分割；首 3 字符为状态，
  状态含 `R`/`C` 时随后一个 NUL 项为原路径，取新路径；路径统一 `as_posix()`。
- V-2 `git`+`worktree`：`git worktree add -b task/<c>/<T> <worktree_base>/<c>-<T>`。
  若任务分支已存在（reviewer FAIL 后重新 claim），改为 `git worktree add <path> <branch>`
  复用原分支，并在输出中提示。
- V-3 `git`+`inplace`：prepare 要求 CR 工作区干净；workdir=CR；无 integrate。用于串行。
- V-4 `none`+`copy|inplace`：快照范围为 `files_allowed` 每个 glob 静态前缀目录及其父目录一层
  （去重、跳过 `.git`），记录相对 CR 路径 → SHA-256；changed_files 重新哈希比对新增/修改/删除；
  copy 的 integrate 只打印回拷清单；inplace 无 integrate。快照写 PR `snapshots/<change>__<T>.json`。
- V-5 `repo-multigit`+`repo-start`：校验 `projects`；`repo start task-<c>-<T> <projects...>`；
  changed_files 逐 project 执行 V-1 并加 `<proj>/` 前缀；`integrate=merge` 逐 project
  `git merge --no-ff`，`integrate=gerrit` 只打印 `repo upload` 指令。
- V-6 `repo-multigit`+`copy`：只拷贝 `projects` 子目录；integrate 打印回拷清单。
- V-7 `repo-multigit` 在 Windows 必须退出码 3，提示到 Linux 侧执行（SR-VCS-7）。
- V-8（S-2）主分支判定：`git symbolic-ref --short refs/remotes/<remote>/HEAD` 指向的分支；
  无远端或解析失败时取当前分支。PR 与 CR **分别**判定；merge 要求 PR 与 CR（单 git 时同一仓库）
  都在各自主分支且工作区干净。
- V-9 `scope` 忽略 `claims/**`、`snapshots/**`、`config.scope_ignore`；changed_files 已是相对 CR。
- V-10（R-4）`isolation=inplace`（git 或 none）同一代码根同时只允许一个 CLAIMED 任务：
  claim 若发现 CR 已有其它 CLAIMED 任务，退出码 1，原因
  `inplace isolation: serial only`。N-2 的 init 缺省因此改为
  `vcs=none, isolation=inplace, lock.backend=lockfile`。
- V-11（S-5）不提供 `reopen` 命令；reviewer FAIL → `relay release`，任务回 READY。

### 4.7 lint（L1–L21）

- T-1（v1.4）L1 = 文档登记（未登记 WARN），L2 = 生命周期（设计 §15.3）；不再有预算与白名单，
  `budgets`/`allowed_docs` 出现时 WARN 并忽略。
- T-2 L5：tasks.md 仅允许空行、`#` 开头标题、任务行；任务行正则严格
  `^- \[( |x)\] (T-\d{2,3}) (.+)$`（不接受大写 `X`）。
- T-3 L6：tasks 与 packets 的 ID 集合必须相等（双向）。
- T-4 L7：只要有任务行，analysis.md 必须存在且含 `GATE: PASS`。
- T-5 L8：必填 `id,title,spec_refs,files_allowed`；`verify/verify_linux/verify_windows`
  至少一个非空；`files_allowed` ≤ `max_files_allowed`；8 个 `##` 章节齐全。
- T-6 L9：`spec_refs` 必须出现在 capability spec 或本 change delta。
- T-7 L10：`depends_on` 仅允许本 change 内的任务 ID；DFS 检环。
- T-8 L11：所有 READY 任务两两比较 `files_allowed`；`os` 集合不相交的任务对跳过；
  CR 可达时按 glob 展开实际文件求交，否则比较 glob 静态前缀（互为包含即相交）。
- T-9 L12：`vcs=repo-multigit` 时 packet `projects` 非空且每条 `files_allowed` 落在某 project 下。
- T-10 L15：frontmatter 仅允许 `key: scalar`、`key: [..]`、`key:` + 缩进 `- item`；
  允许引号标量与行尾 ` # comment`、整行注释；嵌套映射、块标量（`|`/`>`）、锚点/标签 → ERROR。
- T-11 L16：claim 的 key 指向的 change/task 不存在 → ERROR。
- T-12 L17：仅检查反引号中含 `/` 或已知扩展名、且不含 `<>{}$*` 与空格的片段；
  相对 CR 解析，不存在 → WARN。
- T-13 L18：扫描 PR 中实际文件路径与 packet 中字面路径：
  - 保留名（CON/PRN/AUX/NUL/COM1-9/LPT1-9，含带扩展名）→ ERROR
  - 含 `: " < > |` → ERROR
  - 同目录仅大小写不同的重复名 → ERROR
  - glob 模式中的 `*`/`?` 视为通配符，不做非法字符判定；判定仅作用于字面段。
- T-14 L19：见 H-2（含 H-6 的 `human_approvers` 扩展）。
- T-15 L20：需求标题后首个非空行（首段）必须以 `The system SHALL`/`The system MUST`/
  `系统必须` 开头，否则 ERROR；单需求 `#### Scenario:` > 5 → WARN。
- T-16 L13/L14 同 v1.0；archive 额外文件 WARN。
- T-17 L21（R-5）：只有 `relay merge` 可勾选 tasks.md。实际强制点在 **merge**：
  `relay merge` 在 integrate 前读取 claim，claim 不存在或 `submitted_at` 为空 → 退出码 1
  （`<key> is not SUBMITTED`），不会勾选。L21 只检查残留状态：已勾选任务若仍有 claim 文件
  → ERROR；该 claim 缺 `submitted_at` 时在错误消息中附加说明。merge 成功后 claim 已释放，
  L21 无法也不应再检查历史 claim 的 `submitted_at`。已勾选任务在规划仓库历史中找不到
  `merge <key>` 提交 → WARN（历史不可用时跳过）。openspec config 的
  `operations.apply.guidance` 与 executor procedure 必须写明
  “Never tick tasks.md; integrator ticks via relay merge.”

### 4.8 digest（SR-DIGEST）

- DG-1 `relay digest --cap <cap>`：读 `openspec/specs/<cap>/spec.md`，输出
  `<cap> (<N> requirements)` 与每条 `R-id  首段陈述  [N scenarios]`。
- DG-2 `relay digest --change <change>`：按 delta 中 `## ADDED/MODIFIED/REMOVED Requirements`
  分类计数并输出 `ADDED n · MODIFIED n · REMOVED n`；MODIFIED 从 capability spec 取旧陈述，
  同屏打印 `old:`/`new:`；REMOVED 打印 R-id 与陈述。
- DG-3 `relay digest --all`：所有 capability spec 后接所有 active change 的 delta 摘要，顺序确定。
- DG-4 不产生文件；`--json` 输出结构化 requirements（id/statement/scenarios/section/old）。
- DG-5 未知 cap/change → 退出码 2；无 `openspec/specs` 时 `--cap` 报 2，`--all` 只列 change。

### 4.9 init、入口与全局指针

- N-1 init 不覆盖已存在文件，逐项打印 created/skipped；生成 `.gitattributes`
  （`* text=auto eol=lf`、`*.cmd`/`*.ps1` `eol=crlf`）。
- N-2（R-4 修订）init 缺省配置 `vcs=none`、`isolation=inplace`、`lock.backend=lockfile`
  （任何目录可用；inplace 串行），并输出编辑提示；生成 roles
  （architect/executor/reviewer/integrator）、human_gates、默认 budgets/allowed_docs/packet。
- N-3 入口模板：`relay`（`#!/bin/sh` + `exec python3 ...`）、`relay.cmd`
  （优先 `py -3`，回退 `python`）、`relay.ps1`；写法遵循 XP-5。
- N-4 `--global-pointer` 追加 `~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`，默认需 stdin
  输入 `yes` 确认，非交互须 `--yes`，否则退出码 2；不覆盖已有内容。
- N-5 procedures：architect/executor/reviewer/integrator/archive/knowledge，每个 ≤60 行，
  按 v1.2 流程（人工闸门、commit→submit、merge 勾选、BLOCKED）。
- N-6 AGENTS.md 模板按设计 §8.1 九节语义编写，≤1500 tok。

### 4.10 OpenSpec

- O-1 `openspec/config.yaml` 与 `schemas/relay/schema.yaml` 以原型为基线，按 v1.2 §5 更新
  （H1/H2/H3、SHALL 首段、HUMAN 行、packets）。
- O-2 M9 实测 `openspec schema which relay` 与 packets 目录；不支持则 SR-OS-3
  （去掉 packets artifact，tasks instruction 要求创建 packets，lint L6 兜底），结论写 README。
- O-3 `openspec_version` 写入模板 config；doctor 不一致 → FAIL。
- O-4 真机验证用临时/示例规划仓库，不污染本仓库。

### 4.11 评审裁决索引（v1.2.0，binding）

| ID | 裁决 | 落点 |
|---|---|---|
| R-1 | worktree 感知的 PR 解析 + 主分支校验 | G-11 |
| R-2 | git-branch 用锁 ref，不再用工作分支 | L-3、V-2 |
| R-3 | BLOCKED 仅认 claim 之后的新提交；release 彻底清 claim | L-6 |
| R-4 | inplace 串行；init 缺省 lockfile | V-10、N-2 |
| R-5 | 只有 merge 勾选；L21 | T-17、N-5 |
| S-1 | 可选 human_approvers | H-6、C-9、T-14 |
| S-2 | PR/CR 主分支分别判定 | V-8 |
| S-3 | none 的 STALE 用 mtime | L-4 |
| S-4 | kb push 分平台 shell | KB 命令实现（M6） |
| S-5 | 无 reopen；FAIL → release | V-11 |
| S-6 | I-2 hook 不可执行时串行模拟并记录 | 测试策略 |
| S-7 | register 重名需 --force | C-8 |

## 5. 里程碑与验收

| M | 交付 | 验收 |
|---|---|---|
| M1 | 骨架、cli(UTF-8)、config+登记表、fm、tokens、paths、util、project（worktree 感知）、register（--force）、doctor | 单测；I-9/I-12；X-2 |
| M2 | docs、state、lint L1–L10/L13–L21、digest、prune、drop、bump、human_approvers | 单测；I-10；D-1/D-2/G-1/G-2/L21 |
| M3 | lock 三后端（含锁 ref、网络检测、none STALE） | I-1/I-2/I-3；X-7；R-2/R-3 |
| M4 | vcs git(worktree/inplace, -z)、none(copy/inplace+快照) | I-4/I-7 |
| M5 | boot/claim(os、inplace 串行)/release/block/scope/submit(平台 verify)/board | I-5；X-5/X-6；R-4 |
| M6 | merge（PR/CR 分别校验）、kb（分平台 shell） | I-6 |
| M7 | repo-multigit、L11/L12 | I-8 |
| M8 | init 模板（含吸收 prototype 的 AGENTS/docs/openspec 骨架、L21 措辞）、入口脚本、.gitattributes、procedures、全局指针；删除 `prototype/` | init 产物 lint 通过 |
| M9 | OpenSpec 安装/验证、Windows 全量验证、CI 双平台配置、README | I-11；X-1…X-8；§11.3 可执行部分 |

每个里程碑结束：全量 `unittest` 通过 + 一次提交（`M<n>: <summary>`）。

## 6. 测试策略

- 单测覆盖设计 §11.1 全部条目（含 L18/L19/L20/L21、HUMAN 行、digest、paths、fnmatchcase）。
- 集成 I-1~I-12、D-1/D-2、G-1/G-2、X-1~X-8 用 `tempfile` + 真实 git；并发用
  `multiprocessing`/`subprocess` 同时启动两个 `relay claim`。
- I-12：在任务 worktree 内运行 `claim` 与 `board`，claims/ 与 tasks.md 必须读写主 worktree。
- R-2：并发 acquire 恰一个成功；release 后可重新 claim 且复用工作分支（V-2）。
- R-3：BLOCKED → release → 重新 claim → 状态为 CLAIMED 而非 BLOCKED。
- R-4：inplace 下第二个 claim 退出码 1，原因 `inplace isolation: serial only`。
- L21：勾选但仍有 claim / 缺 submitted_at 为 ERROR 的正反例。
- I-2 用本地 bare 远端（`git init --bare` + 文件路径 remote）复现 push 拒绝；pre-receive
  hook 为 `#!/bin/sh`；若无法执行则退化为串行竞态模拟并在测试输出中记录（S-6）。
- I-8 用临时 `repo` 桩脚本置于 PATH 前部；Windows 上该场景按 SR-VCS-7 断言报错。
- I-11/X-8 在 OpenSpec 缺失时 skip；M9 已安装 2.5.0 并启用。**I-11 的本地实机证据仅 Windows
  11**；WSL 内 OpenSpec shim 无 Node，相关两项按 skip 记录，不计为 PASSED。GitHub CI 的
  ubuntu 作业是独立证据，见 `docs/verification.md`（11.3）。
- 所有测试不得写本仓库；通过 `RELAY_HOME`/`RELAY_NOW` 隔离。

## 7. 风险与缓解

| 风险 | 缓解 |
|---|---|
| OpenSpec 不支持 packets 目录 | 已实测 2.5.0 原生支持；SR-OS-3 未启用，L6 保持约束 |
| Linux 执行环境 | WSL Ubuntu 全量通过；Windows-only `repo` guard 与 WSL 无 Node 的 OpenSpec 测试按 skip 记录；CI 配置覆盖双平台 |
| planning-git 竞态在本地 bare 仓库难复现 | pre-receive hook 强制拒绝非快进；必要时串行化 |
| L18 与 glob 通配符冲突 | 只对字面段检查非法字符；通配符豁免（T-13） |
| L17/L18 误报 | L17 为 WARN；L18 仅字面路径，规则明确 |
| Windows 260 路径限制 | worktree 短路径；doctor 检查 core.longpaths |
| 时间相关测试不稳定 | `RELAY_NOW` 注入 |
| 用户目录污染 | `RELAY_HOME` 测试钩子；全局指针需显式确认 |
| 链接 worktree 中的 PR 定位错误 | G-11 主 worktree 解析；I-12 覆盖 |

## 8. 待决问题状态

| ID | 状态 |
|---|---|
| Q1 | **已解决**：OpenSpec 2.5.0 锁定，模板 `openspec_version` 与 README 一致 |
| Q2 | **已解决**：2.5.0 原生支持 `packets/`，未启用 SR-OS-3 |
| Q3 | `push_cmd` 模板留空（手动），`relay kb push` 提供占位符与指导 |
| Q4 | repo-multigit 默认 `integrate: gerrit` |
| Q5 | 不涉及本仓库 |
| Q6 | 按设计默认（接口/并发相关必审，其余抽审） |
| Q7 | 小改动 `human_gates=["H2"]` |

## 9. 验收标准

- 设计 §11.3 可执行部分：单测/集成全绿；`relay doctor` 在 Windows 0 FAIL（repo 项 N/A）；
  临时小 change 已走完 §9 全流程（含人工闸门与 digest），见 `docs/e2e-transcript.md`。
- 双平台 CI 配置就绪（`.github/workflows/ci.yml`）；Windows 与 WSL Ubuntu 已本地执行。
  GitHub Actions run `52477615192`（commit `632a236`）的 `ubuntu-latest` 与 `windows-latest`
  作业均通过（X-8 PASSED）；首轮 run `52471854400` 的 Windows 失败已由路径归一化修复。
- 无第三方 Python 依赖；`python -m unittest discover -s tools/relay/tests` 绿色。
- M8 完成后仓库内不再有 `prototype/`，模板源为唯一骨架来源。

## 10. 实现结果（2026-12-29）

- M1–M9 全部完成，`impl/relay-v1` 已合入 `main`。
- Windows 11：146 tests，144 passed，2 skipped（真实 `repo` 仅 Linux）。
- WSL Ubuntu：146 tests，143 passed，3 skipped（Windows-only `repo` guard；WSL OpenSpec
  shim 无 Node）；`repo-multigit` copy/repo-start 实测通过。
- `relay init` 产物 lint 0 error/0 warning；OpenSpec schema valid 且 packets 原生。
- I-11 的本地实机证据仅 Windows 11；WSL 两项 OpenSpec 测试因 shim 无 Node 按 skip 记录。
- 端到端记录：`docs/e2e-transcript.md`（H1/H2/H3、digest、2 claims、submit、2 merges、
  archive、prune、lint clean、doctor 0 failure）。
- 实现期间修复：模板 `openspec/config.yaml` YAML 引号、Windows `.cmd` 无法由
  `subprocess` 直接解析导致 doctor 误报、registry 绝对路径测试的跨平台假设。
- 详细证据（追溯矩阵、I-2 hook、X-7 方法、规模基准）见 `docs/verification.md`。
- NFR-2 规模基准未通过：100 changes / 1000 packets 下 Windows `board` 中位 30.710 s、
  `lint` 32.037 s（`boot` 1.166 s、`digest` 0.447 s）；WSL `board` 超过 13 分钟未完成被终止。
  未在本轮修复（评审要求不加新功能），证据与根因见 `docs/verification.md` E-4。

## 11. v1.4 变更（2026-12-29，review patch）

| ID | 决策 |
|---|---|
| V4-1 | 删除 L1 白名单与 L2 token 预算；`tokens.py` 只保留给模板自检（AGENTS.md ≤1500 tok 测试） |
| V4-2 | `relaylib/lifecycle.py`：登记分类、引用解析（Markdown 链接按文件相对路径，反引号仅 `docs/`、`openspec/` 开头的 `.md`）、structural（lint 与 scan-docs 共用）、periodic（仅 scan-docs） |
| V4-3 | `relay retire` 不自动提交；归档文件名 `<date>-<去掉 docs/ 后以 __ 扁平化>`，重名追加 `-2…` |
| V4-4 | `fm.set_scalars` 原址写 frontmatter 标量，保留其它行（含列表）；用于 retire 与 release --fail |
| V4-5 | `relaylib/yamlsub.py` 受限 YAML；`models.yaml` 缺失时使用内置角色档位、模型 id 为空 |
| V4-6 | config.json `roles.<r>.tier` 改为可选，`models.yaml` 优先；模板 roles 不再写 tier |
| V4-7 | `release --fail`：仅 SUBMITTED（否则需 `--force`）、不要求本人 claim；先释放锁再写 packet |
| V4-8 | sync-agents 只覆盖带生成标记的文件；dispatch 用 `shutil.which` 解析 argv[0]、不捕获输出（流式） |
| V4-9 | 验证：Linux / Python 3.12 与 Windows 11 / Python 3.13 全量 178 tests（各 3 skip）通过；真实 Claude Code/Codex CLI 未验证 |

## 12. v1.2.1 评审补遗

### 12.1 Deviations from design

设计 v1.2 的 §6.1 包结构列出 `vcs/repo_multigit.py` 与 `commands/lint_cmd.py`，且没有
`session.py`、`common.py`。实现采用表中的名称；设计 v1.3 与后续文档更新已把 §6.1 同步为
这些名称。除此之外没有行为偏差。

| 实现 | 设计 v1.2 名称 | 职责 | 原因 |
|---|---|---|---|
| `vcs/repo.py`（`RepoVcs`） | `vcs/repo_multigit.py` | `repo-multigit` 的 repo-start/copy 后端 | 后端枚举是 `git`/`none`/`repo`，文件名与 `git.py`、`none.py` 对齐，去掉冗余 `_multigit` 后缀；`vcs/__init__.py` 的 `make_vcs` 选择它 |
| `commands/lint.py` | `commands/lint_cmd.py` | `relay lint` 的 CLI 入口；规则实现仍在 `relaylib/lint.py` | 命令模块统一按子命令命名（`boot.py`、`claim.py`、`merge.py`……），`_cmd` 后缀不一致 |
| `commands/session.py`（新增） | 无 | boot/claim/merge 共用的 packet 定位、人工闸门判断、binding 查找、boot payload 与渲染 | 避免 boot 与 claim/merge 重复实现同一套解析，也避免命令模块间循环导入 |
| `commands/common.py`（新增） | 无 | `load_project(args)`：解析 project、加载配置、输出未知 key 警告、解析 workspace | 所有命令共用同一初始化路径，避免各命令复制 project/config 解析 |

### 12.2 Design v1.2 → v1.3 变更摘要

实际 diff：`SpecRelay-Detailed-Design.md` 由 v1.2.0 到 v1.3.0，21 insertions / 6 deletions，
触及以下章节：

- 文首：版本与变更记录改为 v1.3，列出 R-1–R-5、S-1–S-3、I-12。
- §2.1 状态机：BLOCKED 仅在 claim 存在时派生，只认 `claimed_at` 之后的最新提交；release 彻底清除状态。
- §4 配置：新增可选 `human_approvers`（`"Name <email>"`，L19 用 git blame 校验作者）。
- §6.3 Lock：`git-branch` 从工作分支改为 `refs/relay/locks/<change>/<T>` 的 create-only ref；新增 SR-LOCK-7。
- §6.4 VCS：新增 SR-VCS-8，inplace 同一代码根串行。
- §7.1 项目定位：链接 worktree 解析到主 worktree；PR 主分支校验。
- §7.13 Lint：L19 增加 human_approvers 作者校验；新增 L21（只有 merge 能勾选 tasks.md）。
- §11.2 测试：新增 I-12（在任务 worktree 内运行 claim/board）。

### 12.3 I-11 证据范围

I-11（真实 OpenSpec：schema 识别、packets 目录生成）的本地实机证据仅来自 **Windows 11 +
OpenSpec 2.5.0**。WSL Ubuntu 继承的 Windows `openspec` shim 没有 Linux `node`，两项 OpenSpec
测试按 skip 记录，不计为 PASSED。GitHub Actions 的 ubuntu 作业是独立证据，见
`docs/verification.md`；不得把 WSL 的 skip 当成 Linux 实机 I-11 通过。
