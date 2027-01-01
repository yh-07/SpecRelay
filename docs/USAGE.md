# SpecRelay 使用指南

本文是 SpecRelay 的完整用法。设计依据见 `SpecRelay-Detailed-Design.md`，测试证据见 `docs/verification.md`。
标注 **[未验证]** 的内容尚无实测记录。

## 1. 组成

| 组件 | 是什么 | 放在哪 |
|---|---|---|
| SpecRelay 工具仓库（本仓库） | `tools/relay/`：CLI（仅 Python 标准库）、模板、测试 | 共享目录，例如 `agent_workspace/specrelay`；Linux/Windows 共用一份 |
| 规划根（PR） | `AGENTS.md`、`openspec/`、`docs/`、`claims/`、`tools/relay/{config.json,models.yaml,procedures/,install.json}` | **默认就是项目仓库根（PR=CR）**；仅显式要求分离时才是独立仓库，且放**本地磁盘** |
| agent skills | `relay init --tools ...` 安装的 `.claude/skills/relay*`、`.agents/skills/relay*` | 规划根、代码根（或 `--scope user` 时用户目录） |
| 代码仓库 | 被开发的代码；可以是单 git、`repo` 多 git 树或无版本管理 | 每台机器各自 clone / worktree |
| OpenSpec 2.5.0 | 规格/变更/归档 CLI | 每个平台各装一份（版本必须一致） |

工具不需要“安装”：把 `tools/relay` 加入 PATH 即可。项目里的 `tools/relay/relay[.cmd|.ps1]` 是转发脚本，
本地没有 `relay.py` 时转到 `$RELAY_TOOL/relay.py`。

## 2. 部署共享工具（Linux 主机 + Samba 共享给 Windows）

```text
/<path>/agent_workspace/              (Windows: Z:\agent_workspace)
├── specrelay/                        本仓库；只在 Linux 侧 git pull 更新
└── git/<project>.git                 项目仓库的 bare 远端（没有内部 git 服务器时）
```

Linux（`~/.bashrc`）：
```sh
export RELAY_TOOL=/<path>/agent_workspace/specrelay/tools/relay
export PATH="$RELAY_TOOL:$PATH"
```

Windows（PowerShell，用户级环境变量）：
```powershell
[Environment]::SetEnvironmentVariable("RELAY_TOOL", "Z:\agent_workspace\specrelay\tools\relay", "User")
[Environment]::SetEnvironmentVariable("PYTHONDONTWRITEBYTECODE", "1", "User")   # 不往共享目录写 .pyc
# 把 %RELAY_TOOL% 加入用户 PATH 后重开终端；之后 `relay` 即 relay.cmd
```

检查（两侧都做）：
```sh
relay --version
python -m unittest discover -s "$RELAY_TOOL/tests"      # 工具自检，可选
```

规则：
- 共享目录只放**工具**。规划仓库、代码仓库放本地磁盘，不要两侧对同一工作区执行 git。
- `lock.backend=lockfile` 会拒绝网络路径（UNC、映射盘、cifs/nfs 挂载）；跨机器一律用 `planning-git`。
- 推荐 Windows 侧通过 VS Code Remote SSH 在 Linux 上运行 agent；需要 Windows 本机构建/调试时再用 Windows clone。

## 3. 接入、更新与移除（标准方式）

与 OpenSpec / Spec Kit 相同的模式：**全局一份 CLI，项目内由 `relay init` 一次性写入 agent 原生 skills，
`relay update` 刷新，`relay deinit` 移除**。不需要手工编辑项目的 `AGENTS.md`、`CLAUDE.md` 或插件设置。

标准做法是在**项目仓库根**执行（PR=CR，规划文档与代码同一仓库）：

```sh
cd <项目仓库>
relay init --project <name> --code-root . --base-branch <当前分支> --tools claude,codex
openspec init --tools none                   # 首次执行一次；保留 relay 的 config/schema
relay doctor                                 # 0 FAIL 才继续；agent-skills 一项显示安装状态
git add -A && git commit -m "init specrelay"
```

