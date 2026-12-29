---
doc: specrelay-detailed-design
version: 1.3.0
audience: implementing agent (Claude Code / Codex) + human reviewer
status: implemented
verified: 2026-12-29 (Windows 11 + WSL Ubuntu, OpenSpec 2.5.0)
---
# SpecRelay — Detailed Design v1.3

> 本文档是给本地 agent 实现用的**规范性设计**。关键词 MUST / SHOULD / MAY 按 RFC 2119 理解。
> 每条需求有 ID（`SR-xxx`），实现与测试须引用这些 ID。
> 标注：**[VERIFIED]** 已在原型中实测；**[TO-VERIFY]** 需实现时在真实环境确认。
> 变更：v1.1 新增 §14 跨平台；v1.2 人的审批规则并入 §3.3/§7/§9（无独立 §15）、`relay digest`、lint L19–L20；
> v1.3 评审裁决 R-1–R-5（worktree PR、锁 ref、BLOCKED 派生、inplace 串行、L21）、可选 `human_approvers`（S-1）、
> PR/CR 分支校验（S-2）、none STALE（S-3）、I-12。

---

## 0. 背景与目标

### 0.1 要解决的问题
长期项目中 agent 生成的文档和记忆持续膨胀，后续 agent 偏离主线；项目需要多 agent、多 context 并行开发，并由**高成本模型 + 人**负责需求/设计、**低成本模型**负责全部编码。

### 0.2 需求（来自用户）
| ID | 需求 |
|---|---|
| UR-1 | 文档驱动 agent 开发 |
| UR-2 | 高成本模型+人产出需求与设计；人看的精简 high-level 文档 + 低成本模型看的详细规范；代码全部由低成本模型完成且不跑偏 |
| UR-3 | 文档规模可控：项目级 design/spec/progress 唯一一组，原址更新+版本+delta，与进度一致；删除过期/放弃设计；feature 文档持续更新，完成后归档，放弃/错误的删除 |
| UR-4 | 有知识库（如 PALK）时，把提炼的知识更新到知识库 |
| UR-5 | 跨 agent、跨 context 开发；新 context 只需极少提示词即可接上进度 |
| UR-6 | 少占 context，有成本意识 |
| UR-7 | 同一工程方便给不同 agent 使用 |
| UR-8 | 多 agent、多 context **并行**开发多任务 |
| UR-9 | 启动目录可能不在 git 内；代码可能是单 git、`repo` 多 git 树或无版本管理 |
| UR-10 | Windows 与 Linux 都能使用，且可混合使用 |
| UR-11 | 人必须能审阅并审批需求（spec），而不只是 high-level design |

### 0.3 非目标
- 不实现 agent 本身、不调用模型 API、不做调度守护进程（无常驻进程）。
- 不 fork 或修改 OpenSpec 源码。
- 不替代 CI；只提供可被 CI 调用的检查命令。

---

## 1. 依赖

### 1.1 运行时依赖
| 依赖 | 版本要求 | 用途 | 必需性 | 备注 |
|---|---|---|---|---|
| Python | ≥ 3.10 | relay CLI | MUST | **仅标准库**；禁止引入第三方包（SR-DEP-1） |
| git | ≥ 2.25（需 `git worktree`） | 规划仓库、锁、单 git 代码根 | MUST | 规划根始终是 git 仓库 |
| OpenSpec CLI (`@fission-ai/openspec`) | 锁定 **2.5.0**（`openspec_version` 已写入模板） | 规格/变更/归档/工作流/自定义 schema | MUST（规划侧） | npm 安装需 Node.js ≥ 22.20.0；也可用独立二进制 [TO-VERIFY 版本] |
| Node.js | ≥ 22.20.0 | 仅当用 npm 安装 OpenSpec | MAY | 独立二进制安装时不需要 |
| PowerShell 7 (`pwsh`) | ≥ 7.0 | Windows 上执行 packet verify 与入口脚本 | Windows 上 MUST | |
| Google `repo` 工具 | 任意可用版本 | `vcs=repo-multigit` 时隔离与检查 | MAY | 仅 Linux |
| Coding agents | Claude Code / Codex / Copilot / Gemini CLI 等 | 执行角色 | 至少一个 | 通过 AGENTS.md 统一接入 |

### 1.2 开发/测试依赖
| 依赖 | 用途 |
|---|---|
| Python `unittest`（标准库） | 单元与集成测试（pytest 可选兼容，非硬依赖） |
| git | 测试中创建临时仓库 |
| 可选：OpenSpec CLI | `tests/integration/test_openspec_e2e.py`，未安装时 skip |
| CI：ubuntu-latest + windows-latest | 跨平台矩阵（§14.6） |

### 1.3 组件依赖关系
```text
            ┌────────────────── Coding agents (Claude Code, Codex, ...) ──────────────────┐
            │  read AGENTS.md (global pointer → project)   run `relay ...` / OpenSpec skills │
            └───────────────┬───────────────────────────────────────┬────────────────────┘
                    relay CLI (Python stdlib)                OpenSpec CLI + skills
        ┌───────────┬───────┴─────┬────────────┬───────────┐   (propose/apply/verify/archive,
        │ project   │ lock        │ vcs        │ docs/lint │    custom schema "relay",
        │ resolver  │ backends    │ backends   │ digest    │    config.yaml context/rules)
        └─────┬─────┴──────┬──────┴─────┬──────┴─────┬─────┘            │
     ~/.relay/projects.json│   git / repo / hashing  │                  │
                    planning repo (git) ◄────────────┴──────────────────┘
                    code root (git | repo-multigit | none)
                    knowledge base (PALK via push_cmd)
```
依赖方向：relay **读取** OpenSpec 产物文件（`openspec/changes/**`, `openspec/specs/**`），**不调用** OpenSpec 内部 API；仅在 `relay doctor` 中以子进程调用 `openspec --version` 与 `openspec schema which relay`。

---

## 2. 概念模型

| 概念 | 定义 |
|---|---|
| Planning root (PR) | 规划仓库根目录，git 仓库，含 `openspec/`、`docs/`、`tools/relay/`、`AGENTS.md` |
| Code root (CR) | 代码所在根目录；可等于 PR，也可在别处 |
| Capability spec | `openspec/specs/<cap>/spec.md`，系统**现状**的规范，唯一事实来源 |
| Change | `openspec/changes/<change>/`，一个 feature/修复的全部进行中文档 |
| Packet | `openspec/changes/<change>/packets/T-xx.md`，低成本模型的自包含任务包 |
| Task key | `<change>/<T-id>`，全局唯一任务标识 |
| Claim | 对某 task key 的独占认领（锁） |
| Role | architect（高成本+人）、executor（低成本）、reviewer（高成本、新 context）、integrator（合并者，可由 architect 兼任） |

