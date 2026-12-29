---
doc: specrelay-detailed-design
version: 1.0.0
audience: implementing agent (Claude Code / Codex) + human reviewer
status: ready-for-implementation
---
# SpecRelay — Detailed Design v1.0

> 本文档是给本地 agent 实现用的**规范性设计**。关键词 MUST / SHOULD / MAY 按 RFC 2119 理解。
> 每条需求有 ID（`SR-xxx`），实现与测试须引用这些 ID。
> 标注：**[VERIFIED]** 已在原型中实测；**[TO-VERIFY]** 需实现时在真实环境确认。

---

## 0. 背景与目标

### 0.1 要解决的问题
长期项目中 agent 生成的文档和记忆持续膨胀，后续 agent 偏离主线；项目需要多 agent、多 context 并行开发，并由**高成本模型 + 人**负责需求/设计、**低成本模型**负责全部编码。

### 0.2 需求（来自用户，按优先级）
| ID | 需求 |
|---|---|
| UR-1 | 文档驱动 agent 开发 |
| UR-2 | 高成本模型+人产出需求与设计；设计文档必须有两份：人看的精简 high-level 版 + 低成本模型看的详细规范；代码全部由低成本模型完成且不跑偏 |
| UR-3 | 文档规模可控：项目级 design/spec/progress 唯一一组，原址更新+版本+delta，与进度一致；删除过期/放弃设计；feature 文档持续更新，完成后归档，放弃/错误的删除 |
| UR-4 | 有知识库（如 PALK）时，把提炼的知识更新到知识库 |
| UR-5 | 跨 agent、跨 context 开发；新 context 只需极少提示词即可接上进度 |
| UR-6 | 少占 context，有成本意识 |
| UR-7 | 同一工程方便给不同 agent 使用 |
| UR-8 | 多 agent、多 context **并行**开发多任务 |
| UR-9 | 启动目录可能不在 git 内；代码可能是单 git、`repo` 多 git 树或无版本管理 |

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
| OpenSpec CLI (`@fission-ai/openspec`) | 当前最新 2.x；实现时锁定一个具体版本写入 `tools/relay/config.json` 的 `openspec_version` | 规格/变更/归档/工作流/自定义 schema | MUST（规划侧） | npm 安装需 Node.js ≥ 22.20.0；也可用独立二进制，无需 Node [TO-VERIFY 版本号] |
| Node.js | ≥ 22.20.0 | 仅当用 npm 安装 OpenSpec | MAY | 用独立二进制安装时不需要 |
| Google `repo` 工具 | 任意可用版本 | `vcs=repo-multigit` 时隔离与检查 | MAY | 仅 Linux 侧使用 |
| Coding agents | Claude Code / Codex / Copilot / Gemini CLI 等 | 执行角色 | 至少一个 | 通过 AGENTS.md 统一接入 |

### 1.2 开发/测试依赖
| 依赖 | 用途 |
|---|---|
| Python `unittest`（标准库） | 单元与集成测试（禁止 pytest 作为硬依赖；可选兼容） |
| git | 测试中创建临时仓库 |
| 可选：OpenSpec CLI | `tests/integration/test_openspec_e2e.py`，未安装时 skip |

### 1.3 平台
- MUST 支持 Linux 与 Windows（PowerShell 7）。路径一律用 `pathlib`；锁使用 `os.open(..., O_CREAT|O_EXCL)`（两平台原子）；禁止 `fcntl`、禁止 shell 特性依赖（`subprocess` 传 list，不用 `shell=True`，唯一例外见 SR-KB-3）。
- `repo-multigit` 后端仅在 Linux 上要求可用；Windows 上检测到该后端 MUST 给出明确错误。

### 1.4 组件依赖关系
```text
            ┌────────────────────────── Coding agents (Claude Code, Codex, ...) ──────────────────────────┐
            │  read AGENTS.md (global pointer → project)          run `relay ...`  /  OpenSpec skills       │
            └───────────────┬─────────────────────────────────────────────┬────────────────────────────────┘
                            │                                             │
                    relay CLI (Python stdlib)                     OpenSpec CLI + skills
        ┌───────────┬───────┴─────┬────────────┬───────────┐        (propose/apply/verify/archive,
        │ project   │ lock        │ vcs        │ docs      │         custom schema "relay",
        │ resolver  │ backends    │ backends   │ linter    │         config.yaml context/rules)
        └─────┬─────┴──────┬──────┴─────┬──────┴─────┬─────┘                 │
              │            │            │            │                       │
     ~/.relay/projects.json│   git / repo / hashing  │                       │
                    planning repo (git) ◄────────────┴───────────────────────┘
                    code root (git | repo-multigit | none)
                    knowledge base (PALK via push_cmd)
```
依赖方向：relay **读取** OpenSpec 产物文件（`openspec/changes/**`, `openspec/specs/**`），**不调用** OpenSpec 内部 API；仅在 `relay doctor` 中以子进程调用 `openspec --version` 与 `openspec schema which relay` 做检查。