`--planning-root` 默认当前目录，通常省略。只有明确要把规划文档放到独立仓库时才传该参数
（例如多仓库工作区或权限隔离），这时才需要 `--planning-root <规划仓库目录>`。

| 选项 | 含义 |
|---|---|
| `--tools` | `claude`、`codex`、`all`、`none`；省略时按 `.claude/`、`.codex/`、`.agents/` 目录与 PATH 上的 CLI 自动检测 |
| `--base-branch <分支>` | 任务 worktree 从该分支创建、合并回该分支（仅 git） |
| `--worktree-base <目录>` | 任务 worktree 的位置（默认规划仓库旁的 `../wt`） |
| `--scope user` | skills 装到用户目录而不是项目（见下） |
| `--force` | 替换同名项目的登记 / 覆盖被手改过的 skills |

`relay init` 做的事（可重复执行，已存在的不覆盖）：

| 步骤 | 结果 |
|---|---|
| 规划仓库 | 不是 git 仓库时 `git init`（分支 main）；写入骨架、procedures、OpenSpec schema |
| `config.json` | 仅首次生成：代码根是 git → `vcs=git, isolation=worktree`；有 `.repo/` → `repo-multigit`；否则 `none/inplace`；`--base-branch` 写入 `workspace.base_branch` |
| 登记表 | 写 `~/.relay/projects.json`（本机绝对路径）；同名项目已指向别的规划仓库时拒绝，除非 `--force` |
| skills | 规划根与代码根各写一份：Claude Code → `.claude/skills/relay*/SKILL.md`，Codex 等 → `.agents/skills/relay*/SKILL.md` |
| subagents | 选了 claude 时在规划根生成 `.claude/agents/relay-<role>.md`（model 取自 `models.yaml`，为空则跳过） |
| 安装清单 | `tools/relay/install.json`：记录每个文件及其 SHA-256，随规划仓库提交 |
| 代码根 | 不修改任何已跟踪文件；skills 路径写入本 clone 的 `.git/info/exclude`，代码仓库 `git status` 保持干净 |

6 个 skills：`relay`（入口/路由）、`relay-architect`、`relay-executor`、`relay-reviewer`、`relay-integrator`、
`relay-docs`。agent 根据描述自动选用，也可以显式调用（如 Claude Code 中 `/relay-executor`）。

```sh
relay update                     # 升级 SpecRelay 后刷新；被人改过的文件报告 skipped，不覆盖（--force 覆盖）
relay update --tools codex       # 追加一个 agent 的集成
relay deinit                     # 删除未被改动的 skills 和生成的 subagents，清理 .git/info/exclude
relay deinit --force --unregister   # 连同手改过的 skills 与本机登记一起删除
```

自动检测之外需要调整时编辑 `tools/relay/config.json`（入库共享，不能写绝对路径）：

| 情况 | 设置 |
|---|---|
| `repo` 多 git 树（仅 Linux） | `vcs=repo-multigit`, `isolation=repo-start` 或 `copy`，packet 写 `projects` |
| 无版本管理、要并行 | `vcs=none`, `isolation=copy` |
| 多台机器 / Windows+Linux 混用 | `lock.backend=planning-git`，`lock.remote=origin` |

`deinit` **不删除**规划仓库的任何数据（openspec/、docs/、claims/、config.json）。

**用户级安装 `--scope user`**：skills 写到 `~/.claude/skills`、`~/.agents/skills`，清单在 `~/.relay/install.json`。
适用于在任务 worktree 或其它目录里单独启动 agent 的情况（项目级 skills 在代码根下，未跟踪文件不会出现在
新 worktree 中）。卸载：`relay deinit --scope user`。

**[待验证]** skills 目录约定以各 agent 当前版本文档为准：Claude Code 使用 `.claude/skills/`；Codex 使用
`.agents/skills/`。若本机 Codex 版本不识别，`relay doctor` 不会报错，请在 Codex 中确认 skills 列表。

### 与 Superpowers 共存

SpecRelay 不读写 Superpowers 或任何其它插件的配置。是否启用 Superpowers，用各 agent 自己的插件管理
（例如 Claude Code 的 `/plugin`）。共存时的分工写在 SpecRelay skills 里：需求、设计、任务拆分、
claim、状态和合并以 SpecRelay 为准；Superpowers 的 TDD、系统化调试、完成前验证等执行期技能可在
packet 范围内使用；不要另建计划文件或另用 Superpowers 的 worktree/merge 流程。

