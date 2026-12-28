# CircuitGuard 技术架构与设计说明

> 面向专家评审与开源贡献者的架构文档 · `#嘉立创EDA AI生态热身赛`

## 1. 设计原则

1. **确定性计算与 LLM 推理严格分工**：耐压降额、电阻功耗、反馈分压反算（E96）、LDO 热耗散与结温（$T_j$）、电源树有向图不动点电压传播、What-If 升压冲击推演等数值全部由 Python 规则引擎（R01–R21）精确求解；LLM 仅负责 Datasheet 语义提取与跨器件逻辑审查，并强制附带证据引用与自动去重，杜绝大模型幻觉。
2. **状态机驱动，非自由循环**：采用 `Connect → Extract → Enrich → Review → ExecuteFix → Verify/Rollback → Report` 确定性状态机，每步输入输出落盘为 JSON（`runs/<run_id>/`），保证可复现、可审计。
3. **双通道接入 + 双屏障同步**：
   - 实时通道：复用已登录的嘉立创 EDA 桌面会话（或无头会话），通过 `lceda-pro invoke --code-file` 调用扩展 API 与 `SCH_Source*` 源数据接口；写入后严格等待 `SCH_SourceDocument.waitForPersistReady`（落盘屏障）与 `SCH_Document.waitForAllDocsConsistent`（画布拓扑重建屏障），禁止固定 `sleep`。
   - 原生离线通道：当客户端未启动或未登录时，自动降级为纯 Python `.eprj3`/`.esch2` 解析器（2D 坐标变换 + Union-Find 并查集重建网表），并通过 `lceda-pro format validate --lenient` 做写回门禁。
4. **事务级安全修复**：任何写操作前自动在同盘创建快照，复验 DRC/规则若引入新违例则自动回滚，绝不破坏用户原工程。

## 2. 模块职责

| 模块 | 路径 | 职责 |
|---|---|---|
| EDA Bridge | `circuitguard/eda/` | 自动探测客户端、`doctor`/`mode`/`doc api`/`format validate`、会话安全生命周期、内联传参 JS 执行 |
| Design Graph | `circuitguard/graph/` | 工程语义图模型、E24/E96 标准值求解、电源树电压域推断、实时提取与原生 `.eprj3`/`.esch2` 解析 |
| Knowledge Layer | `circuitguard/knowledge/` | PyMuPDF Datasheet 关键页抽取 + JSON 缓存 + 内置人工校核器件库 |
| Review Engine & What-If | `circuitguard/review/` | R01–R21 确定性规则引擎（支持 `custom_rules.yaml`）、What-If 升压冲击推演、证据强制且自动去重的 LLM 语义审查 |
| Transactional Fixer | `circuitguard/fix/` | 实时 `SCH_Source*` 写回（含 `add_component` 自动补器件连线）、原生 `.esch2` 门禁写回、离线模拟闭环与快照回滚 |
| Model Adapter & Bench | `circuitguard/llm/`, `circuitguard/bench/` | OpenAI 兼容（含推理模型温度自愈）/ Anthropic / Ollama 统一适配，`ThreadPoolExecutor` 并发多模型基准评测 |
| CLI, MCP & Web UI | `circuitguard/cli.py`, `mcp_server.py`, `web/` | Typer+Rich CLI、stdio MCP Server、旗舰版 5 标签页 Web 工作台（打板健康评分 / 拖拽体检 / 修复前后 SVG 双图对比 / CSV 导出） |