### 2.1 任务状态机（SR-STATE-1）
```text
            claim                 commit "BLOCKED: q"
  READY ───────────► CLAIMED ─────────────────────► BLOCKED
    ▲                   │  ▲                           │
    │ release           │  └──── (architect 改 packet 后 release → READY) ┘
    │                   │ relay submit (verify + scope)
    │                   ▼
    └──── reopen ──── SUBMITTED ── relay merge ──► DONE（tasks.md 勾选）
```
- READY：packet 存在、tasks.md 未勾选、依赖全部 DONE、无 claim、`os` 允许本机。
- PENDING（派生）：依赖未完成。STALE（派生）：见 SR-LOCK-4。
- 状态**不存储于单一文件**，由以下来源派生（SR-STATE-2）：
  - DONE ← `tasks.md` 勾选（仅 integrator 通过 `relay merge` 写）
  - CLAIMED/SUBMITTED ← claim 文件（`submitted_at`）
  - BLOCKED ← 仅在 claim 存在时派生，且只认 `claimed_at` 之后产生的提交中最新一条以 `BLOCKED: <q>` 开头；
    该窗口内无新提交时取 claim 文件 `blocked` 字段；`release` 彻底清除 claim 状态

---

## 3. 目录与文件规范

### 3.1 规划仓库布局（SR-LAYOUT-1）
```text
<PR>/
├── AGENTS.md                         # 项目协议（唯一入口）≤ 1500 tok
├── CLAUDE.md                         # 仅一行: @AGENTS.md
├── GEMINI.md                         # 一行指向 AGENTS.md
├── .github/copilot-instructions.md   # 一行指向 AGENTS.md
├── .gitattributes                    # 见 §14.5
├── openspec/
│   ├── config.yaml                   # schema: relay + constitution(context) + rules + operations
│   ├── schemas/relay/{schema.yaml,templates/*.md}
│   ├── specs/<cap>/spec.md           # 现状（R-id）
│   └── changes/
│       ├── <change>/{proposal,clarify,design,analysis,tasks}.md, specs/<cap>/spec.md, packets/T-*.md
│       └── archive/<date>-<change>/proposal.md   # prune 后仅此文件
├── docs/
│   ├── DESIGN.md                     # 人看 high-level，版本化
│   ├── DECISIONS.md                  # 活跃决策 + 放弃一行记录
│   └── knowledge/{inbox.md,cards/K-*.md}
├── claims/<change>__<T-id>.json      # 锁文件（非文档）
├── snapshots/<change>__<T-id>.json   # vcs=none 的哈希快照（非文档，gitignore）
└── tools/relay/
    ├── relay.py, relay, relay.cmd, relay.ps1   # 入口
    ├── relaylib/                     # 实现包（§6）
    ├── procedures/*.md               # 角色程序
    ├── config.json                   # 项目配置（§4）
    └── tests/
```

### 3.2 文档白名单（SR-DOC-1）
`relay lint` MUST 将以下 glob 之外的 `*.md`（位于 `openspec/` 与 `docs/` 下，排除 `openspec/schemas/**`）报为错误：
```
docs/DESIGN.md, docs/DECISIONS.md, docs/knowledge/inbox.md, docs/knowledge/cards/*.md,
openspec/specs/*/spec.md,
openspec/changes/*/{proposal,clarify,design,analysis,tasks}.md,
openspec/changes/*/specs/*/spec.md, openspec/changes/*/packets/T-*.md
```
`openspec/changes/archive/**` 中除 `proposal.md` 外的文件 → WARN（提示 `relay prune`）。

### 3.3 文档受众与人的职责（SR-DOC-2/3，对应 UR-2、UR-11）
“受众”表示文档**为谁优化写法**，不表示谁可以读。**需求的所有权在人，人必须审批 spec。**