## 4. 已有项目接入

原则与 OpenSpec 一致：**不为整个系统补 spec，只为下一次要改的部分写**。

1. 在现有代码仓库根执行第 3 节的 `relay init --code-root .`，规划文档直接提交在原项目中（PR=CR）。
   代码仓库不在默认分支（例如在 `adaptive-coach` 上开发）时加 `--base-branch adaptive-coach`。
   只有组织明确要求规划与代码分离时，才新建独立规划仓库并传 `--planning-root`。
2. 旧文档分三类处理（architect 判断，人确认；读代码/文档的工作交给 explorer subagent）：
   - 仍正确的高层设计 → 压缩写入 `docs/DESIGN.md`，`relay bump minor --note "baseline"`。
   - 仍有用的细节资料 → 放到 `docs/ref/` 或 `docs/interfaces/`，在 `config.json` 登记：
     ```json
     "docs": { "registry": [ { "glob": "docs/ref/*", "class": "reference" },
                             { "glob": "docs/interfaces/*", "class": "living" } ] }
     ```
     不要写 `docs/*`：项目登记先于内置规则匹配，会把 `DESIGN.md` 也归为 reference。
   - 过时/错误的设计、旧 agent 笔记（如 HANDOFF.md）→ 不迁入；已在规划仓库里的用 `relay retire <path> --delete --reason "..."`。
   relay 只管理 PR 的 `docs/`、`openspec/` 下的文档；代码目录（如 `app/`、`android/`）里的文件不受检查。
3. 第一个 change 选一个小而真实的改动。被改动的现有行为在 delta 里用 **ADDED** 写“现状 + 新行为”，
   archive 后成为 capability spec；以后再改它才用 MODIFIED/REMOVED。
4. `relay lint` 0 error、`relay scan-docs` 无候选后提交。
5. 不再使用：`relay deinit`（可加 `--unregister`）。若曾使用独立规划仓库，可保留作记录或删除；PR=CR 时没有这一步。

## 5. Windows 与 Linux 同时参与一个项目

```text
             bare 远端 (内部 git 服务器，或 agent_workspace/git/<p>.git 经 SSH)
               ▲ push/pull                     ▲ push/pull
Linux clone ~/work/<p>                 Windows clone D:\work\<p>
Linux worktree (../wt)                 Windows worktree (../wt)
```

- 两侧各自 `git clone` **项目仓库**（PR=CR），各自执行一次 `relay init --project <p> --code-root .`
  （已存在的文件跳过，只登记本机路径、安装本机 skills；`relay register` 仍可单独使用）。
  只有显式分离时才 clone 独立的规划仓库并传 `--planning-root`。
- `planning-git`：claim 先 commit 再 push，远端拒绝非快进保证同一任务只有一方成功；失败方自动回退。
- 平台专属任务在 packet 写 `os: [linux]` 或 `os: [windows]`；`relay claim` 只领本平台可做的任务。
  验证命令分 `verify_linux` / `verify_windows`，`submit` 只跑本平台的。
- Windows 访问 Linux 上的 bare 远端用 `ssh://<host>/<path>/<p>-plan.git`，不要用 Samba 路径当远端。
- **[未验证]** Windows clone 经 SSH 与 Linux clone 同时抢同一任务；先用两个任务的小 change 实测。

## 6. 角色与日常流程

新 context 只需说明角色和任务，例如“作为 executor 完成 add-cache/T-01”，`relay-*` skills 会被自动选用；
也可显式调用 `/relay-executor`。未安装 skills 的 agent 仍可用一句话接力（多项目机器加 `--project <name>`）：
```text
Read AGENTS.md, run `relay boot --role <architect|executor|reviewer|integrator>`, follow it.
```