---

## 2. 概念模型

| 概念 | 定义 |
|---|---|
| Planning root (PR) | 规划仓库根目录，git 仓库，含 `openspec/`、`docs/`、`tools/relay/`、`AGENTS.md` |
| Code root (CR) | 代码所在根目录；可等于 PR，也可在别处 |
| Capability spec | `openspec/specs/<cap>/spec.md`，系统**现状**的规范，唯一事实来源（agent 视角） |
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
    │ release           │  └──────── unblock ──────────┘ (architect 修改 packet 后 executor 重新 claim)
    │                   │ commit "<key>: title" + scope ok
    │                   ▼
    └──── reopen ──── SUBMITTED ── relay merge ──► DONE（tasks.md 勾选）
```
- READY：packet 存在、tasks.md 未勾选、依赖全部 DONE、无 claim。
- PENDING（派生）：依赖未完成。
- 状态**不存储于单一文件**，由以下来源派生（SR-STATE-2）：
  - DONE ← `tasks.md` 勾选（仅 integrator 写）
  - CLAIMED/BLOCKED/SUBMITTED ← claim 文件 + 任务分支/工作目录最新提交信息
  - BLOCKED 文本 ← 提交信息 `BLOCKED: <question>` 或 claim 文件 `blocked` 字段（无 git 代码根时）

---

## 3. 目录与文件规范

### 3.1 规划仓库布局（SR-LAYOUT-1）
```text
<PR>/
├── AGENTS.md                         # 项目协议（唯一入口）≤ 1500 tok
├── CLAUDE.md                         # 内容仅一行: @AGENTS.md
├── GEMINI.md                         # 一行指向 AGENTS.md
├── .github/copilot-instructions.md   # 一行指向 AGENTS.md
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
├── claims/                           # 锁文件（planning-git 后端）；非文档
│   └── <change>__<T-id>.json
└── tools/relay/
    ├── relay.py                      # 入口（薄壳）
    ├── relaylib/                     # 实现包（见 §6）
    ├── config.json                   # 项目配置（见 §4）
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

### 3.3 双轨文档（SR-DOC-2，对应 UR-2）
| 层级 | 人看（精简） | 低成本模型看（规范） |
|---|---|---|
| 项目 | `docs/DESIGN.md` | `openspec/specs/*/spec.md` |
| 变更 | `proposal.md` | `specs/` delta + `design.md` |
| 任务 | — | `packets/T-xx.md` |
executor MUST NOT 被要求阅读 DESIGN.md 或 capability spec；所需事实必须内联在 packet 中。

### 3.4 文件格式

#### 3.4.1 Frontmatter 子集（SR-FMT-1）
relay 自带解析器，仅支持：
```yaml
key: scalar
key: [a, b, c]
key:
  - item
  - item
```
其它 YAML 语法 MUST 报 lint 错误（不得静默忽略）。

#### 3.4.2 Requirement ID（SR-FMT-2）
capability spec 与 change delta 中需求标题 MUST 为：
`### Requirement: R-<AREA>-<NNN> <name>`，正则 `^###\s+Requirement:\s*(R-[A-Z0-9]+-\d{3})\b`。

#### 3.4.3 tasks.md（SR-FMT-3）
```markdown
## Tasks
- [ ] T-01 <title>
- [x] T-02 <title>
```
- 每行正则 `^- \[( |x)\] (T-\d{2,3}) (.+)$`；除标题与空行外不得有其它内容。
- 只有 integrator 通过 `relay merge` 勾选；executor MUST NOT 修改。

