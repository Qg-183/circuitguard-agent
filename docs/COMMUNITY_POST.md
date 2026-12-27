# 【开源试用】CircuitGuard：我给嘉立创 EDA 写了一个“防打板冒烟”的 AI 审图与自动修复 Agent

> 参赛话题：`#嘉立创EDA AI生态热身赛`
> GitHub 开源仓库：https://github.com/Qg-183/circuitguard-agent

打过板子的朋友肯定踩过这些坑：ERC 全绿，回板一上电却不工作甚至冒烟——查半天发现是 **Buck 反馈电阻算错了、12V 轨用了 6.3V 电容、I2C 忘加上拉、Type-C CC 脚漏了 5.1k 下拉，或者 5V 传感器直接怼进了 ESP32 的 3.3V IO**。

传统 ERC 只检查连通性，不懂器件电气语义。于是我基于 **嘉立创 EDA 专业版 CLI（`lceda-pro`）与 `.eprj3` 工程**，开发了开源独立 Agent —— **CircuitGuard（芯盾）**。

## 它能做什么？
1. **16 条确定性电气规则（R01–R16）+ 大模型跨器件语义审查**：数值全部用 Python 精确计算（杜绝大模型算错），LLM 专注查手册约束与逻辑隐患，每条结论附证据。
2. **事务级原地自动修复 + 二次复验**：修改前自动快照，调用 `SCH_Source*` API 原地修正阻容值/耐压/补齐器件，等画布重建后重跑 DRC，引入新违例自动回滚。
3. **支持实时 CLI + 原生 `.eprj3` 离线解析**：实测官方 294 器件 4 层板仅需 0.3 秒，还直接抓出了晶振负载电容不匹配的隐藏问题！
4. **自带本地 Web 面板与多模型 Benchmark**：支持硅基流动、DeepSeek、通义千问、智谱 GLM、Kimi、豆包、MiniMax 及本地 Ollama。

## 3 分钟快速试用
```bash
git clone https://github.com/Qg-183/circuitguard-agent.git
cd circuitguard-agent
python -m venv .venv && .venv\Scripts\activate
pip install -e ".[dev]"
circuitguard doctor
circuitguard web
```

欢迎各位硬件大佬试用！如果你手头有“曾经翻车过的原理图”，欢迎提 Issue 或 PR 投稿到 `cases/`，一起把规则库越做越强！