| 文档 | 编写 | 写法优化对象 | 人的职责 | 人读多少 |
|---|---|---|---|---|
| docs/DESIGN.md | architect + 人 | 人 | 共同编写、审批 | 全文 |
| proposal.md | architect + 人 | 人 | **审批（闸门 H1）** | 全文 |
| clarify.md | architect 提问，人回答 | 人 | 回答阻塞问题 | 全文 |
| changes/*/specs/ delta | architect | 人与 agent 都可读 | **审批（闸门 H2，最重要）**：需求与验收场景是否正确、完整 | 全文（delta 本身短） |
| design.md | architect | agent | **审阅（闸门 H3）**：接口、线程/内存所有权、关键取舍 | 重点章节 |
| analysis.md | architect | 两者 | 确认 GATE 结论并签 HUMAN 行 | 结论段 |
| packets/T-*.md | architect | 低成本模型 | 抽查（接口/并发相关必看 Contract） | 抽查 |
| openspec/specs/（现状全集） | 由 archive 合并 | 两者 | 需要时查阅，用 `relay digest` 看索引 | 按需 |

executor MUST NOT 被要求阅读 DESIGN.md 或 capability spec；所需事实必须内联在 packet 中。
人看 spec 的全局视图由 `relay digest` 按需生成（§7.18），**不得**为人另外维护一份 spec 副本。

### 3.4 文件格式

#### 3.4.1 Frontmatter 子集（SR-FMT-1）
relay 自带解析器，仅支持：
```yaml
key: scalar
key: [a, b, c]
key:
  - item
```
其它 YAML 语法 MUST 报 lint 错误（L15），不得静默忽略。

#### 3.4.2 Requirement（SR-FMT-2、SR-FMT-7）
- 标题 MUST 为 `### Requirement: R-<AREA>-<NNN> <name>`，正则 `^###\s+Requirement:\s*(R-[A-Z0-9]+-\d{3})\b`。
- 标题下第一段 MUST 是 1–2 行自包含陈述：`The system SHALL ...`（中文：`系统必须……`），供人审阅与 digest 使用。
- 场景用 `#### Scenario:` + WHEN/THEN；每条需求 ≤ 5 个场景（超出 WARN）。
- 需求不写实现细节（函数名、文件路径），这些属于 design.md 与 packet。

#### 3.4.3 tasks.md（SR-FMT-3）
```markdown
## Tasks
- [ ] T-01 <title>
- [x] T-02 <title>
```
每行正则 `^- \[( |x)\] (T-\d{2,3}) (.+)$`；除标题与空行外不得有其它内容；只有 `relay merge` 勾选。

#### 3.4.4 Packet（SR-FMT-4）
```markdown
---
id: T-03
title: Bundler timeout handling
spec_refs: [R-BRK-001, R-BRK-004]
depends_on: [T-01]
os: [linux]                                # 可选，缺省=任意（§14.4）
projects: [vendor/qcom/proprietary/camx]   # 仅 repo-multigit 时必填
files_allowed:
  - vendor/qcom/proprietary/camx/src/broker/bundler.c
  - vendor/qcom/proprietary/camx/test/broker/test_bundler.c
files_forbidden:
  - vendor/qcom/proprietary/camx/src/broker/include/*.h
verify:                                    # 通用
  - python -m unittest tests.test_bundler
verify_linux:
  - make -C vendor/qcom/proprietary/camx/test broker_tests
verify_windows:
  - pwsh -File tools/build.ps1 -Target broker_tests
verify_timeout: 1800
budget_tokens: 2500
---
# T-03 Bundler timeout handling
## Goal
## Context
## Contract
## Steps
## Do not
## Acceptance
## Verify
## If blocked
```
必填：`id,title,spec_refs,files_allowed`，且 `verify`/`verify_linux`/`verify_windows` 至少一个非空；必含 8 个二级标题。路径相对 **CR**、POSIX 风格，glob 语义 `fnmatch.fnmatchcase`。

#### 3.4.5 Claim 文件（SR-FMT-5）
`claims/<change>__<T-id>.json`
```json
{ "key": "add-bundler/T-03", "agent": "codex", "role": "executor", "host": "hangyao-pc", "os": "windows",
  "claimed_at": "2026-12-26T11:24:44+08:00", "workdir": "C:/wt/add-bundler-T03",
  "isolation": "worktree", "branch": "task/add-bundler/T-03",
  "snapshot": "", "blocked": "", "submitted_at": "" }
```

#### 3.4.6 项目登记表（SR-FMT-6）
`~/.relay/projects.json`（Windows：`%USERPROFILE%\.relay\projects.json`），每台机器各自维护：
```json
{ "projects": { "camera-broker": {
    "planning_root": "/home/hangyao/plans/camera-broker",
    "code_root": "/local/mnt/workspace/hangyao/lpai-tree",
    "worktree_base": "/local/mnt/workspace/hangyao/wt" } } }
```

---

## 4. 配置 `tools/relay/config.json`（SR-CFG-1）

```json
{
  "schema_version": 1,
  "project": "camera-broker",
  "openspec_version": "<pin>",
  "workspace": { "code_root": "<relative to PR, optional>", "vcs": "git|repo-multigit|none",
                 "isolation": "worktree|repo-start|copy|inplace", "worktree_base": "<relative, optional>",
                 "integrate": "merge|gerrit" },
  "lock": { "backend": "planning-git|lockfile|git-branch", "remote": "origin", "stale_hours": 24 },
  "recent_deltas": 5,
  "human_gates": ["H1", "H2", "H3"],
  "human_approvers": [],
  "budgets": { "<glob>": 0 },
  "allowed_docs": [ "<glob>" ],
  "packet": { "required_keys": [], "required_sections": [], "max_files_allowed": 5 },
  "scope_ignore": [],
  "roles": { "<role>": { "tier": "high|low", "read": [], "rules": [], "on_done": [] } },
  "knowledge": { "backend": "palk|none", "push_cmd": "", "note": "" }
}
```
- config.json 入库共享，MUST NOT 含绝对路径；每台机器的绝对路径来自登记表（优先级更高，§14.2）。
- 加载校验：未知 key → WARN；缺必需 key / 枚举非法 → 退出码 2。
- 合法组合：`git`→`worktree|inplace`；`repo-multigit`→`repo-start|copy|inplace`；`none`→`copy|inplace`。
- `human_gates` 最少保留 `H2`。
- `human_approvers`（可选）：`"Name <email>"` 列表；设置后 L19 要求 `HUMAN:` 行由列表内审批者提交
  （`git blame` 作者邮箱匹配），未设置则不做作者校验。

默认预算（tokens）：
| glob | 上限 |
|---|---|
| AGENTS.md | 1500 |
| docs/DESIGN.md | 3000 |
| docs/DECISIONS.md | 2500 |
| openspec/specs/*/spec.md | 4000 |
| openspec/changes/*/proposal.md | 900 |
| openspec/changes/*/design.md | 5000 |
| openspec/changes/*/packets/T-*.md | 2500 |
| docs/knowledge/inbox.md | 1500 |
| docs/knowledge/cards/*.md | 700 |

---

## 5. OpenSpec 集成（SR-OS）

### 5.1 `openspec/config.yaml`（SR-OS-1）
- `schema: relay`
- `context`：项目 constitution（≤ 40 行），含：文档驱动规则、受众与人审批规则、R-id 与首段 SHALL 格式、事实标注、lint 要求、Build/Test 命令。
- `rules`：proposal ≤60 行；clarify 阻塞问题须 RESOLVED；specs 用 R-id + SHALL 首段 + WHEN/THEN；design 为 agent 版详细设计；analysis 以 `GATE:` 结尾并留 HUMAN 行；tasks 每行一个 packet；packets 自包含、≤2.5k tok、≤5 文件。
- `operations.apply.guidance` / `operations.archive.guidance`：指向 relay boot/claim/submit/prune 及知识提炼。
- OpenSpec 的 context/guidance 是提示级、不强制；强制由 relay 检查实现。

### 5.2 自定义 schema `relay`（SR-OS-2）
```text
proposal →(H1)→ clarify → specs(dir) →(H2)→ design →(H3)→ analysis → tasks → packets(dir)
```
artifact 字段：`id, generates, description, template, instruction, requires`。
**[VERIFIED 2026-12-29]** OpenSpec 2.5.0 原生支持 `packets/` 目录型产物：`openspec schema which relay`、`schema validate relay`、`instructions packets --change <c>` 均通过，instruction 输出 `Write to: .../packets/`。**未启用 SR-OS-3 降级**；lint L6 仍作一致性兜底。

### 5.3 职责划分（SR-OS-4）
| 能力 | 负责方 |
|---|---|
| 变更创建、artifact 生成、apply、verify、archive（delta 合并进 specs） | OpenSpec |
| 角色化 boot、项目定位、认领/锁、隔离、范围检查、提交、合并、看板、lint、digest、prune、drop、DESIGN 版本、知识推送 | relay |

---

## 6. relay 软件架构

### 6.1 包结构（SR-ARCH-1）
```text
tools/relay/
├── relay.py                 # sys.path 注入 + relaylib.cli.main()
├── relay / relay.cmd / relay.ps1
└── relaylib/
    ├── __init__.py          # __version__
    ├── cli.py               # argparse 分发；统一退出码；启动时 stdout/stderr 设为 UTF-8
    ├── config.py            # 加载/校验 config.json + 登记表覆盖，路径解析
    ├── project.py           # 项目定位（PR/CR）、登记表
    ├── fm.py                # frontmatter 子集解析/写回
    ├── docs.py              # changes、tasks、packets、R-id、陈述、场景、gate、HUMAN 行
    ├── state.py             # 任务状态派生（§2.1）
    ├── tokens.py
    ├── paths.py             # POSIX 化、fnmatchcase、Windows 文件名检查
    ├── lint.py              # L1–L21
    ├── lock/{base,planning_git,lockfile,git_branch}.py
    ├── vcs/{base,git,repo,none}.py
    ├── commands/{boot,claim,release,block,scope,submit,board,merge,lint,digest,
    │             prune,drop,bump,kb,register,doctor,init,session,common}.py
    └── util.py              # 时间、原子写、子进程封装（list 参数、超时）
```

### 6.2 后端接口（SR-ARCH-2）
```python
class LockBackend(Protocol):
    def acquire(self, key: str, claim: dict) -> bool: ...      # 原子；失败返回 False
    def release(self, key: str) -> None: ...
    def get(self, key: str) -> dict | None: ...
    def list(self) -> dict[str, dict]: ...
    def update(self, key: str, **fields) -> None: ...

class VcsBackend(Protocol):
    def prepare(self, key: str, packet: "Packet") -> Path: ...                  # 返回 workdir
    def changed_files(self, workdir: Path, packet: "Packet") -> list[str]: ...  # 相对 CR，POSIX
    def last_message(self, workdir: Path) -> str | None: ...
    def integrate(self, key: str, workdir: Path, packet: "Packet") -> None: ...
    def cleanup(self, key: str, workdir: Path) -> None: ...
```

### 6.3 Lock 后端（SR-LOCK）
| backend | acquire 算法 | 原子性来源 |
|---|---|---|
| `planning-git` | `git pull --ff-only` → 若 `claims/<k>.json` 已存在则失败 → 写文件 → commit `claim <k>` → `git push`；push 被拒 → `git reset --hard @{u}` 回滚并返回 False | 远端拒绝非快进 push |
| `lockfile` | `os.open(path, O_CREAT\|O_EXCL\|O_WRONLY)` | 本地文件系统原子创建 |
| `git-branch` | `git -C CR update-ref refs/relay/locks/<change>/<T> <HEAD-sha> ""`；失败返回 False | `update-ref` 的 create-only（old 值为空） |
- SR-LOCK-4：claim 超过 `stale_hours` 且工作目录无新提交 → STALE；仅 `relay release --force` 回收。
- SR-LOCK-5：`planning-git` 无网络时报错（退出码 3）并建议 `lockfile`，不得静默降级。
- SR-LOCK-6：`lockfile` 检测到网络路径（UNC `\\server\share`、或 `/proc/mounts` 中 nfs/cifs/smb 挂载）→ 报错。
- SR-LOCK-7：`git-branch` 的锁是 `refs/relay/locks/<change>/<T>`；`release` 只删除该 ref，工作分支
  `task/<c>/<T>` 一律保留；`--delete-branch` 显式删除工作分支。

### 6.4 VCS 后端（SR-VCS）
| vcs + isolation | prepare | changed_files | integrate |
|---|---|---|---|
| git + worktree | `git worktree add -b task/<c>/<T> <worktree_base>/<c>-<T>` | `git -C wd status --porcelain=v1 -z -uall` | 在 CR 主工作目录 `git merge --no-ff task/...` |
| git + inplace | 要求工作区干净 | 同上（CR） | 无 |
| repo-multigit + repo-start | 校验 `projects`；`repo start task-<c>-<T> <projects...>` | 每个 project：`git -C CR/<proj> status --porcelain=v1 -z -uall`，加前缀 `<proj>/` | `integrate=merge`：每个 project 内 merge；`integrate=gerrit`：只输出 `repo upload` 指令 |
| repo-multigit + copy | 仅拷贝 `projects` 子目录到 workdir | 同上（workdir） | 打印回拷清单 |
| none + copy/inplace | 对 `files_allowed` 所在目录及其父目录一层生成 SHA-256 快照 | 重新哈希比对：新增/修改/删除 | inplace 无；copy 打印回拷清单 |
- SR-VCS-6：`changed_files` 返回相对 CR 的 POSIX 路径。
- SR-VCS-7：`repo-multigit` 在 Windows 上 MUST 报错（退出码 3），提示到 Linux 侧执行。
- SR-VCS-8：`isolation=inplace`（git 或 none）同一代码根同时只允许一个 CLAIMED 任务；
  claim 遇到其它 CLAIMED 任务时退出码 1，原因 `inplace isolation: serial only`。

---

## 7. 命令规范

退出码（SR-CLI-0）：0 成功；1 检查未通过（lint/scope/verify 失败、无可领任务）；2 用法/配置错误；3 环境错误（git/openspec/repo/pwsh 缺失、网络）。
所有命令支持 `--project <name>`、`--json`（输出含 `relay_output: 1`）。

### 7.1 项目定位（SR-PROJ-1）
顺序：`--project` → 环境变量 `RELAY_PROJECT` → 自 cwd 向上查找 `tools/relay/config.json` → cwd 位于登记表某项目 CR 内 → 失败：列出登记项目，退出码 2，提示 “ask the user”。
若向上找到的根是链接 worktree（`git rev-parse --git-dir` ≠ `git rev-parse --git-common-dir`），
PR 解析为 common dir 的父目录（主 worktree）；登记表有 `planning_root` 时优先。
所有规划仓库 git 操作使用 `git -C <PR>`；claim/merge/锁写入前校验 PR 位于其主分支，否则退出码 2。

### 7.2 `relay register <name> [--planning-root P] [--code-root C] [--worktree-base W]`
写入本机登记表；P 默认当前 PR。

### 7.3 `relay doctor`
逐项 OK/FAIL/N/A：python 版本；git 版本；`openspec --version` 与 `openspec_version` 一致；`openspec schema which relay`；repo 工具（仅 repo-multigit，Windows 为 N/A）；pwsh（Windows）；CR 可达；锁后端可用；`core.autocrlf`；`core.longpaths`（Windows）；控制台编码。

### 7.4 `relay init --project <name> [--global-pointer]`
生成 §3.1 骨架（不覆盖已存在文件）：config.json、AGENTS.md 与三个指向文件、`.gitattributes`、docs 模板、procedures、OpenSpec config/schema/templates、三个入口脚本；最后提示 `openspec init --tools <...>`。`--global-pointer` 经用户确认后向 `~/.codex/AGENTS.md`、`~/.claude/CLAUDE.md` 追加 §8.3 文本。

### 7.5 `relay boot --role <r> [--change c]`（SR-BOOT）
输出 ≤ 25 行：
```text
# SpecRelay BOOT role=<r> tier=<t>
PLANNING_ROOT=... CODE_ROOT=... (vcs=..., os=..., host=...)
DESIGN v<x> | active changes: a, b
[executor, 已绑定]  TASK=<key> "<title>" status=<s> WORKDIR=<wd>
[executor, 未绑定]  NO TASK BOUND → run `relay claim` (ready here: N)
[architect/integrator/reviewer]  READY n | CLAIMED n | BLOCKED n | SUBMITTED n | AWAITING-HUMAN n
BLOCKERS: (architect/integrator)
READ ONLY: <role.read>
RULES: <role.rules>
WHEN DONE: <role.on_done>
```
- executor 绑定判定：claim 的 `host` 等于本机，且 cwd 位于其 `workdir` 内；或当前分支匹配 `task/<c>/<T>`（repo：`task-<c>-<T>`）。
- AWAITING-HUMAN：有 specs/design 但 HUMAN 行未全部 APPROVED 的 change 数。
- SR-BOOT-2：不输出 packet 正文，只输出路径。

### 7.6 `relay claim [--change c] [--task T]`（SR-CLAIM）
1. 计算本机 READY 集合（含 `os` 过滤），按 change 字典序、T 序号排序。
2. 依次 `lock.acquire`；成功则 `vcs.prepare`，更新 claim 的 workdir/branch/snapshot。
3. prepare 失败 MUST 回滚锁。
4. 输出 executor 形式的 boot + `cd <workdir>`。
5. 无可领：退出码 1，列出原因（依赖未完成/已被领/被阻塞/平台不符/等待人工审批）。

### 7.7 `relay release <key> [--force] [--delete-branch]`
释放锁、`vcs.cleanup`；非本机或非本人 claim 需 `--force`。

### 7.8 `relay block <key> --note "<question>"`
git 类：任务分支 `git commit --allow-empty -m "BLOCKED: <question>"`；同时更新 claim `blocked`。none：仅更新 claim。

### 7.9 `relay scope <key>`（SR-SCOPE）
`vcs.changed_files` 与 packet 比对：命中 `files_forbidden` → 违规；不匹配任何 `files_allowed` → 违规；忽略 `claims/**`、`snapshots/**`、`scope_ignore`。违规退出码 1。

### 7.10 `relay submit <key>`
在 workdir 依次执行 `verify` + `verify_<os>`（Linux `/bin/sh -c`，Windows `pwsh -NoProfile -Command`，超时 `verify_timeout`），任一失败退出码 1 → `relay scope` → git 类要求最新提交信息以 `<key>:` 开头 → 写 claim `submitted_at`。不写 tasks.md。

### 7.11 `relay board`（SR-BOARD）
表格：key、状态（READY/PENDING/CLAIMED/BLOCKED/SUBMITTED/DONE/STALE）、host/os、agent、workdir、阻塞问题、依赖、`os` 限制；附 lint L11 并行冲突警告与 AWAITING-HUMAN 列表。

### 7.12 `relay merge <key>`（integrator，SR-MERGE）
前置：SUBMITTED；PR 在主分支且干净。步骤：scope 复查 → `vcs.integrate` → 勾选 tasks.md 并提交 `merge <key>` → 删除 claim、`vcs.cleanup` → push（planning-git）。任一步失败立即停止并输出已完成步骤。

### 7.13 `relay lint`（SR-LINT）
| ID | 规则 | 级别 |
|---|---|---|
| L1 | 白名单外文档（§3.2） | ERROR |
| L2 | 预算超限 / >85% | ERROR / WARN |
| L3 | token 估算：ASCII 字符/4 + 非 ASCII 字符×1 | — |
| L4 | DESIGN.md 缺 version/updated，或 Recent deltas 条目 > `recent_deltas` | ERROR |
| L5 | tasks.md 行格式非法 | ERROR |
| L6 | tasks ↔ packets 一一对应 | ERROR |
| L7 | 有 tasks 但 analysis 非 `GATE: PASS` | ERROR |
| L8 | packet 必填 key/章节缺失；verify 三类全空；`files_allowed` > `max_files_allowed` | ERROR |
| L9 | `spec_refs` 未在 capability spec 或本 change delta 中定义 | ERROR |
| L10 | `depends_on` 引用不存在或成环 | ERROR |
| L11 | 可同时 READY 的任务 `files_allowed` 有交集（CR 可达时按实际文件展开，否则比较 glob 前缀） | ERROR |
| L12 | repo-multigit：`projects` 缺失或 `files_allowed` 不在 `projects` 内 | ERROR |
| L13 | knowledge card 非 `status: VERIFIED` 或无 `source` | ERROR |
| L14 | archive 下有 proposal.md 之外的文件 | WARN |
| L15 | frontmatter 含不支持语法 | ERROR |
| L16 | claim 指向不存在的 change/task | ERROR |
| L17 | spec/design 中反引号路径在 CR 不存在 | WARN |
| L18 | 仅大小写不同的同目录文件名、Windows 保留名（CON/NUL/AUX/COM1…）、路径含 `: * ? " < > \|`（扫描 PR 与 packet 中的路径） | ERROR |
| L19 | change 有 tasks，但 analysis.md 缺 `HUMAN:` 行或 `human_gates` 中任一闸门非 APPROVED；配置 `human_approvers` 时 HUMAN 行须由列表内审批者提交 | ERROR |
| L20 | 需求标题后首个非空行不是 `The system SHALL`/`MUST`/`系统必须` 开头的陈述 → ERROR；单条需求场景 > 5 → WARN | ERROR/WARN |
| L21 | 只有 `relay merge` 可勾选 tasks.md：已勾选任务仍有 claim 文件、或 merge 时 claim 缺 `submitted_at` → ERROR；已勾选任务在规划仓库历史中无 `merge <key>` 提交 → WARN | ERROR/WARN |

### 7.14 `relay prune`
删除 `openspec/changes/archive/*/` 下除 `proposal.md` 外的文件与空目录；输出数量。[VERIFIED 原型]

### 7.15 `relay drop <change> --reason "<text>" [--force]`
有 CLAIMED 任务时需 `--force` 并释放其锁；删除目录；在 `docs/DECISIONS.md` 的 `## Dropped` 下追加 `- <date> DROPPED <change>: <reason>`。[VERIFIED 原型，不含锁处理]

