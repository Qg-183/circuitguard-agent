# CircuitGuard 演示视频录制脚本（约 3.5–4 分钟）

> 发布简介与话题务必包含：`#嘉立创EDA AI生态热身赛`
> 要求：无需露脸、无需花哨剪辑，清晰录屏 + 真实操作 + 正常与异常场景完整覆盖。

## 0:00 – 0:30 | 痛点与项目定位
- **画面**：打开项目 README / Web 工作台首页 `http://127.0.0.1:8765`。
- **旁白要点**：
  - 硬件打板前，传统 ERC 只查连通性，查不出“电容耐压不够、Buck 分压算错、I2C 漏上拉、5V 接 3.3V 烧口、Type-C 漏 5.1k”这类电气语义错误。
  - 介绍 **CircuitGuard 原理图审查与修复 Agent**：基于嘉立创 EDA 专业版 CLI，实现“读工程 → 读手册 → 16 条确定性规则 + 多模型 LLM 双核审查 → 事务化原地修复 → 二次复验/自动回滚”的独立 Agent。

## 0:30 – 1:10 | 环境自检与真机 CLI 闭环证明
- **画面**：终端运行：
  1. `circuitguard doctor`（展示 `v4.1.140`、`connected: True`、6 个核心 API 全绿）
  2. `pytest tests/integration/test_live_eda_closed_loop.py -v`（展示在已登录的嘉立创 EDA 桌面端真机完成：新建 `.eprj3` → 拉取立创库器件 `C25905` 放置 `R1(35k)` → 实时提取 → `apply_patch.js` 原地改为 `30.9k` → 双屏障同步校验 → 跑 `SCH_Drc.check` → `PASSED`！）

## 1:10 – 2:20 | 核心功能演示（Web 面板 + 真实四层板 + 3 个缺陷工程一键修复）
- **画面**：切换到浏览器 `http://127.0.0.1:8765`：
  1. 选择 `case1_power_buck_charger` → 点 **“仅审查”**：展示 KPI 卡片、电源树电压域（`12V/5V/3V3/GND`）、检出 R01/R03/R13 及精确计算公式。
  2. 点击 **“审查 + 一键修复并复验”**：展示问题数 `3 → 0`（`R1: 35k → 30.9k`、`C1: 6.3V → 25V`、`R3: 600R → 1.2k`），点击打开独立 `report.html`。
  3. 展示 `case0_clean_control`（**零误报**）。
  4. 终端运行 `circuitguard review <官方四层板 prompt-badge-4layer.eprj3>`：0.3 秒解析 294 个器件 / 74 条网络，精准抓出晶振 `Y1` 的负载电容偏差 `R14-001`。

## 2:20 – 3:05 | 异常场景与多模型横向实测（加分项）
- **画面**：
  1. 展示异常场景自动化测试 `pytest tests/unit/test_exceptions.py -v`：EDA 不可用自动降级原生 `.eprj3` 解析、LLM 超时自动降级确定性规则、修复引入违例自动快照回滚。
  2. 打开 [bench/report.md](../bench/report.md)（或 Web 面板点“跑多模型 Benchmark”）：展示同一版本代码在 DeepSeek-V3 / Qwen2.5-72B / GLM-4-32B 等多家模型上的检出率、误报数与修复成功率对比。

## 3:05 – 3:40 | 完成度对照与开源复现
- **画面**：打开 `ACCEPTANCE.md` 和 GitHub 公开仓库页面。
- **旁白要点**：对照立项目标逐项展示达成情况，说明 `pip install -e .` 一键复现方式，欢迎硬件开发者试用并提交“翻车原理图”作为新用例。
