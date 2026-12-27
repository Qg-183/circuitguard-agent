# CircuitGuard Agent（芯盾）— 目标验收表

> 赛事：嘉立创EDA AI驱动硬件开发工具生态热身赛（AI Agent 赛道）
> 参赛话题：`#嘉立创EDA AI生态热身赛`

| 编号 | 类别 | 目标描述 | 权重 | 验收标准 | 验证命令 / 证据 | 当前状态 |
|---|---|---|---|---|---|---|
| G1 | 核心接入 | 实质接入本地嘉立创EDA专业版 CLI（`lceda-pro`）并实现安全会话管理与双屏障同步 | 15% | `doctor` 连通、`open/invoke/session close` 正常，读拓扑前等待 `waitForAllDocsConsistent()` | `circuitguard doctor`（已实测 v4.1.140 `connected=True`, 6/6 核心 API OK） | ✅ 已验证 |
| G2 | 语义图构建 | 从 `.eprj3` 工程提取器件、引脚、网络与电源树，推断各网络电压域 | 15% | 4 个测试工程器件/网络完整提取，电压域推断准确率 ≥ 95% | `pytest tests/unit/test_rules.py` | ✅ 已验证 |
| G3 | 双核审查引擎 | 实现 ≥ 12 条确定性电气安全规则（R01–R14）+ Datasheet 解析 + LLM 跨器件语义审查 | 25% | 3 个缺陷工程检出率 ≥ 90%，对照工程（Case 0）误报 ≤ 1 条，每条结论附证据 | `circuitguard bench --cases ./cases`（实测 9/9 = 100%，误报 0） | ✅ 已验证 |
| G4 | 事务化修复闭环 | 通过 `SCH_Source*` API 原地执行 Patch 修复，支持快照回滚与二次 ERC+审查复验 | 25% | 可修复问题修复成功率 ≥ 80%，复验 ERC 无新增违例，失败自动回滚 | `circuitguard fix ./cases/case1_power_buck_charger/schematic.json --auto`（实测 10/10 = 100%） | ✅ 已验证 |
| G5 | 多模型兼容性 | 统一多模型适配层，同一版本+同一组用例横向实测 ≥ 3 家模型厂商 | 10% | 输出含模型名称/版本、命令、指标对比的 `bench/report.md` | `circuitguard bench --cases ./cases`（框架已就绪，填入 `.env` 密钥即可一键跑多厂商） | 🟡 待填密钥实测 |
| G6 | 异常降级与易用性 | 编辑器未启动、缺少手册、模型超时、修复引入违例等异常场景优雅降级；提供本地 Web 面板与完整中文文档 | 10% | 所有异常用例不崩溃并输出明确诊断；Web 面板可一键复现 | `circuitguard web` / `pytest`（10/10 通过） | ✅ 已验证 |