### 7.16 `relay bump major|minor|patch --note "<text>"`
原址更新 `docs/DESIGN.md` 的 version/updated；`## Recent deltas` 顶部插入 `- v<new> (<date>): <note>`，截断到 `recent_deltas`。[VERIFIED 原型]

### 7.17 `relay kb push`
`push_cmd` 为空：打印手动指引，退出码 0；非空：替换 `{inbox}`、`{cards}` 后执行（SR-KB-3：此处允许 shell，命令来自受信配置），透传退出码。

### 7.18 `relay digest`（SR-DIGEST）——给人的 spec 视图，不产生文件
```text
relay digest --cap broker          # 某能力现状需求索引
relay digest --change add-bundler  # 某变更 delta 摘要（审批 H2 时用）
relay digest --all
```
输出示例：
```text
broker (12 requirements)
  R-BRK-001  The system SHALL bundle frames from N streams by timestamp.   [3 scenarios]
  R-BRK-004  The system SHALL drop a bundle after the per-stream timeout.  [2 scenarios]
add-bundler delta: ADDED 2 · MODIFIED 1 · REMOVED 0
  ~ R-BRK-004  old: The system SHALL drop a bundle after a global timeout.
               new: The system SHALL drop a bundle after the per-stream timeout.
```
实现：解析 `### Requirement:` 标题、首段陈述、`#### Scenario:` 数；MODIFIED 条目对比 `openspec/specs` 中的旧陈述。

