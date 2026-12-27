# CircuitGuard 原理图审查与修复 Agent — 多模型横向评测报告

- **作品版本**: `v0.1.0`
- **测试集目录**: `cases`（共 4 个用例：3 个缺陷注入工程 + 1 个零缺陷对照工程）
- **复现命令**: `circuitguard bench --cases ./cases --models siliconflow-deepseek,siliconflow-qwen,siliconflow-glm`

| 厂商 | 模型名称及版本 | 用例数 | 预设缺陷检出率 | 对照工程误报数 | 自动修复成功率 | 总耗时 (ms) | 验证状态 |
|---|---|---|---|---|---|---|---|
| Built-in RuleEngine | `R01-R16 v0.1.0` | 4 | 100.0% (9/9) | 0 | 100.0% (10/10) | 35 | **PASS** |
| SiliconFlow / DeepSeek | `deepseek-ai/DeepSeek-V3` | 4 | 100.0% (9/9) | 0 | 100.0% (10/10) | 55486 | **PASS** |
| SiliconFlow / 阿里云 Qwen | `Qwen/Qwen2.5-72B-Instruct` | 4 | 100.0% (9/9) | 0 | 100.0% (10/10) | 15454 | **PASS** |
| SiliconFlow / 智谱 GLM | `THUDM/GLM-4-32B-0414` | 4 | 100.0% (9/9) | 0 | 100.0% (10/10) | 20249 | **PASS** |

## 测试样例与预期结果说明

- **`case0_clean_control`**: 正确对照工程（Type-C 5.1k 下拉完备、电容耐压充足），期望零误报 — 预期检出: `无（零误报对照）`
- **`case1_power_buck_charger`**: 电源与充电板：注入电容耐压不足(R01)、MP1584EN 反馈分压错误(R03)、TP4056 编程电阻过流(R13) — 预期检出: `R01, R03, R13`
- **`case2_mcu_i2c_5v`**: MCU与传感器板：注入I2C漏上拉(R05)、3.3V/5V电平域冲突(R07)、EN悬空(R08)、缺去耦电容(R10) — 预期检出: `R05, R07, R08, R10`
- **`case3_usbc_led`**: Type-C供电板：注入CC1/CC2漏接5.1k下拉(R09)、LED直连5V无限流电阻(R11) — 预期检出: `R09, R11`