#### 3.4.4 Packet（SR-FMT-4）
```markdown
---
id: T-03
title: Bundler timeout handling
spec_refs: [R-BRK-001, R-BRK-004]
depends_on: [T-01]
projects: [vendor/qcom/proprietary/camx]   # 仅 repo-multigit 时必填
files_allowed:
  - vendor/qcom/proprietary/camx/src/broker/bundler.c
  - vendor/qcom/proprietary/camx/test/broker/test_bundler.c
files_forbidden:
  - vendor/qcom/proprietary/camx/src/broker/include/*.h
verify:
  - make -C vendor/qcom/proprietary/camx/test broker_tests
  - ./out/broker_tests --filter=bundler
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
必填 key：`id,title,spec_refs,files_allowed,verify`；必含 8 个二级标题（顺序不限）。路径相对 **CR**，glob 语义为 `fnmatch`。

#### 3.4.5 Claim 文件（SR-FMT-5）
`claims/<change>__<T-id>.json`
```json
{ "key": "add-bundler/T-03", "agent": "codex@hangyao-pc", "role": "executor",
  "claimed_at": "2026-12-26T11:24:44+08:00", "workdir": "/ws/wt/add-bundler-T03",
  "isolation": "repo-start", "branch": "task/add-bundler/T-03",
  "snapshot": "snapshots/add-bundler__T-03.json", "blocked": "" }
```

#### 3.4.6 项目登记表（SR-FMT-6）
`~/.relay/projects.json`（Windows：`%USERPROFILE%\.relay\projects.json`）
```json
{ "projects": { "camera-broker": { "planning_root": "/home/hangyao/plans/camera-broker",
                                   "code_root": "/local/mnt/workspace/hangyao/lpai-tree" } } }
```

---

## 4. 配置 `tools/relay/config.json`（SR-CFG-1）

```json
{
  "schema_version": 1,
  "project": "camera-broker",
  "openspec_version": "<pin, e.g. 2.4.2>",
  "workspace": {
    "code_root": "../lpai-tree",
    "vcs": "git | repo-multigit | none",
    "isolation": "worktree | repo-start | copy | inplace",
    "worktree_base": "../wt"
  },
  "lock": { "backend": "planning-git | lockfile | git-branch", "remote": "origin", "stale_hours": 24 },
  "recent_deltas": 5,
  "budgets": { "<glob>": <tokens> },
  "allowed_docs": [ "<glob>" ],
  "packet": { "required_keys": [...], "required_sections": [...], "max_files_allowed": 5 },
  "roles": { "<role>": { "tier": "high|low", "read": [...], "rules": [...], "on_done": [...] } },
  "knowledge": { "backend": "palk|none", "push_cmd": "", "note": "" }
}
```
- 相对路径以 PR 为基准解析。
- 加载时 MUST 校验：未知 key → WARN；缺必需 key / 枚举值非法 → 错误退出码 2。
- `vcs` 与 `isolation` 合法组合：`git`→`worktree|inplace`；`repo-multigit`→`repo-start|copy|inplace`；`none`→`copy|inplace`。

默认预算（tokens，估算见 SR-LINT-3）：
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
- `context`：项目 constitution（≤ 40 行），MUST 含：文档驱动规则、双轨受众、R-id 格式、事实标注、lint 要求、Build/Test 命令。
- `rules`：按 artifact 给出约束（proposal ≤60 行；clarify 阻塞问题须 RESOLVED；specs 用 R-id + WHEN/THEN；design 为 agent 版详细设计；analysis 以 `GATE: PASS|FAIL` 结尾；tasks 每行一个 packet；packets 自包含、≤2.5k tok、≤5 文件）。
- `operations.apply.guidance` / `operations.archive.guidance`：指向 relay boot/claim/scope/prune 及知识提炼。
- 注意：OpenSpec 的 context/guidance 为提示级、非强制；强制由 relay 检查实现。

### 5.2 自定义 schema `openspec/schemas/relay/schema.yaml`（SR-OS-2）
artifact 顺序与依赖：
```text
proposal → clarify → specs(dir) → design → analysis → tasks → packets(dir)
```
每个 artifact 字段：`id, generates, description, template, instruction, requires`。
**[TO-VERIFY]** `packets/` 目录型产物是否被 OpenSpec 支持。若不支持，降级方案（SR-OS-3）：去掉 `packets` artifact，在 `tasks` 的 instruction 中要求同时创建 `packets/T-xx.md`；relay lint 负责保证一致性。

### 5.3 OpenSpec 负责 / relay 负责（SR-OS-4）
| 能力 | 负责方 |
|---|---|
| 变更创建、artifact 生成、apply、verify、archive（delta 合并进 specs） | OpenSpec |
| 角色化 boot、项目定位、认领/锁、隔离、范围检查、合并、看板、lint、prune、drop、DESIGN 版本、知识推送 | relay |

---

## 6. relay 软件架构

### 6.1 包结构（SR-ARCH-1）
```text
tools/relay/
├── relay.py                 # 仅: sys.path 注入 + relaylib.cli.main()
└── relaylib/
    ├── __init__.py          # __version__
    ├── cli.py               # argparse 子命令分发；统一退出码
    ├── config.py            # 加载/校验 config.json，路径解析
    ├── project.py           # 项目定位（PR/CR）、登记表
    ├── fm.py                # frontmatter 子集解析/写回
    ├── docs.py              # 读取 OpenSpec 产物：changes、tasks、packets、R-id、gate
    ├── state.py             # 任务状态派生（§2.1）
    ├── tokens.py            # token 估算
    ├── lint.py              # 全部 lint 规则
    ├── lock/{base.py, planning_git.py, lockfile.py, git_branch.py}
    ├── vcs/{base.py, git.py, repo_multigit.py, none.py}
    ├── commands/            # 每个子命令一个模块
    │   ├── boot.py claim.py release.py board.py scope.py submit.py block.py
    │   ├── merge.py lint_cmd.py prune.py drop.py bump.py kb.py
    │   └── register.py doctor.py init.py
    └── util.py              # 时间、原子写、子进程封装、输出格式