---

## 8. 协议文本

### 8.1 AGENTS.md（SR-AG-1，≤1500 tok）
MUST 包含（措辞可调，语义不可省）：
1. **Boot**：`relay boot --role <architect|executor|reviewer|integrator>`；只读其列出的文件；`relay` 不在 PATH 时用 `python tools/relay/relay.py`（Windows 可用 `py -3`）。
2. **Workspace**：PR 与 CR 可能不同；不得假设 cwd 是 CR；packet 路径相对 CR；只在 WORKDIR 工作。
3. **Roles 表**：tier、职责、禁止项。
4. **Document map**：§3.2 白名单与 §3.3 受众/人职责。
5. **Flow**：propose →(H1)→ clarify → specs →(H2)→ design →(H3)→ analysis(GATE) → tasks → packets → claim → submit → review → merge → verify → knowledge → archive → prune。
6. **Human gates**：H1/H2/H3 未签不得生成 tasks/packets；architect 用 `relay digest --change` 给人审 spec。
7. **Parallel work**：一 context 一任务；claim 即锁，失败换任务；任务分支上不得改规划文档；BLOCKED 方式；merge 仅 integrator。
8. **Hard rules**：无白名单外文档；原址更新（git 为历史）；错误/放弃设计删除并记一行；事实标注 VERIFIED/INFERRED/TODO-VERIFY；结束会话前 lint 通过。
9. **Executor card**（≤10 行）。