| 角色 | 默认档位 | 做什么 | 关键命令 |
|---|---|---|---|
| architect + 人 | high | 需求、spec delta、设计、拆任务、选 tier、裁决 BLOCKED、维护文档 | `/opsx:propose`、`relay digest`、`relay lint`、`relay retire`、`relay bump` |
| executor | low | 实现一个 packet | `relay claim` → 实现 → commit → `relay submit` |
| reviewer | high，新 context | 对照 packet + design 审 diff，默认 FAIL | PASS 报告；FAIL：`relay release <key> --fail --note "..."` |
| integrator | low | 合并已通过的任务 | `relay merge <key>`、`relay lint`、push |
| explorer / tester / knowledge | low | 读代码摘要 / 写测试 / 起草知识卡 | 由 architect 委派 |

一个 change 的完整流程：
```text
architect: /opsx:propose <change>      → proposal.md        ──[H1 人批]
           clarify.md（阻塞问题全部 RESOLVED）
           specs/<cap>/spec.md delta   → relay digest --change <c> ──[H2 人批，最重要]
           design.md                                         ──[H3 人审]
           analysis.md: GATE: PASS + HUMAN: H1=APPROVED H2=APPROVED H3=APPROVED by <name> <date>
           tasks.md + packets/T-xx.md → relay lint → commit + push
executor : relay boot --role executor → relay claim → cd <workdir> → 实现
           → git commit -m "<change>/<T-id>: <title>" → relay submit <change>/<T-id>
           歧义：relay block <change>/<T-id> --note "<问题>" 后结束
reviewer : relay boot --role reviewer → 审 → PASS / relay release <key> --fail --note "..."
integrator: relay merge <key>（唯一会勾选 tasks.md 的操作）
收尾      : 提炼知识 → relay kb push → openspec archive <change> → relay prune
           → relay scan-docs → relay bump（DESIGN 有变化时）→ relay lint → commit + push
```

随时查看：`relay board`（全部任务状态、L11 并行冲突、等待人审的 change）。

## 7. 模型分层与委派

`tools/relay/models.yaml` 是唯一来源（预算由公司机制控制，relay 不计 token）。在模板中逐项填写：
- `tiers.high.claude-code` / `tiers.low.claude-code`：Claude Code subagent `model:` 的取值。
- `tiers.high.codex` / `tiers.low.codex`：Codex 的模型名（模板留空，必须填）。
- `roles`：各角色默认档位；`escalation.low_fail_limit`：reviewer FAIL 几次后升为 high。

使用：
```sh
relay sync-agents                 # 生成 .claude/agents/relay-<role>.md（含 model），提交进规划仓库
relay sync-agents --target <CR>   # 在代码目录启动 Claude Code 时，也写一份到代码根
relay dispatch --task <change>/T-01 --agent codex          # 按 packet tier 起一次性进程
relay dispatch --role explorer --agent claude-code --prompt "X 在哪里设置？" --dry-run
```
- packet 默认 `tier: low`；`tier: high` 必须写 `tier_reason`（interface / concurrency / ambiguity /
  review-risk；escalated 由 `release --fail` 自动写），否则 lint L22 报错。
- **[未验证]** 真实 Claude Code / Codex CLI 的参数写法与 Windows `.cmd` 传多行 prompt；先用 `--dry-run` 核对。

## 8. 文档生命周期

不限制文档大小。规则是一个主题只有一份当前文档：
```sh
# 新设计替换旧设计 / bug 证明设计错误 / 废弃 —— 与新文档同一提交完成
relay retire docs/interfaces/old.md --by docs/interfaces/new.md --reason "bug BRK-12" --rewrite-refs
relay retire docs/notes/obsolete.md --reason "feature dropped" --delete
relay retire openspec/changes/archive/2026-03-01-x --delete --reason "design proven wrong"
relay drop <change> --reason "..."        # 整个 change 放弃
```
- 需求不走 retire：新开 change，用 MODIFIED/REMOVED delta。
- `relay lint`（L2）拦截：活跃区里标了 superseded/deprecated 的文档、指向已删除/已归档文档的引用、
  packet 引用被其它 change 删除的需求。