```

### 6.2 后端接口（SR-ARCH-2）
```python
class LockBackend(Protocol):
    def acquire(self, key: str, claim: dict) -> bool: ...      # 原子；失败返回 False
    def release(self, key: str) -> None: ...
    def get(self, key: str) -> dict | None: ...
    def list(self) -> dict[str, dict]: ...
    def update(self, key: str, **fields) -> None: ...          # 如 blocked 文本

class VcsBackend(Protocol):
    def prepare(self, key: str, packet: Packet) -> Path: ...   # 创建隔离工作目录，返回 workdir
    def changed_files(self, workdir: Path, packet: Packet) -> list[str]: ...  # 相对 CR
    def last_message(self, workdir: Path) -> str | None: ...   # 无 git 时返回 None
    def integrate(self, key: str, workdir: Path, packet: Packet) -> None: ...  # 合并到主线
    def cleanup(self, key: str, workdir: Path) -> None: ...
```

### 6.3 Lock 后端（SR-LOCK）
| backend | acquire 算法 | 原子性来源 |
|---|---|---|
| `planning-git` | `git pull --ff-only` → 写 `claims/<k>.json`（若已存在则失败）→ `git add`+`commit "claim <k>"` → `git push`；push 被拒 → `git reset --hard @{u}` 回滚并返回 False | 远端拒绝非快进 push |
| `lockfile` | `os.open(claims/<k>.json, O_CREAT|O_EXCL|O_WRONLY)` | 文件系统原子创建 |
| `git-branch` | `git -C CR branch task/<change>/<T>`；失败返回 False | git 拒绝重复分支 |
- SR-LOCK-4：claim 超过 `stale_hours` 且工作目录无新提交 → board 标 STALE；仅 `relay release --force` 可回收。
- SR-LOCK-5：`planning-git` 无网络时 MUST 报错并建议 `lock.backend=lockfile`，不得静默降级。

### 6.4 VCS 后端（SR-VCS）
| vcs | prepare | changed_files | integrate |
|---|---|---|---|
| `git` + worktree | `git worktree add -b task/<c>/<T> <worktree_base>/<c>-<T>` | `git -C wd status --porcelain -uall` | `git merge --no-ff task/...` 到当前主分支（在 CR 主工作目录） |
| `git` + inplace | 无；要求工作区干净 | 同上（CR） | 无（已在主线） |
| `repo-multigit` + repo-start | 校验 `projects` 字段；`repo start task-<c>-<T> <projects...>`（在 CR） | 对每个 project：`git -C CR/<proj> status --porcelain -uall`，路径前缀 `<proj>/` | 每个 project 内 `git merge --no-ff`（或保留分支交给 Gerrit，见 SR-VCS-5） |
| `repo-multigit` + copy | `cp -r` 仅 `projects` 列出的子目录到 workdir | 同上（workdir） | 由人工/脚本回拷；relay 打印清单 |
| `none` + copy/inplace | 拷贝或原地；对 `files_allowed` 所在目录及其父目录一层生成 SHA-256 快照 `snapshots/<k>.json` | 重新哈希比对快照：新增/修改/删除 | inplace：无；copy：打印回拷清单 |
- SR-VCS-5：`repo-multigit` 可配置 `integrate: "gerrit"`，此时 merge 只输出 `repo upload` 指令，不本地合并。
- SR-VCS-6：所有 `changed_files` 返回值为相对 CR 的 POSIX 路径。

---

## 7. 命令规范

退出码（SR-CLI-0）：0 成功；1 检查未通过（lint/scope 违规、无可领任务）；2 用法/配置错误；3 环境错误（git/openspec/repo 缺失、网络）。
所有命令支持 `--project <name>`、`--json`（机器可读输出）。

### 7.1 项目定位（SR-PROJ-1，所有命令共用）
顺序：`--project` → 环境变量 `RELAY_PROJECT` → 自 cwd 向上查找 `tools/relay/config.json` → cwd 位于登记表某项目的 CR 内 → 失败：列出登记项目，退出码 2，提示“ask the user”。

### 7.2 `relay register <name> [--planning-root P] [--code-root C]`
写入登记表；P 默认当前 PR。

### 7.3 `relay doctor`
检查并逐项输出 OK/FAIL：python 版本、git、`openspec --version` 与 `openspec_version` 是否一致、`openspec schema which relay`、repo 工具（仅 repo-multigit）、CR 可达、锁后端可用（planning-git：远端可连接）。

### 7.4 `relay init --project <name>`
在 PR 生成 §3.1 骨架（已存在文件不覆盖），写 config.json、AGENTS.md 及三个指向文件、docs 模板、schema 与模板；最后提示执行 `openspec init`。

### 7.5 `relay boot --role <r> [--change c]`（SR-BOOT）
输出 ≤ 25 行纯文本（`--json` 时结构化）：
```text
# SpecRelay BOOT role=<r> tier=<t>
PLANNING_ROOT=... CODE_ROOT=... (vcs=...)
DESIGN v<x> | active changes: a, b
[executor in a task workdir]  TASK=<key> "<title>" status=<s>  WORKDIR=<wd>
[executor elsewhere]          NO TASK BOUND → run `relay claim` (ready: N)
[architect/integrator]        READY n | CLAIMED n | BLOCKED n | SUBMITTED n
BLOCKERS: (仅 architect/integrator 显示)
READ ONLY: <role.read 展开>
RULES: <role.rules>
WHEN DONE: <role.on_done>
```
- executor 的任务绑定判定：cwd 位于某 claim 的 `workdir` 内，或当前分支名匹配 `task/<c>/<T>`（或 repo 分支 `task-<c>-<T>`）。
- SR-BOOT-2：boot 不得输出 packet 正文，只输出路径。

### 7.6 `relay claim [--change c] [--task T]`（SR-CLAIM）
1. 计算 READY 集合（§2.1），按 change 字典序、T 序号排序；指定 `--task` 时只尝试该任务。
2. 依次 `lock.acquire`；成功则 `vcs.prepare`，写 claim 文件的 workdir/branch/snapshot。
3. prepare 失败 MUST `lock.release` 回滚。
4. 输出：同 boot（executor）格式 + `cd <workdir>`。
5. 无可领任务：退出码 1，列出 PENDING 原因（依赖未完成/全部被领/被阻塞）。

### 7.7 `relay release <key> [--force]`
释放锁、`vcs.cleanup`（保留分支除非 `--delete-branch`）；非本人 claim 需 `--force`。

### 7.8 `relay block <key> --note "<question>"`
- git 类：在任务分支提交空提交 `BLOCKED: <question>`（`git commit --allow-empty`）。
- none：写 claim 文件 `blocked` 字段。
- 两种情况都更新 claim 文件 `blocked`。

### 7.9 `relay scope <key>`（SR-SCOPE）
`vcs.changed_files` 与 packet 比对：
- 命中 `files_forbidden` → 违规；
- 不匹配任何 `files_allowed` → 违规；
- 忽略：`claims/**`、`snapshots/**`、`config.scope_ignore`。
违规列表输出，退出码 1。

### 7.10 `relay submit <key>`
运行 packet `verify` 命令（在 workdir，逐条，任一失败即停，退出码 1）→ `relay scope` → git 类：要求最新提交信息以 `<key>:` 开头；标记 claim `submitted_at`。不写 tasks.md。

### 7.11 `relay board`（SR-BOARD）
表格：key、状态（READY/PENDING/CLAIMED/BLOCKED/SUBMITTED/DONE/STALE）、agent、workdir、阻塞问题、依赖。并输出 lint 中的“并行冲突”警告。

### 7.12 `relay merge <key>`（integrator，SR-MERGE）
前置：状态 SUBMITTED；在 PR 主分支、工作区干净。
1. `relay scope`（再次）；2. `vcs.integrate`；3. 勾选 `tasks.md` 对应行并提交 `"merge <key>"`；4. 释放锁并删除 claim 文件、`vcs.cleanup`；5. push（planning-git）。
任一步失败 MUST 停止并输出已完成步骤，不得半途静默。

### 7.13 `relay lint`（SR-LINT）
| ID | 规则 | 级别 |
|---|---|---|
| L1 | 白名单外文档（§3.2） | ERROR |
| L2 | 预算超限 / >85% | ERROR / WARN |
| L3 | tokens 估算：ASCII 字符 /4 + 非 ASCII 字符 ×1 | — |
| L4 | DESIGN.md 缺 `version`/`updated` 或 `## Recent deltas` 条目数 > `recent_deltas` | ERROR |
| L5 | tasks.md 行格式非法 | ERROR |
| L6 | tasks ↔ packets 一一对应 | ERROR |
| L7 | 有 tasks 但 analysis 非 `GATE: PASS` | ERROR |
| L8 | packet 必填 key/章节缺失；`files_allowed` 数量 > `max_files_allowed` | ERROR |
| L9 | `spec_refs` 未在 capability spec 或本 change delta 中定义 | ERROR |
| L10 | `depends_on` 引用不存在或成环 | ERROR |
| L11 | 可同时 READY 的任务 `files_allowed` 有交集（按 glob 展开 CR 实际文件；CR 不可达时做 glob 字符串前缀比较） | ERROR |
| L12 | repo-multigit：`projects` 缺失或 `files_allowed` 不在 `projects` 内 | ERROR |
| L13 | knowledge card 非 `status: VERIFIED` 或无 `source` | ERROR |
| L14 | archive 下有 proposal.md 之外的文件 | WARN |
| L15 | frontmatter 含不支持语法 | ERROR |
| L16 | claim 指向不存在的 change/task | ERROR |
| L17 | spec/design 中反引号路径在 CR 中不存在 | WARN |

### 7.14 `relay prune`
删除 `openspec/changes/archive/*/` 下除 `proposal.md` 外的全部文件与空目录；输出删除数量。

### 7.15 `relay drop <change> --reason "<text>"`
要求该 change 无 CLAIMED 任务（否则需 `--force`，并释放其锁）；删除目录；在 `docs/DECISIONS.md` 的 `## Dropped` 下追加 `- <date> DROPPED <change>: <reason>`。