### 8.2 工具指向文件（SR-AG-2）
`CLAUDE.md`：`@AGENTS.md`；`GEMINI.md`、`.github/copilot-instructions.md`：一行 “Read and follow AGENTS.md in the repository root first.”

### 8.3 用户级全局指针（SR-AG-3）
追加到 `~/.codex/AGENTS.md` 与 `~/.claude/CLAUDE.md`（需用户确认，不覆盖）：
```text
If the current directory has no AGENTS.md, run `relay boot --role <role>` (add --project <name> if known).
If several projects are listed and none is specified, ask the user. Do not guess.
```
**[TO-VERIFY]** 各工具用户级文件加载路径以其当前文档为准。

### 8.4 接力提示词（SR-AG-4）
```text
Read AGENTS.md, run `relay boot --role executor`, follow it.
```
其他角色仅替换角色名；多项目时加 `--project <name>`。

### 8.5 角色程序（SR-AG-5）
`tools/relay/procedures/{architect,executor,reviewer,integrator,archive,knowledge}.md`，每个 ≤ 60 行，由 role.read 引用。architect 程序 MUST 包含：人工闸门流程、packet 编写准则（SR-PKT）、阻塞处理、精简文档规则。

---

## 9. 关键流程

### 9.1 新功能（architect + 人）
```text
/opsx:propose <change> (schema relay)
→ proposal.md ──[H1 人审批]
→ clarify.md（人回答，阻塞问题全部 RESOLVED）
→ specs/<cap>/spec.md delta ──[H2 人审批，配合 relay digest --change]
→ design.md ──[H3 人审阅重点章节]
→ analysis.md（GATE: PASS + HUMAN: H1=APPROVED H2=APPROVED H3=APPROVED by <name> <date>）
→ tasks.md → packets/T-xx.md → relay lint → commit + push
```
Packet 编写准则（SR-PKT）：自包含；Contract 可复制；≤5 文件；验收映射 R-id；verify 确定性并按平台区分；接口先行（共享接口放前置任务，其余 depends_on）；可并行任务 files_allowed 不相交。

### 9.2 并行执行（executor × N）
```text
ctx#k: "Read AGENTS.md, run relay boot --role executor, follow it."
  → NO TASK BOUND → relay claim → cd WORKDIR
  → 读 packet → 实现 → commit "<key>: <title>" → relay submit（verify + scope）→ 结束 context
  ↳ 歧义：relay block <key> --note "..." → 结束 context
```

