# CircuitGuard 原理图审查与修复 Agent

[![CircuitGuard CI](https://github.com/Qg-183/circuitguard-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Qg-183/circuitguard-agent/actions/workflows/ci.yml)

> 面向嘉立创 EDA 专业版的**跨芯片手册原理图深度审查与一键闭环修复独立 AI Agent**
>
> 参赛话题：`#嘉立创EDA AI生态热身赛`

## 一、这是什么？能解决什么真实问题？

硬件打板前，传统 ERC 只检查“线有没有连上、有没有短路”，无法发现器件电气语义错误——比如 **12V 轨误用 6.3V 电容、0402 电阻功率烧糊、Buck 反馈分压算错电压、AMS1117 压差过大热关断、I2C 忘加上拉、5V 传感器直连 3.3V 单片机烧口、Type-C 漏接 5.1kΩ 下拉、UART TX-TX 接反、网络标签拼写错误**。

**CircuitGuard（芯盾）** 实质接入嘉立创 EDA 专业版 CLI（`lceda-pro`）与 `.eprj3` 工程，融合**神经符号混合架构（21 条确定性物理安全规则 + 蒙特卡洛良率与物理仿真 + 帕累托立创基础库综合 + 多模态大模型）**，提供 **“审查 → 384% 原生指引定位 → 修改前物理理由审核 → 一键原地修复 → 双屏障复验 / 自动回滚”** 的完整闭环：

```text
连接 EDA CLI (或自动降级原生 .eprj3 解析) → 提取语义图与电源树图传播 → 21 条安全规则 + N=2000 蒙特卡洛/MLCC偏压/I2C上升沿/LDO热扫频仿真 + 多模型语义审查 → 修改前用户审核 → 事务化画布原地修复 → 双屏障同步复验 / 自动回滚 → 输出打板评分、帕累托 3 档立创替料与黑白打印报告
```

### 核心技术创新与壁垒
- **物理仿真与量产良率引擎（超越传统 ERC 与纯大模型）**：毫秒级计算 **MLCC 陶瓷电容直流偏压有效容值坍塌（DC-Bias）**、**N=2000 蒙特卡洛最坏情况良率与 $C_{pk}$**、**I2C 上升沿 $t_r = 0.8473 \cdot R_{pu} \cdot C_{bus}$**、**LDO $25^\circ\text{C} \to 85^\circ\text{C}$ 实时滑块热关断边界**，并自动综合 **3 档帕累托最优立创基础库替料方案**（支持一键采纳直通嘉立创审核修复）。
- **嘉立创全屏协同与极致交互体验**：支持 **`.eext` v2.0 原生可链接插件**与**上层悬浮置顶/一键最小化小窗**、**`zoomToRegion` 384% 舒适视野定位与原生中文操作指引**、**一键藏窗截屏 + 硅基流动多模态流式看图副驾驶**、**修改前逐项物理理由审核弹窗**。

---

## 二、30 秒零基础体验（Windows 推荐，无需敲命令）

1. 确保电脑已安装 **Python 3.11+**（[python.org](https://www.python.org/)，安装时勾选 `Add Python to PATH`）。
2. 下载或克隆本仓库：
   ```bash
   git clone https://github.com/Qg-183/circuitguard-agent.git
   ```
3. 进入文件夹，**直接双击 `start_web.bat`**（首次运行会自动创建 `.venv` 虚拟环境并安装依赖，完成后自动打开浏览器 `http://127.0.0.1:8765`）。
4. **在嘉立创 EDA 专业版内部直接开小窗口使用（推荐，无需单独开浏览器）**：
   - **方式 A · 嘉立创 EDA 专业版可链接内嵌插件（`.eext` v2.0，推荐）**：
     1. 打开嘉立创 EDA 专业版 → 顶部菜单 **「高级」→「扩展管理器」→「导入」**，选择本仓库的 `extensions/circuitguard-panel.eext`；
     2. 双击 `start_web.bat`（或运行 `circuitguard web`）启动本地引擎（插件内支持自定义链接本机或局域网服务地址并自动记忆）；
     3. 在嘉立创 EDA 顶部菜单点击 **「CircuitGuard 芯盾」→「一键体检当前原理图」** 或 **「打开审查与修复小窗口」**，即可边画图边体检、点击缺陷卡片直接高亮定位器件，并在**修改前弹出逐项用户确认清单**，经你勾选确认后直接在嘉立创画布原地修改并自动复验！
   - **方式 B · 一键桌面精简小窗（免安装插件）**：直接双击 **`start_mini_window.bat`**（或运行 `circuitguard app`），即可弹出无地址栏、无标签页的紧凑独立小窗，贴靠在嘉立创 EDA 旁边随开随用。
5. 在打开的 Studio 工作台（或小窗口）里，你可以直接：
   - **选本机工程**：下拉菜单已自动扫描你电脑里的嘉立创 `.eprj3` 工程，也可点 **「浏览本机 .eprj3 文件」** 或**直接把 `.esch2` 文件拖进页面**；
   - **一键体检与修复**：点击 **「仅审查」** 查看 **0–100 打板健康评分** 与红色故障拓扑图；点击 **「审查 + 一键修复并复验」** 查看**修复前 vs 修复后双 SVG 拓扑对比**；
   - **What-If 升压推演**：切到 **「What-If 升压冲击推演」** 标签页，输入如 `5V → 24V`，秒级预测全板哪些器件会击穿或过热。

> **零门槛提示**：**即使没有安装嘉立创 EDA、没有配置大模型 API Key，也可以直接完整体验**（自动启用原生 `.eprj3`/`.esch2` 解析 + 21 条确定性电气安全规则 + What-If 推演 + 自动修复复验）。

---

## 三、命令行安装与完整复现步骤（Windows / macOS / Linux）

### 1. 安装依赖

```bash
git clone https://github.com/Qg-183/circuitguard-agent.git
cd circuitguard-agent

python -m venv .venv
# Windows PowerShell / CMD:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -e ".[dev]"
```

### 2. 配置大模型 API Key（可选，用于开启 LLM 跨器件语义审查与多模型评测）

```bash
# Windows:
copy .env.example .env
# macOS / Linux:
# cp .env.example .env
```

编辑 `.env`，按需填入任意一家或多家厂商密钥（支持 **DeepSeek 官方、阿里云通义千问、月之暗面 Kimi、智谱 AI（0 余额可用免费 `glm-4-flash-250414`）、硅基流动** 及本地 Ollama）。

### 3. 环境自检与查看规则

```bash
# 检查本地嘉立创 EDA 专业版 CLI 连通性与 6 个核心 API
circuitguard doctor

# 查看全部 21 条内置确定性电气安全规则（R01–R21）
circuitguard rules
```

### 4. 运行测试案例与预期结果

仓库 `cases/` 内置 **7 套开箱即用的测试工程**（含 **3 套真实嘉立创 `.eprj3` 工程** + **4 套 JSON 闭环用例** + `MP1584EN.pdf` 手册样例）：

| 测试案例 | 运行命令 | 预期结果 |
|---|---|---|
| **真实 `.eprj3` #1：电源耐压与功耗** | `circuitguard review ./cases/eprj3_real_power/cg-real-power.eprj3 --no-llm` | 检出 **2 项致命**：`R01`（C1 6.3V 接 12V）+ `R02`（R1 100Ω 0402 接 12V 功耗 1.44W），C2 零误报；加 `fix --auto` 修复后剩余 **0 项**且 `format validate` 0 错误 |
| **真实 `.eprj3` #2：LED 与电容降额** | `circuitguard review ./cases/eprj3_real_led_cap/cg-real-led-cap.eprj3 --no-llm` | 检出 **2 项**：`R01`（C1 6.3V 接 5V）+ `R11`（LED1 直连 5V 无限流电阻） |
| **真实 `.eprj3` #3：零缺陷对照** | `circuitguard review ./cases/eprj3_real_clean/cg-real-clean.eprj3 --no-llm` | 检出 **0 项**（健康评分 **100 分**，验证零误报） |
| **What-If 升压冲击推演** | `circuitguard whatif ./cases/eprj3_real_clean/cg-real-clean.eprj3 -o 5V=24` | 基线 **0 项** → 升压至 24V 后精准预警新增 **2 项风险**（`R01` 电容超压 + `R02` 电阻过载） |
| **用例 #4：Buck + 锂电充电板** | `circuitguard fix ./cases/case1_power_buck_charger/schematic.json --auto --no-llm` | 检出 **3 项**（`R01`、`R03` 分压反算 `35k→30.9k`、`R13` 充电电流 `600R→1.2k`），修复后剩余 **0 项** |
| **用例 #5：ESP32 + I2C + 5V 冲突** | `circuitguard review ./cases/case2_mcu_i2c_5v/schematic.json --no-llm` | 检出 **4 类问题**：`R05`（I2C 漏上拉）、`R07`（5V 直连 3.3V IO）、`R08`（EN 悬空）、`R10`（缺去耦） |
| **用例 #6：Type-C + LED** | `circuitguard review ./cases/case3_usbc_led/schematic.json --no-llm` | 检出 **2 类问题**：`R09`（CC1/CC2 漏 5.1k 下拉）、`R11`（LED 无限流电阻） |
| **用例 #7：JSON 零缺陷对照** | `circuitguard review ./cases/case0_clean_control/schematic.json --no-llm` | 检出 **0 项**（验证零误报） |

### 5. 多模型并发横向评测与全量测试

```bash
# 并发复现多模型横向评测（支持 --workers 3 并发提速）
circuitguard bench --cases ./cases --models deepseek-chat,qwen-plus,kimi-moonshot,zhipu-glm --workers 3

# 启动本地 Web 工作台
circuitguard web

# 运行全部 51 项单元测试（无需打开 EDA）
pytest tests/unit/ -v

# 运行含嘉立创 EDA 桌面端真机放器件/改值/DRC 闭环的完整集成测试（需打开并登录嘉立创 EDA 专业版）
pytest tests/ -v
```

### 6. 作为标准 MCP Server 接入其他 AI Agent

支持通过 `circuitguard mcp`（stdio JSON-RPC 2.0）直接接入 Claude Code / Codex / Cursor / Antigravity 等宿主，配置示例：

```json
{
  "mcpServers": {
    "circuitguard": {
      "command": "circuitguard",
      "args": ["mcp"]
    }
  }
}
```
对外提供 4 个标准工具：`review_schematic`、`fix_schematic`、`whatif_analysis`、`list_rules`。

---

## 四、多模型横向实测成绩单

完整评测记录见 [bench/report.md](./bench/report.md)（同一版本 `v0.1.0`、同一组 7 套工程）：

| 厂商 | 模型名称及版本 | 用例数 | 预设缺陷检出率 | 对照工程误报数 | 自动修复成功率 | 验证状态 |
|---|---|---|---|---|---|---|
| Built-in RuleEngine | `R01-R21 v0.1.0` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| DeepSeek（官方直连） | `deepseek-chat` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| 阿里云（通义千问官方直连） | `qwen-plus` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| 月之暗面（Kimi 官方直连） | `kimi-k2.7-code-highspeed` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| 智谱 AI（GLM 官方直连） | `glm-4-flash-250414` | 7 | **100.0% (13/13)** | **1** | **100.0% (13/13)** | **PASS** |
| SiliconFlow / DeepSeek | `deepseek-ai/DeepSeek-V3` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| SiliconFlow / 阿里云 Qwen | `Qwen/Qwen2.5-72B-Instruct` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |
| SiliconFlow / 智谱 GLM | `THUDM/GLM-4-32B-0414` | 7 | **100.0% (13/13)** | **0** | **100.0% (13/13)** | **PASS** |

---

## 五、常见问题（FAQ）

- **Q：电脑没装嘉立创 EDA 专业版，或者软件没登录，能正常使用吗？**
  **A**：完全可以。未检测到登录中的编辑器时，系统会自动降级为内置原生 `.eprj3`/`.esch2` 解析器，依然可以 0.3 秒重建网表并完成全部 21 条规则审查、What-If 推演与事务化修复。
- **Q：如何调整公司/个人专属的电容耐压降额倍数或屏蔽某条规则？**
  **A**：直接修改根目录下的 [custom_rules.yaml](./custom_rules.yaml) 即可（如将车规级陶瓷电容降额改为 `2.0`）。
- **Q：自动修复会不会弄坏我原本的原理图？**
  **A**：不会。每次写回前都会自动创建同盘快照，修改后必须通过 `SCH_Drc` 或 `lceda-pro format validate` 与二次审查门禁，一旦失败或新增违例立即自动回滚。

---

## 六、配套文档与验收表

- **目标验收表**：[ACCEPTANCE.md](./ACCEPTANCE.md)
- **多模型横向评测报告**：[bench/report.md](./bench/report.md)
- **开发日志**：[CHANGELOG.md](./CHANGELOG.md)
- **技术架构说明**：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)

## 开源协议

MIT License