### 7.16 `relay bump major|minor|patch --note "<text>"`
原址更新 `docs/DESIGN.md` 的 `version`、`updated`；在 `## Recent deltas` 顶部插入 `- v<new> (<date>): <note>`，截断到 `recent_deltas` 条；不产生空行副作用。**[VERIFIED 原型]**

### 7.17 `relay kb push`
`knowledge.push_cmd` 为空：打印手动指引，退出码 0。非空：以 `{inbox}`、`{cards}` 替换后执行（SR-KB-3：此处允许 `shell=True`，命令来自受信配置），透传退出码。

---

## 8. 协议文本

### 8.1 AGENTS.md（项目级，SR-AG-1，≤1500 tok）
MUST 包含以下段落（措辞可调整，语义不可省）：
1. **Boot**：`relay boot --role <architect|executor|reviewer|integrator>`；只读其列出的文件。
2. **Workspace**：PR 与 CR 可能不同；不得假设 cwd 是 CR；packet 路径相对 CR；只在 WORKDIR 工作。
3. **Roles 表**：tier、职责、禁止项。
4. **Document map**：§3.2 白名单与受众。
5. **Flow**：propose → clarify → specs → design → analysis(GATE) → tasks → packets → claim → submit → review → merge → verify → knowledge → archive → prune。
6. **Parallel work**：一 context 一任务；claim 即锁，失败换任务；任务分支上不得改规划文档；BLOCKED 方式；merge 仅 integrator。
7. **Hard rules**：无白名单外文档；原址更新（git 为历史）；错误/放弃设计删除并记一行；事实标注 VERIFIED/INFERRED/TODO-VERIFY；结束会话前 lint 通过。
8. **Executor card**（≤10 行）。

