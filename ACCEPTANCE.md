# CircuitGuard 原理图审查与修复 Agent — 目标验收表

> 赛事：嘉立创EDA AI驱动硬件开发工具生态热身赛（AI Agent 赛道）
> 参赛话题：`#嘉立创EDA AI生态热身赛`

| 编号 | 类别 | 目标描述 | 权重 | 验收标准 | 验证命令 / 证据 | 当前状态 |
|---|---|---|---|---|---|---|
| G1 | 核心接入 | 实质接入本地嘉立创EDA专业版 CLI（`lceda-pro`）并实现安全会话管理与双屏障同步 | 15% | `doctor` 连通、`create/open/invoke/patch/DRC` 实机通过，读拓扑前等待 `waitForAllDocsConsistent()` | `circuitguard doctor` & `pytest tests/integration/test_live_eda_closed_loop.py`（v4.1.140 真机放器件/改值/DRC 闭环全绿） | ✅ 已验证 |
| G2 | 语义图与电源树 | 从 `.eprj3` 工程提取器件、引脚、网络与电源树，支持有向图电压传播与 $O(S \log P)$ T 型节点识别 | 15% | 7 套测试工程（含 3 套真实 `.eprj3`）+ 官方 294 器件 4 层板完整提取，支持未知命名网络电压传播 | `pytest tests/unit/test_power_propagation_thermal_whatif.py` & 原生 `.eprj3` 实测（0.3s 提取 294 器件 / 74 网络） | ✅ 已验证 |
| G3 | 双核审查引擎 | 实现 21 条确定性电气安全规则（R01–R21，含 LDO 热耗散/结温与 What-If 推演）+ PDF 手册解析 + 证据强制 LLM 审查 | 25% | 5 个缺陷工程检出率 ≥ 90%，2 个对照工程误报 ≤ 1 条，每条结论附证据 | `circuitguard bench --cases ./cases`（检出率 **100.0% 13/13**，对照误报 **0**） | ✅ 已验证 |
| G4 | 事务化修复闭环 | 通过 `SCH_Source*` / `format validate` 门禁原地执行 Patch 修复（含实时自动补器件连线），支持快照回滚与二次复验 | 25% | 可修复问题修复成功率 ≥ 80%，复验 DRC / `format validate` 无新增违例，失败自动回滚 | `circuitguard fix ./cases/eprj3_real_power/cg-real-power.eprj3 --auto`（修复成功率 **100.0% 13/13**，剩余问题 `2 → 0`） | ✅ 已验证 |
| G5 | 多模型兼容性 | 统一多模型适配层（含推理模型温度自适应）与并发评测，同一版本+同一组用例横向实测 ≥ 3 家独立厂商 | 10% | 输出含模型名称/版本、复现命令、指标对比的 `bench/report.md` | [bench/report.md](./bench/report.md)（**DeepSeek / 阿里云通义千问 / 月之暗面 Kimi / 智谱 AI** 4 家官方直连 + 硅基流动共 7 组模型全部 **PASS**） | ✅ 已验证 |
| G6 | 异常降级、生态与易用性 | 编辑器未启动、缺少手册、模型超时、修复引入违例等异常场景优雅降级；提供旗舰版 Web 面板（拖拽体检/打板评分/SVG 双图对比/What-If）与 MCP Server | 10% | 所有异常用例不崩溃并输出明确诊断；双击 `start_web.bat` 零门槛体验 | `start_web.bat` / `circuitguard mcp` / `pytest tests/ -v`（**35 项单测 + 1 项真机闭环 = 36 项全部通过**，覆盖率 82%） | ✅ 已验证 |
