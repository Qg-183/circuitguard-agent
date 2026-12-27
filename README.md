# CircuitGuard 原理图审查与修复 Agent

> 面向嘉立创 EDA 专业版的**跨芯片手册原理图深度审查与一键闭环修复独立 AI Agent**
>
> 参赛话题：`#嘉立创EDA AI生态热身赛`

## 项目简介

硬件打板前，原理图中的低级电气错误（如电容耐压降额不足、DC-DC 反馈分压算错、I2C 漏上拉电阻、3.3V/5V 电平域冲突、Type-C CC 电阻漏接、使能/复位引脚悬空）往往无法被传统连通性 ERC 发现，直接导致回板无法工作甚至冒烟返工。

**CircuitGuard Agent** 通过嘉立创 EDA 专业版内置 CLI（`lceda-pro`）实质接入本地 `.eprj3` 工程，结合 **确定性电气规则引擎 + 芯片手册（Datasheet）结构化解析 + 多模型 LLM 跨器件语义审查 + 事务级原地修复与二次复验**，形成完整工程闭环：

```text
连接 EDA CLI → 提取电路语义图 → 解析芯片手册 → 双核审查定位 → 事务化原地修复 → 复验 ERC / 自动回滚 → 输出证据报告
```

## 核心特性

- **双核审查引擎**：耐压降额、电阻功耗、分压公式、上拉阻值、充电电流等数值由 Python 确定性规则精确计算（R01–R14）；跨器件拓扑与手册约束由 LLM 深度语义审查，每条结论强制附带证据。
- **事务级原地闭环修复**：通过 `SCH_Source*` API 在原工程上修改参数、补齐器件/网络标签或 NC 标记，修改前自动快照、修完等待 `waitForAllDocsConsistent()` 后重跑 ERC + 二次审查，引入新问题自动回滚。
- **多模型横向基准评测**：统一适配 DeepSeek、通义千问、OpenAI、Gemini、Claude、Ollama 本地模型，支持 `circuitguard bench` 一键用同一版本与同一组用例横向验证多家厂商模型。
- **独立运行**：提供命令行（CLI）与本地 Web 面板，无需依赖第三方付费 Agent 宿主。

## 环境要求

- Python 3.11+
- 嘉立创 EDA 专业版桌面客户端（建议 `4.1.128+`，半离线模式）

## 快速开始

```bash
# 1. 创建虚拟环境并安装
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

# 2. 配置模型 API Key（可选，不配置也可运行确定性规则引擎）
copy .env.example .env

# 3. 检查本地嘉立创 EDA CLI 连通性
circuitguard doctor

# 4. 审查工程（只读预览）
circuitguard review ./cases/case1_power_buck

# 5. 执行事务化原地修复与二次复验（默认预览确认，--auto 自动执行）
circuitguard fix ./cases/case1_power_buck

# 6. 多模型横向实测
circuitguard bench --cases ./cases

# 7. 启动本地 Web 可视化面板
circuitguard web
```

## 目标验收表

详见 [ACCEPTANCE.md](./ACCEPTANCE.md)。

## 开源协议

MIT License