### 9.3 审查与合并
```text
reviewer(new ctx): boot --role reviewer → 对照 packet + design 审 diff（默认 FAIL）
   PASS → integrator: relay merge <key>
   FAIL → 规划仓库修改 packet → relay release <key> → READY
```

### 9.4 阻塞处理（architect）
`relay board` → 修改 specs/design/packet（涉及需求变化须重走 H2）→ commit → `relay release <key>`。

### 9.5 完成与归档
```text
全部 DONE → /opsx:verify → 提炼知识（inbox → PALK / cards / spec）→ relay kb push
→ /opsx:archive → relay prune → DESIGN 有变化则 relay bump → relay lint → commit
```

### 9.6 放弃
整体：`relay drop <change> --reason "..."`；单个设计点错误：原文件删除 + DECISIONS.md 一行。

---

## 10. 非功能需求
| ID | 要求 |
|---|---|
| NFR-1 | 无常驻进程；每条命令独立运行，结束即退出 |
| NFR-2 | boot/board/lint/digest 在 100 个 change、1000 个 packet 规模下 < 2 s（不含网络） |
| NFR-3 | 写文件用“临时文件 + `os.replace`”原子替换 |
| NFR-4 | 外部命令带超时（默认 120 s；verify 默认 1800 s，可由 `verify_timeout` 覆盖） |
| NFR-5 | 输出默认英文、简洁；`--json` 输出稳定 schema |
| NFR-6 | 只写入 PR、CR、`worktree_base`、`~/.relay/`，以及经确认的全局指针文件 |

---

## 11. 测试计划（SR-TEST）

### 11.1 单元测试
fm 解析（三种列表、非法语法报错）；tokens；tasks 解析；R-id 与首段陈述提取；场景计数；状态派生；bump 截断无空行；lint L1–L21 正反例；依赖成环；files_allowed 交集；路径 POSIX 化与 fnmatchcase；Windows 文件名检查；HUMAN 行解析。

### 11.2 集成测试（临时目录 + git）
| 场景 | 断言 |
|---|---|
| I-1 git + worktree：两进程并发 claim 同一任务 | 恰一个成功 |
| I-2 planning-git：两个 clone 并发 claim 并 push | 恰一个成功，失败方已回滚 |
| I-3 lockfile 并发 | 恰一个成功 |
| I-4 scope：改动 allowed 外文件 | submit 失败、退出码 1 |
| I-5 BLOCKED 提交 → board 显示 → release → READY | 正确 |
| I-6 merge：tasks.md 勾选、锁释放、worktree 删除 | 正确 |
| I-7 vcs=none 快照：新增范围外文件 | scope 违规 |
| I-8 repo-multigit（CR 下多个独立 git 子目录；`repo` 用桩脚本） | changed_files 前缀正确 |
| I-9 cwd 不在任何仓库：`--project` / `RELAY_PROJECT` / 登记表 | 均成功；无信息时退出码 2 并列项目 |
| I-10 drop、prune、archive WARN | 正确 |
| I-11 （可选）真实 OpenSpec：schema 识别、packets 目录生成 | 记录结果，决定是否启用 SR-OS-3 |
| D-1 digest 条数与 spec 需求数一致 | 正确 |
| D-2 digest 显示 MODIFIED 新旧陈述 | 正确 |
| G-1 缺 HUMAN 行且有 tasks | L19 ERROR |
| G-2 需求首段非 SHALL 陈述 | L20 ERROR |
| I-12 在任务 worktree 内运行 claim/board | claims/ 与 tasks.md 读写主 worktree，不写 worktree 副本 |
| 跨平台 X-1…X-8 | 见 §14.6 |

### 11.3 验收
全部测试通过（CI 双平台矩阵）；`relay doctor` 在 Linux、Windows 上无 FAIL；以一个真实小 change 走完 §9 全流程（含人工闸门）。

---

## 12. 实现里程碑

| M | 内容 | 依赖 | 验收 |
|---|---|---|---|
| M1 | 包骨架、cli（UTF-8 输出）、config + 登记表、fm、tokens、paths（POSIX、fnmatchcase）、util（原子写、子进程 list+超时）、project 定位、register、doctor | — | 单元测试；I-9 |
| M2 | docs 读取、状态派生、lint L1–L10、L13–L21、digest、prune、drop、bump | M1 | 单元测试；I-10；D-1 D-2 G-1 G-2 |
| M3 | lock 后端 ×3（含网络路径检测） | M1 | I-1 I-2 I-3；X-7 |
| M4 | vcs：git（worktree/inplace，`-z` 解析）、none（copy/inplace+快照） | M1 | I-4 I-7 |
| M5 | boot、claim（os 过滤）、release、block、scope、submit（平台 verify）、board | M2 M3 M4 | I-5；X-5 X-6 |
| M6 | merge、kb push | M5 | I-6 |
| M7 | vcs repo-multigit（repo-start/copy、gerrit）、lint L11 L12 | M4 M5 | I-8 |
| M8 | init 模板（AGENTS.md、指向文件、.gitattributes、入口脚本、procedures、OpenSpec config/schema/templates）、全局指针 | M2 | 生成结果通过 lint |
| M9 | 真实 OpenSpec 验证与降级开关；Windows 实机验证；CI 双平台矩阵；README | M8 | I-11；X-1…X-8；§11.3 |

实现约束：每个里程碑独立提交；不引入第三方依赖；公开函数有类型注解；与本设计冲突之处 **停止，在 docs/DECISIONS.md 记录问题后询问**，不得自行改设计。

> **实现状态（2026-12-29）**：M1–M9 全部完成并合入 `main`。Windows 11 与 WSL Ubuntu
> 全量测试通过（Windows 2 skip：真实 `repo` 仅 Linux；WSL 3 skip：Windows-only guard 与
> WSL 内无法运行的 OpenSpec shim）；Linux 上 `repo-multigit` copy/repo-start 实测通过。
> 端到端流程（H1/H2/H3、digest、并行 claim、submit、merge、archive、prune、lint）见
> `docs/e2e-transcript.md`。GitHub Actions run `52477254984` 的 ubuntu-latest 与
> windows-latest 作业均通过。NFR-2 规模基准未通过（`board`/`lint` 超 2 s），证据见
> `docs/verification.md`。

---