### 8.2 工具指向文件（SR-AG-2）
- `CLAUDE.md`：`@AGENTS.md`
- `GEMINI.md`、`.github/copilot-instructions.md`：一行 “Read and follow AGENTS.md in the repository root first.”

### 8.3 用户级全局指针（SR-AG-3，由 `relay init --global-pointer` 生成到用户目录，需用户确认）
写入 `~/.codex/AGENTS.md` 与 `~/.claude/CLAUDE.md`（追加，不覆盖）：
```text
If the current directory has no AGENTS.md, run `relay boot --role <role>` (add --project <name> if known).
If several projects are listed and none is specified, ask the user. Do not guess.
```
**[TO-VERIFY]** 各工具对用户级文件的加载路径以其当前文档为准。

### 8.4 接力提示词（SR-AG-4）
```text
Read AGENTS.md, run `relay boot --role executor`, follow it.
```
（architect/reviewer/integrator 仅替换角色名；多项目时加 `--project <name>`。）

### 8.5 角色程序（SR-AG-5）
`tools/relay/procedures/{architect,executor,reviewer,integrator,archive,knowledge}.md`，每个 ≤ 60 行，由 role.read 引用；内容沿用原型版本并按本设计更新（claim/submit/merge/BLOCKED 提交）。

---

## 9. 关键流程

