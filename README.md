# CircuitGuard 原理图审查与修复 Agent

[![CircuitGuard CI](https://github.com/Qg-183/circuitguard-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Qg-183/circuitguard-agent/actions/workflows/ci.yml)

> 面向嘉立创 EDA 专业版的**跨芯片手册原理图深度审查与一键闭环修复独立 AI Agent**
>
> 参赛话题：`#嘉立创EDA AI生态热身赛`

## 项目简介

硬件打板前，传统 ERC 仅检查连通性（悬空、短路等），无法发现器件电气语义错误（如电容耐压降额不足、DC-DC 反馈分压阻值算错、I2C 漏上拉电阻、3.3V/5V 跨电压域直连冲突、Type-C CC 引脚漏接 5.1kΩ 下拉、充电芯片 PROG 电流超标、CH340 V3 误接等）。

**CircuitGuard（芯盾）** 通过嘉立创 EDA 专业版内置 CLI（`lceda-pro`）实质接入本地 `.eprj3` 工程，采用 **“确定性计算 + LLM 语义推理”双核架构**，实现端到端工程闭环：

```text
连接 EDA CLI (或自动降级原生 .eprj3 解析) → 提取电路语义图与电源树 → 解析芯片手册 → 16 条规则 + 多模型语义审查 → 事务化原地修复 → 双屏障同步复验 / 自动回滚 → 输出 Markdown & HTML 报告与 JSON 证据
```

## 核心亮点

- **双核审查引擎（杜绝大模型算错与幻觉）**：
  - 内置 **21 条确定性电气安全规则（R01–R21）** + **电源树拓扑图电压传播引擎**（自动沿 LDO 与 Buck FB 分压器向下游未知命名网络传播电压，并核算 LDO 热耗散与结温 $T_j$）+ **What-If 升压冲击推演**（`circuitguard whatif` / Web 面板一键预测升压击穿与过热风险）；
  - LLM 专注跨器件语义逻辑与手册审查，**强制附带证据引用并自动去重**，无证据项自动降级。
- **双通道实质接入 + 事务级安全修复**：
  - 实时通道复用已登录的嘉立创 EDA 桌面会话，调用 `SCH_Source*` 接口原地写回并严格执行 `waitForPersistReady` + `waitForAllDocsConsistent` 双屏障；
  - 离线通道支持原生 `.eprj3`/`.esch2` 解析（实测官方 294 器件四层板仅需 0.3s）与 `lceda-pro format validate` 门禁写回；
  - 所有修改前自动创建同盘快照，复验 DRC/规则若引入新违例自动回滚。
- **独立运行 + MCP 生态复用 + 可视化工作台**：自带 Typer+Rich CLI、**`circuitguard mcp` stdio MCP Server**（供其他 AI Agent 直接调用）、Windows 双击即用 [start_web.bat](./start_web.bat) 与 FastAPI 本地 Web 面板（KPI 卡片、多模型切换下拉框、严重度筛选、电源树电压域、**修复前 vs 修复后纯本地 SVG 拓扑对比图**、一键导出 CSV/HTML、并发多模型 Benchmark），并支持通过 [custom_rules.yaml](./custom_rules.yaml) 自定义降额阈值与规则开关。

## 环境要求

- Python 3.11+
- 嘉立创 EDA 专业版桌面客户端（建议 `4.1.128+`，实测 `4.1.140`）

## 快速开始与复现步骤

```bash
# 1. 克隆仓库并安装
git clone https://github.com/Qg-183/circuitguard-agent.git
cd circuitguard-agent
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

# 2. 配置模型 API Key（复制模板，填入硅基流动或各厂商直连 Key；不配置也可运行确定性规则引擎）
copy .env.example .env

# 3. 检查本地嘉立创 EDA CLI 连通性与核心 API
circuitguard doctor

# 4. 查看内置 16 条电气安全规则
circuitguard rules

# 5. 运行测试案例（含真实 .eprj3 工程与离线闭环样例）
circuitguard review ./cases/eprj3_real_power/cg-real-power.eprj3 --no-llm
circuitguard review ./cases/case1_power_buck_charger/schematic.json --no-llm
circuitguard fix ./cases/case1_power_buck_charger/schematic.json --auto --no-llm

# 6. 运行多模型横向评测（复现 bench/report.md）
circuitguard bench --cases ./cases --models siliconflow-deepseek,siliconflow-qwen,siliconflow-glm

# 7. 启动本地 Web 可视化工作台（http://127.0.0.1:8765）
circuitguard web

# 8. 运行全套单元 + 真机闭环集成测试
pytest tests/ -v
```

## 实测结果（多模型横向 Benchmark）

完整评测记录见 [bench/report.md](./bench/report.md)：

| 厂商 | 模型名称及版本 | 用例数 | 预设缺陷检出率 | 对照工程误报数 | 自动修复成功率 | 验证状态 |
|---|---|---|---|---|---|---|
| Built-in RuleEngine | `R01-R16 v0.1.0` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| DeepSeek（官方直连） | `deepseek-chat` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| 阿里云（通义千问官方直连） | `qwen-plus` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| 月之暗面（Kimi 官方直连） | `kimi-k2.7-code-highspeed` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| 智谱 AI（GLM 官方直连） | `glm-4-flash-250414` | 7 | **100.0% (13/13)** | **1** | **100.0% (13/13)** | **PASS** |
| SiliconFlow / DeepSeek | `deepseek-ai/DeepSeek-V3` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| SiliconFlow / 阿里云 Qwen | `Qwen/Qwen2.5-72B-Instruct` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| SiliconFlow / 智谱 GLM | `THUDM/GLM-4-32B-0414` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |

## 配套文档与验收表

- **目标验收表**：[ACCEPTANCE.md](./ACCEPTANCE.md)
- **多模型横向评测报告**：[bench/report.md](./bench/report.md)
- **技术架构说明**：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- **演示视频录制脚本**：[docs/DEMO_SCRIPT.md](./docs/DEMO_SCRIPT.md)
- **开源社区试用帖**：[docs/COMMUNITY_POST.md](./docs/COMMUNITY_POST.md)

## 开源协议

MIT License