## 13. 待确认事项
| ID | 问题 | 默认 |
|---|---|---|
| Q1 | OpenSpec 锁定版本号 | **已定：2.5.0**（模板与 README 一致） |
| Q2 | OpenSpec 是否支持 `packets/` 目录型产物 | **已实测：原生支持**，未启用 SR-OS-3 |
| Q3 | PALK 的导入接口与鉴权 | push_cmd 留空，手动 |
| Q4 | repo-multigit 合并方式 | gerrit |
| Q5 | 规划仓库远端位置与权限 | 内部 git 服务器 |
| Q6 | reviewer 是否对每个任务必审 | 接口/并发相关必审，其余抽审 |
| Q7 | 小改动的人工闸门最小集合 | `["H2"]` |

---

## 14. 跨平台（Windows / Linux）

### 14.1 支持矩阵（SR-XP-1）
| 使用方式 | 支持 | 说明 |
|---|---|---|
| 单机 Windows 或单机 Linux | MUST | 全部命令（repo-multigit 仅 Linux） |
| 同一规划仓库被 Windows 与 Linux 上的 agent 同时使用 | MUST | 各自 clone；锁用 `planning-git` |
| Windows 终端经 SSH / VS Code Remote 在 Linux 代码树上执行 | MUST | relay 与 agent 运行在 Linux 侧 |
| 两系统通过共享盘（SMB/NFS）共用目录做锁 | MUST NOT | 见 SR-LOCK-6 |
| `vcs=repo-multigit` 在 Windows 本地 | MUST NOT | 见 SR-VCS-7 |

建议：architect / reviewer 在任一系统；executor 在代码所在系统。

### 14.2 每机器路径（SR-XP-2）
- config.json 只含相对路径；绝对路径来自本机登记表 `~/.relay/projects.json`（优先）。
- claim 记录 `host`、`os`；boot 只在 `host` 一致时据此绑定任务。

### 14.3 实现规则（SR-XP-3）
| ID | 规则 | 原因 |
|---|---|---|
| XP-a | 对外路径统一 POSIX 风格、相对 CR；内部 pathlib，比较前 `as_posix()` | git 输出 `/`，Windows 原生 `\` |
| XP-b | glob 用 `fnmatch.fnmatchcase` | `fnmatch.fnmatch` 在 Windows 忽略大小写，结果不一致 |
| XP-c | lint L18 | Windows 无法检出的文件名 |
| XP-d | git 一律 `--porcelain=v1 -z` 并按 NUL 分割 | 非 ASCII/空格路径会被引号转义 |
| XP-e | 启动时 `sys.stdout/stderr.reconfigure(encoding="utf-8", errors="replace")` | Windows 控制台默认 GBK，输出 `—` 会报错 |
| XP-f | 读写显式 `encoding="utf-8"`，写入 `newline="\n"` | 防止 CRLF |
| XP-g | 子进程传 list、`shell=False`；例外：`kb push`、packet verify | 引号/转义差异 |
| XP-h | 不用符号链接、不依赖可执行位 | Windows 默认不支持 |
| XP-i | verify：Windows `pwsh -NoProfile -Command`，Linux `/bin/sh -c` | 构建命令平台相关 |
| XP-j | worktree 默认短路径；doctor 检查 `core.longpaths` | 260 字符限制 |
| XP-k | 时间 ISO 8601 带时区偏移 | 跨机器比较过期 |

### 14.4 Packet 平台字段（SR-XP-4）
`os`、`verify_linux`、`verify_windows` 见 §3.4.4。`claim` 跳过 `os` 不含本机的任务；`submit` 执行 `verify` + 本平台 `verify_<os>`，两者皆空 → ERROR。

### 14.5 入口与仓库设置（SR-XP-5）
- 入口：`tools/relay/relay`（`exec python3 "$(dirname "$0")/relay.py" "$@"`）、`relay.cmd`（`@py -3 "%~dp0relay.py" %*`，无 `py` 时回退 `python`）、`relay.ps1`。
- `.gitattributes`：
```text
* text=auto eol=lf
*.cmd text eol=crlf
*.ps1 text eol=crlf
```

### 14.6 跨平台测试（SR-XP-6）
| 场景 | 断言 |
|---|---|
| X-1 两个 clone（一个用 Windows 风格登记表路径）并发 claim | 恰一个成功 |
| X-2 Windows：boot/lint/digest 输出含 `—` 与中文 | 无编码异常 |
| X-3 `files_allowed: src/Foo.c`，改动 `src/foo.c` | 两平台均判越界 |
| X-4 `Foo.c` 与 `foo.c` 并存、文件名 `aux.c` | L18 ERROR |
| X-5 `os: [linux]` 任务在 Windows claim | 被跳过 |
| X-6 `verify_windows`/`verify_linux` | 只执行本平台命令 |
| X-7 lockfile 指向 UNC 或网络挂载 | 报错并建议 planning-git |
| X-8 CI：ubuntu-latest + windows-latest 全部测试（repo-multigit 在 Windows skip） | 全绿 |

---

## 附录 A：设计来源
| 来源 | 借鉴 |
|---|---|
| OpenSpec | 现状 spec + change delta + archive；config.yaml context/rules/operations；自定义 schema；Stores（规划与代码分离） |
| GitHub Spec Kit | constitution、clarify、analyze/checklist 质量门、converge → reviewer |
| BMAD Method | 文件交接、带上下文的 story → 自包含 packet；构建前对抗性检查 |
| Anthropic long-running harness | 状态外置、一次一个任务、独立 evaluator、默认 FAIL |
| AGENTS.md 标准 | 跨工具统一入口 |
| Spec Kitty / Conductor | git worktree 并行 agent 隔离 |

## 附录 B：与原型（prototype/）的差异
- 原型已在 Linux 上用模拟 change 实测：lint（白名单/预算/R-id/tasks↔packets/gate）、boot、scope、bump、prune、drop。**[VERIFIED]**
- 原型未在 Windows 与真实 OpenSpec CLI 上测试；已知问题：XP-b、XP-d、XP-e。
- 原型的进度写法（executor 自己勾选 tasks.md、BLOCKED 后缀写在 tasks.md）**已被本设计取代**：勾选只由 `relay merge` 执行；BLOCKED 用任务分支提交或 claim 字段表示。
- 本设计新增：项目定位与登记表、PR/CR 分离、三种锁后端、三种 VCS 后端、claim/release/block/submit/board/merge、digest、人工闸门 H1–H3、lint L8 修订与 L10–L12、L15–L20、doctor、init、全局指针、跨平台规则、包化重构。