- 定期扫描（Linux cron 示例，每周一 9 点，结果发给 architect）：
  ```cron
  0 9 * * 1 cd /home/<user>/work/<p>-plan && git pull -q && "$RELAY_TOOL/relay" scan-docs > /tmp/<p>-scan.txt || mail -s "<p> scan-docs" <you> < /tmp/<p>-scan.txt
  ```
  `review_days`（默认 90）和 `archive_keep_days`（默认 180）在 `config.json` 的 `docs` 段调整，0 表示关闭。

## 9. 知识库

候选事实写 `docs/knowledge/inbox.md`，验证后写 `docs/knowledge/cards/K-*.md`（`status: VERIFIED` + `source`）。
`config.json` 的 `knowledge.push_cmd` 为空时 `relay kb push` 只打印手工步骤；填入 PALK 的导入命令后自动执行
（可用 `{inbox}`、`{cards}` 占位）。**[未验证]** PALK 的导入接口。

## 10. 命令速查

| 命令 | 用途 |
|---|---|
| `init` / `update` / `deinit` | 接入（骨架、登记、skills）/ 刷新 skills / 移除 agent 集成 |
| `register` / `doctor` | 单独登记本机路径 / 环境检查 |
| `boot --role R` | 角色简报（≤25 行） |
| `claim` / `block` / `scope` / `submit` / `release` | 领任务 / 阻塞 / 范围检查 / 提交 / 释放（`--fail` 记失败） |
| `board` / `merge` | 看板 / 合并并勾选 |
| `lint` / `digest` | 文档检查 / 给人看的 spec 摘要 |
| `prune` / `drop` / `bump` / `retire` / `scan-docs` | 归档精简 / 丢弃 change / DESIGN 版本 / 退役文档 / 定期扫描 |
| `sync-agents` / `dispatch` | 生成 subagent / 按档位起一次性 agent 进程 |
| `kb push` | 推送知识 |

所有命令支持 `--project <name>`，大多数支持 `--json`。退出码：0 成功，1 检查未通过，2 用法/配置错误，3 环境错误。

## 11. 常见问题

| 现象 | 原因 / 处理 |
|---|---|
| `relay: set RELAY_TOOL ...`（退出码 3） | 项目里的转发脚本找不到工具：设置 `RELAY_TOOL` 或把共享 `tools/relay` 加入 PATH |
| `lockfile` 报网络路径 | 规划仓库在共享盘上：移到本地磁盘，或改 `planning-git` |
| `inplace isolation: serial only` | inplace 一次只允许一个进行中的任务：改 `worktree`/`copy` 才能并行 |
| claim 失败 “waiting for human approval” | analysis.md 的 HUMAN 行未全部 APPROVED |
| git 报 dubious ownership | 在共享盘上操作 git 导致；仓库放本地盘，或 `git config --global --add safe.directory <path>` |
| `release` 提示 belongs to … | 不是本人的 claim：reviewer 用 `--fail`（仅 SUBMITTED），其它情况确认后 `--force` |
| `doctor` 报 openspec 版本不一致 | 两侧都要装 `openspec_version` 指定的版本 |
| lint L1 WARN 未登记文档 | 在 `docs.registry` 登记，或 retire |
| `relay init` 报 belongs to project | 该目录的 config.json 属于另一个项目名：换目录或用正确的 `--project` |
| `relay update` 报 skipped | 该 skill 被人改过：保留改动，或 `--force` 覆盖 |
| merge 报 code root must be on its main branch | 代码仓库不在默认分支开发：`config.json` 设 `workspace.base_branch` |

## 12. 验证状态

- 全量测试：Linux 与 Windows 通过（见 `docs/verification.md`）。
- 规模（100 change × 1000 packet，Linux 本地磁盘）：boot 0.4 s、board 0.6 s、lint 1.2 s、digest 0.2 s、
  scan-docs 0.8 s。WSL `/mnt/c`（9p）与 Samba 上会明显更慢，规划仓库应放本地磁盘。
- v1.5 的 init/update/deinit、skills 安装与 `base_branch`：Linux 自动化测试通过；**[未验证]** Windows 实测、
  真实 Claude Code/Codex 是否按预期发现并选用这些 skills。
- **[未验证]**：真实 Claude Code/Codex CLI 调度、Windows 经 SSH 的 planning-git 并发、真实 Samba 挂载下的行为、PALK 导入。
