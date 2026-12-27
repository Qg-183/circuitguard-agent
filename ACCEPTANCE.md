# CircuitGuard 原理图审查与修复 Agent — 目标验收表

> 赛事：嘉立创EDA AI驱动硬件开发工具生态热身赛（AI Agent 赛道）
> 参赛话题：`#嘉立创EDA AI生态热身赛`

| 编号 | 类别 | 目标描述 | 权重 | 验收标准 | 验证命令 / 证据 | 当前状态 |
|---|---|---|---|---|---|---|
| G1 | 核心接入 | 实质接入本地嘉立创EDA专业版 CLI（`lceda-pro`）并实现安全会话管理与双屏障同步 | 15% | `doctor` 连通、`create/open/invoke/patch/DRC` 实机通过，读拓扑前等待 `waitForAllDocsConsistent()` | `circuitguard doctor` & `pytest tests/integration/test_live_eda_closed_loop.py`（v4.1.140 真机闭环全绿） | ✅ 已验证 |
| G2 | 语义图构建 | 从 `.eprj3` 工程提取器件、引脚、网络与电源树，推断各网络电压域 | 15% | 4 个测试工程 + 官方 294 器件 4 层板完整提取，电压域推断准确率 ≥ 95% | `pytest tests/unit/test_rules.py` & 原生 `.eprj3` 实测（0.3s 提取 294 器件 / 74 网络） | ✅ 已验证 |
| G3 | 双核审查引擎 | 实现 ≥ 12 条确定性电气安全规则（实做 16 条 R01–R16）+ Datasheet 解析 + 证据强制 LLM 审查 | 25% | 3 个缺陷工程检出率 ≥ 90%，对照工程（Case 0）误报 ≤ 1 条，每条结论附证据 | `circuitguard bench --cases ./cases`（检出率 100.0% 9/9，对照误报 0） | ✅ 已验证 |
| G4 | 事务化修复闭环 | 通过 `SCH_Source*` / `format validate` 门禁原地执行 Patch 修复，支持快照回滚与二次复验 | 25% | 可修复问题修复成功率 ≥ 80%，复验 DRC 无新增违例，失败自动回滚 | `circuitguard fix ./cases/case1_power_buck_charger/schematic.json --auto`（修复成功率 100.0% 10/10） | ✅ 已验证 |
| G5 | 多模型兼容性 | 统一多模型适配层，同一版本+同一组用例横向实测多家模型 | 10% | 输出含模型名称/版本、命令、指标对比的 `bench/report.md` | [bench/report.md](./bench/report.md)（DeepSeek-V3 / Qwen2.5-72B / GLM-4-32B 全部 PASS） | ✅ 已验证 |
| G6 | 异常降级与易用性 | 编辑器未启动、缺少手册、模型超时、修复引入违例等异常场景优雅降级；提供本地 Web 面板与完整中文文档 | 10% | 所有异常用例不崩溃并输出明确诊断；Web 面板可一键复现 | `circuitguard web` / `pytest tests/ -v`（16/16 全部通过） | ✅ 已验证 |