### 9.1 新功能（architect + human）
```text
/opsx:propose <change>  (schema relay)
→ proposal.md（人看） → clarify.md（阻塞问题全部 RESOLVED）
→ specs/<cap>/spec.md（delta, R-id, WHEN/THEN） → design.md（agent 详细设计）
→ analysis.md（GATE: PASS） → tasks.md → packets/T-xx.md
→ relay lint（L6–L12 必须通过）→ commit+push 规划仓库
```
Packet 编写准则（SR-PKT）：自包含；Contract 可复制；≤5 文件；验收映射 R-id；verify 确定性；接口先行（共享接口放前置任务，其他任务 depends_on）。

### 9.2 并行执行（executor × N）
```text
ctx#k: "Read AGENTS.md, run relay boot --role executor"
  → NO TASK BOUND → relay claim → cd WORKDIR → relay boot (TASK bound)
  → 读 packet → 实现 → relay submit（verify+scope）→ commit "<key>: title" → 结束 context
  ↳ 歧义：relay block <key> --note "..." → 结束 context
```

### 9.3 审查与合并
```text
reviewer(new ctx): boot --role reviewer → 对照 packet+design 审 diff（默认 FAIL）
   PASS → integrator: relay merge <key>
   FAIL → 在规划仓库修改 packet（补缺口）→ relay release <key> → 任务回到 READY
```

### 9.4 阻塞处理（architect）
`relay board` 查看 BLOCKED → 修改 specs/design/packet（必要时 DESIGN + bump）→ commit → `relay release <key>`（回到 READY）。

### 9.5 完成与归档
```text
全部 DONE → /opsx:verify → 提炼知识（inbox → PALK / cards / SPEC）→ relay kb push
→ /opsx:archive（delta 合并进 openspec/specs）→ relay prune → DESIGN 有变化则 relay bump → lint → commit
```

### 9.6 放弃
`relay drop <change> --reason "..."`；单个设计点错误：在原文件中删除，并在 DECISIONS.md 记一行。

---

## 10. 非功能需求
| ID | 要求 |
|---|---|
| NFR-1 | 无常驻进程；每条命令独立运行，结束即退出 |
| NFR-2 | `boot`、`board`、`lint` 在 100 个 change / 1000 个 packet 规模下 < 2 s（不含网络） |
| NFR-3 | 所有写文件使用“写临时文件 + `os.replace`”原子替换 |
| NFR-4 | 所有外部命令带超时（默认 120 s，verify 命令默认 1800 s，可在 packet 中 `verify_timeout` 覆盖） |
| NFR-5 | 输出默认英文、简洁；`--json` 输出稳定 schema（版本字段 `relay_output: 1`） |
| NFR-6 | 不写入 CR 之外、PR 之外、`~/.relay/` 之外的任何位置（`worktree_base` 除外） |

---

## 11. 测试计划（SR-TEST）

### 11.1 单元测试
fm 解析（三种列表、非法语法报错）；tokens 估算；tasks 解析；R-id 提取；状态派生；bump 截断与无空行；lint 每条规则正反例；依赖成环检测；files_allowed 交集检测。

