# SpecRelay on OpenSpec

以 **OpenSpec**（https://github.com/Fission-AI/OpenSpec）为底座，用它的**官方扩展点**实现 SpecRelay：
不 fork、不改 OpenSpec 源码，OpenSpec 升级后可直接跟进。

## 分工：OpenSpec 原生 vs 本扩展

| 需求 | OpenSpec 原生承担 | 本扩展补充 |
|---|---|---|
| 文档驱动 / SDD | propose → apply → verify → archive 工作流 | 自定义 schema `relay`：增加 clarify、analysis 质量门（借鉴 Spec Kit） |
| 现状唯一 + 增量 | `openspec/specs/` 现状 + change delta，archive 时合并 | — |
| 宪法 / 约束 | `config.yaml` 的 `context` 注入每个产物 | 写好的 constitution 模板 |
| 人看 / 模型看双轨 | proposal.md（人看） | design.md 改为 agent 版详细设计；新增 `packets/` 低成本模型任务包；`docs/DESIGN.md` 项目级人看文档 + 版本 |
| 进度唯一 | change 的 tasks.md 勾选框 | BLOCKED 约定；boot 汇总 |
| 低成本模型防跑偏 | `operations.apply.guidance` | `relay scope` 文件范围检查；任务包必填字段 lint |
| 规模可控 | — | `relay lint`（白名单 + token 预算 + R-id 引用 + tasks↔packets 一致）、`relay prune`（归档只留 proposal）、`relay drop` |
| 跨 agent / context | 支持 30+ 种工具的 skills | `relay boot --role`：约 15 行的接力摘要 |
| 知识库 / PALK | `operations.archive.guidance` | inbox / cards 约定 |

## 目录

```text
AGENTS.md                         # 统一入口；CLAUDE.md / GEMINI.md / copilot-instructions 只做指向
openspec/
├── config.yaml                   # constitution(context) + 每个产物的 rules + apply/archive guidance
├── schemas/relay/                # 自定义 schema：proposal→clarify→specs→design→analysis→tasks→packets
├── specs/<capability>/spec.md    # 现状（R-id），只经 archive 更新
└── changes/<change>/             # 进行中的变更；archive/ 下只留 proposal.md
docs/DESIGN.md, DECISIONS.md, knowledge/
tools/relay/relay.py, config.json # 扩展 CLI（Python 标准库）
```

## 使用

```bash
npm install -g @fission-ai/openspec@latest
# 把本目录内容拷进你的仓库，然后：
openspec init                       # 选择你用的工具（claude, codex, ...）；保留现有 openspec/config.yaml
openspec schema which relay         # 确认自定义 schema 生效
python tools/relay/relay.py lint
```

新 context / 新 agent 接力：

```text
Read AGENTS.md, then run `python tools/relay/relay.py boot --role executor` and follow it.
```

## 验证状态
- 扩展 CLI 已用模拟的 change 跑通：lint、boot、scope 越界拒绝、BLOCKED 汇总、白名单拦截、bump、prune、drop。
- **尚未用真实的 OpenSpec CLI 验证**：需要确认 `relay` schema 能被识别，以及 `packets/` 这种目录型产物能被生成。
  如果不支持目录型产物，备选方案是把 packets 写进 tasks.md 的分节里（代价是 executor 读取量变大）。
- `operations` 的 guidance 只是建议，不强制执行；硬约束由 analysis 质量门、`relay scope`、`relay lint` 和人工审查兜底。
