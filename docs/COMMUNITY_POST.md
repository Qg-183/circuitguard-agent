# 【开源试用】CircuitGuard：我给嘉立创 EDA 写了一个“防打板冒烟”的 AI 审图与自动修复 Agent

> 参赛话题：`#嘉立创EDA AI生态热身赛`
> GitHub 开源仓库：https://github.com/Qg-183/circuitguard-agent

打过板子的朋友肯定踩过这些坑：ERC 全绿，回板一上电却不工作甚至冒烟——查半天发现是 **Buck 反馈电阻算错了、12V 轨用了 6.3V 电容、AMS1117 压差太大过热烫手、I2C 忘加上拉、Type-C CC 脚漏了 5.1k 下拉，或者 5V 传感器直接怼进了 ESP32 的 3.3V IO**。

传统 ERC 只检查连通性，不懂器件电气语义。于是我基于 **嘉立创 EDA 专业版 CLI（`lceda-pro`）与 `.eprj3` 工程**，开发了开源独立 Agent —— **CircuitGuard（芯盾）**。

## 它能做什么？
1. **21 条确定性电气安全规则（R01–R21）+ 电源树图传播 + 多模型 LLM 审查**：耐压、功耗、分压（自动反算 E96）、LDO 热耗散/结温均由 Python 精确计算（杜绝大模型算错），LLM 专注查手册与跨器件逻辑隐患，每条结论附证据。
2. **事务级原地自动修复 + 二次复验**：修改前自动快照，调用 `SCH_Source*` API 原地修正阻容值/耐压或自动补器件连线，等画布重建后重跑 DRC，引入新违例自动回滚。
3. **What-If 升压冲击推演**：输入“把 `5V` 改成 `24V` 会烧哪些器件？”，秒级沿电源树拓扑传播并列出所有击穿/过热器件与升级方案。
4. **零门槛旗舰 Web 工作台 + MCP Server**：Windows 双击 `start_web.bat` 即可体验拖拽 `.esch2` 体检、**0–100 打板健康评分**、**修复前后并排 SVG 拓扑对比图**与一键导出 CSV；还支持 `circuitguard mcp` 作为标准工具接入其他 AI Agent。
5. **多模型实测 100% PASS**：已完成 **DeepSeek、阿里云通义千问、月之暗面 Kimi、智谱 AI** 4 家官方直连 + 硅基流动共 7 组模型在 7 套工程（含 3 套真实 `.eprj3`）上的实测验证。

## 30 秒快速试用
```bash
git clone https://github.com/Qg-183/circuitguard-agent.git
cd circuitguard-agent
# Windows 直接双击 start_web.bat 即可自动安装并打开浏览器工作台！
```

欢迎各位硬件大佬试用！如果你手头有“曾经翻车过的原理图”，欢迎直接用仓库里的 Issue 模板投稿到 `cases/`，一起把规则库越做越强！