### 11.2 集成测试（临时目录 + git）
| 场景 | 断言 |
|---|---|
| I-1 单 git + worktree：两个进程并发 claim 同一任务 | 恰有一个成功 |
| I-2 planning-git：两个克隆并发 claim 并 push | 恰有一个成功，失败方本地已回滚 |
| I-3 lockfile：并发创建 | 恰有一个成功 |
| I-4 scope：改动 allowed 外文件 | submit 失败、退出码 1 |
| I-5 BLOCKED 提交 → board 显示问题 → release → READY | 状态正确 |
| I-6 merge：tasks.md 被勾选、锁释放、worktree 删除 | 文件与 git 状态正确 |
| I-7 vcs=none 快照：新增范围外文件 | scope 违规 |
| I-8 repo-multigit（模拟：CR 下多个独立 git 子目录，`repo` 命令用桩脚本替代） | changed_files 带正确前缀 |
| I-9 cwd 不在任何仓库：`--project`、`RELAY_PROJECT`、登记表三种定位 | 均成功；无信息时退出码 2 并列出项目 |
| I-10 drop、prune、archive WARN | 行为正确 |
| I-11 Windows（CI 或手工）：lockfile、路径、boot | 通过 |
| I-12（可选）真实 OpenSpec：`openspec schema which relay`、生成 packets 目录 | 记录结果，决定是否启用 SR-OS-3 降级 |

### 11.3 验收
全部单元/集成测试通过；`relay doctor` 在 Linux 与 Windows 上全部 OK（repo 项在 Windows 显示 N/A）；以一个真实小 change 走完 §9 全流程。

---

## 12. 实现里程碑（给本地 agent 的任务拆分）

| M | 内容 | 依赖 | 产出 / 验收 |
|---|---|---|---|
| M1 | 包骨架、config 加载与校验、fm、tokens、project 定位、register、doctor | — | 单元测试；I-9 |
| M2 | docs 读取（changes/tasks/packets/R-id/gate）、状态派生、lint L1–L10、L13–L17、prune、drop、bump | M1 | 单元测试；I-10 |
| M3 | lock 后端 ×3 | M1 | I-1、I-2、I-3 |
| M4 | vcs 后端：git(worktree/inplace)、none(copy/inplace+快照) | M1 | I-4、I-7 |
| M5 | 命令：boot、claim、release、block、scope、submit、board | M2 M3 M4 | I-5 |
| M6 | merge（integrator）、kb push | M5 | I-6 |
| M7 | vcs 后端 repo-multigit（repo-start/copy、gerrit 模式）、lint L11 L12 | M4 M5 | I-8 |
| M8 | init 模板（AGENTS.md、指向文件、procedures、OpenSpec config/schema/templates）、全局指针 | M2 | 生成结果通过 lint |
| M9 | 真实 OpenSpec 验证与降级开关；Windows 验证；README | M8 | I-11、I-12；§11.3 |

实现约束：每个里程碑独立提交；不得引入第三方依赖；每个公开函数有类型注解；任何与本设计冲突之处，**停止并在 `docs/DECISIONS.md` 记录问题后询问**，不得自行改设计。

---

## 13. 待确认事项（实现前/中由人决定）
| ID | 问题 | 默认 |
|---|---|---|
| Q1 | OpenSpec 锁定版本号 | 实现时最新稳定版 |
| Q2 | OpenSpec 是否支持 `packets/` 目录型产物 | 若否，启用 SR-OS-3 |
| Q3 | PALK 的导入接口（CLI/HTTP）与鉴权 | push_cmd 留空，手动 |
| Q4 | repo-multigit 合并方式：本地 merge 还是 Gerrit `repo upload` | gerrit |
| Q5 | 规划仓库远端位置与权限 | 内部 git 服务器 |
| Q6 | reviewer 是否对每个任务必审 | 接口/并发相关必审，其余按 change 抽审 |

---

## 附录 A：设计来源
| 来源 | 借鉴 |
|---|---|
| OpenSpec | 现状 spec + change delta + archive；config.yaml context/rules/operations；自定义 schema；Stores（规划与代码分离） |
| GitHub Spec Kit | constitution、clarify、analyze/checklist 质量门、converge→reviewer |
| BMAD Method | 文件交接、带上下文的 story → 自包含 packet；构建前对抗性检查 |
| Anthropic long-running harness | 状态外置、一次一个任务、独立 evaluator、默认 FAIL |
| AGENTS.md 标准 | 跨工具统一入口 |
| Spec Kitty / Conductor | git worktree 并行 agent 隔离 |

## 附录 B：与原型的差异
- 原型 `relay-os` 已实测：lint（白名单/预算/R-id/tasks↔packets）、boot、scope、bump、prune、drop。**[VERIFIED]**
- 本设计新增：项目定位与登记表、PR/CR 分离、三种锁后端、三种 VCS 后端、claim/release/block/submit/board/merge、lint L10–L12、L15–L17、doctor、init、全局指针、Windows 支持、包化重构。
- 进度：DONE 仍由 tasks.md 勾选表示，但**只由 integrator 在 merge 时写**；进行中状态由 claim + 分支派生。
