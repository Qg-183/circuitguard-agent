# CircuitGuard 开发日志（CHANGELOG）

> 仓库：https://github.com/Qg-183/circuitguard-agent · `#嘉立创EDA AI生态热身赛`

## v0.2.0（2026-12-28 – 2026-12-29）

- **嘉立创 EDA 原生可链接内嵌插件（`.eext` v2.0.0）与修改前用户确认闭环**：
  - 升级 `extensions/circuitguard-panel.eext` 至 **v2.0.0**：新增顶部「一键体检当前原理图」快捷菜单、支持自定义链接任意本机/局域网后端地址并自动记忆、增强多版本 EDA API 适配容错；
  - 新增 `cg:apply-fixes` 双向桥接与 `eda.sch_PrimitiveComponent.modify` + `eda.sch_Document.save()`，并在 Web 工作台新增 **「🛡️ 修改前逐项用户确认弹窗（#fixConfirmModal）」**——所有修改前均展示待改器件勾选清单，经用户确认后才在嘉立创画布原地改错并自动二次复验；
  - 新增 `POST /api/eda-focus` 与 `POST /api/sync-eda-canvas`，独立小窗口同样支持一键在嘉立创画布放大高亮定位与实时改错；单元测试扩展至 **47 项全绿**。
- **AI 硬件副驾驶多轮对话（`/api/chat`）、一键藏窗截屏看图与立创基础库替料 BOM**：
  - 新增 `POST /api/capture-screen` 自动最小化隐藏 CircuitGuard 小窗口 → 截取底层嘉立创原理图 → 自动弹回并将截图放入提问框（同时支持 `Ctrl+V` 粘贴截图与点击放大预览）；
  - 新增 `ModelAdapter.chat_vision()` 多模态看图识电路能力（自动路由 Qwen-VL / GLM-4V）并在回复中同步输出**结构化立创替料建议卡片 + 故障高亮 SVG 拓扑图**；
  - 新增 `POST /api/chat` 与工作台「AI 硬件副驾驶」Tab，自动注入当前电路器件、电源树与规则结论上下文，支持多模型问答与零依赖离线降级；
  - 新增 `circuitguard/knowledge/lcsc_catalog.py`，为缺陷自动匹配立创商城 SMT 基础库料号（LCSC ID）与直达链接，并在 `findings.csv` 中自动生成《打板前整改替料 BOM》；
- **Web Studio 专属 PCB 电路图片按钮、流式布局与窗口置顶固定**：
  - 生成 16 枚富含 PCB 铜箔 45° 走线、沉金过孔与芯片金手指且内置锐利中文文字的 SVG 电路板图片按钮（`build_button_assets.py`），并显式修复 Windows `.svg` MIME 类型（`image/svg+xml`）；
  - 全面切换为 `auto-fit + minmax + clamp` 全流式自适应重排布局，支持小窗口任意拖拽无横向裁切；
  - 新增 Windows 原生窗口置顶固定（`GET/POST /api/window-pin` + 右上角图钉按钮 📌 + `start_mini_window.bat` 默认自动置顶），操作嘉立创画布时 Agent 窗口不再被遮挡消失；单元测试扩展至 **46 项全绿**。

## v0.1.0（2026-12-27）

- **工程初始化与环境规范**（`fc9e9a2`）：搭建独立 Python Agent 工程骨架、`.gitignore`、`.env.example`、`models.yaml`、`ACCEPTANCE.md` 与 `README.md`。
- **嘉立创 EDA CLI 桥接层**（`372e2ab`）：实现 `lceda-pro` 自动探测、`doctor`/`mode`/`doc api` 校验、安全会话管理及 `extract_schematic.js`、`run_drc.js`、`apply_patch.js` 编辑器模板。
- **电路语义图与确定性规则引擎**（`c7a6ada`）：实现 `DesignGraph`、`PowerTree` 电压域推断、E24/E96 标准值求解、内置器件库与 R01–R14 确定性电气安全规则。
- **多模型适配与 Datasheet 解析**（`2d3c7f2`）：实现 OpenAI 兼容 / Anthropic / Ollama 统一适配、PyMuPDF 手册关键页提取缓存及强制证据校验的 LLM 语义审查。
- **事务化修复器、状态机与 CLI**（`e784e43`）：实现快照备份与自动回滚修复器、状态机调度器与 Typer+Rich 命令行工具。
- **测试用例、Benchmark 与 Web 面板**（`e5cfe8f`）：新增 4 套可运行测试工程、多模型横向评测工具与 FastAPI 本地可视化工作台。
- **立项对齐与多厂商配置**（`fc9edc3`）：同步立项标题与 6 家计划接入大模型厂商配置。
- **原生 `.eprj3`/`.esch2` 解析与 R15–R16 规则**（`34667f2`）：实现 2D 坐标变换 + Union-Find 网表重建，实测官方 7.6MB 四层板 0.3s 提取 294 器件/74 网络；新增 R15/R16、独立 `report.html` 与异常降级测试。
- **`format validate` 门禁修复器与 Web 工作台升级**（`027cfab`）：接入 `lceda-pro format validate --lenient` 校验门禁；Web 面板新增 KPI 卡片、电源树展示、历史 HTML 报告与一键 Benchmark；补齐 PDF 手册解析测试。
- **真机全链路闭环集成测试与 E 盘存储收敛**（`5637dc6`、`3ab68a3`、`32a991b`）：新增硅基流动多模型配置；优先复用已登录桌面会话；全部临时文件与快照锁定在同盘；16/16 单元与真机闭环集成测试全部通过。
- **极致打磨与参赛配套文档**（`897ab0f`）：优化 LLM 语义去重与 Prompt，DeepSeek-V3 / Qwen2.5-72B / GLM-4-32B 实测 100% 检出率、0 误报、100% 修复率；新增 `circuitguard rules` 命令与架构文档、演示脚本、社区试用帖。
- **真实 `.eprj3` 测试工程与真机生成脚本**（`175485a`）：通过已登录的嘉立创 EDA 桌面客户端自动构建真实 `.eprj3` 缺陷测试工程 `cases/eprj3_real_power/cg-real-power.eprj3`（通过 `lceda-pro format validate` 0 错误校验），接入 Web 下拉菜单并新增端到端审查+事务化修复自动化测试。
- **7 用例全覆盖（3 真实 `.eprj3` + 4 JSON）与 R02 自动修复**（`930d696`）：新增 `eprj3_real_led_cap` 与 `eprj3_real_clean` 两套真实 `.eprj3` 工程及 `MP1584EN.pdf` 手册样例；为 R02 增加安全阻值反算自动修复（`eprj3_real_power` 一键修复 `2 → 0`）；Benchmark 自动发现 `.eprj3` 并在隔离副本上评测，DeepSeek-V3 / Qwen2.5-72B / GLM-4-32B 在全部 7 用例上均达到 **100% 检出率（13/13）、0 误报、100% 修复率（13/13）**。
- **全面工程化升级与 CI 门禁**：
  - 实时 `apply_patch.js` 正式支持 `add_component`（拉取立创基础库器件 + 引脚几何定位 + 自动拉线与网络标签 + 双屏障同步）；
  - `eprj3_parser.py` 补齐水平/垂直导线 T 型节点（T-junction）识别；
  - 新增 `custom_rules.yaml` 可配置降额系数与规则开关；
  - Web 工作台新增审查证据展示列与一键导出 CSV 清单（`/api/runs/{id}/findings.csv`）；
  - 新增 GitHub Actions CI（`.github/workflows/ci.yml`）与 CLI/Web/Benchmark/T 型节点单测，单元测试扩展至 **23 项全绿**，整体代码覆盖率提升至 **80%**。
- **DeepSeek 官方直连实测通过**（`524b89a`）：新增 `DeepSeek（官方直连 / deepseek-chat）` 在全部 7 套工程（含 3 套真实 `.eprj3`）的实测记录：**100.0% (13/13) 检出率、0 误报、100.0% (13/13) 修复率、总耗时 34.9s、PASS**。
- **月之暗面 Kimi 官方直连实测通过 & 推理模型温度自适应**（`c466477`）：在 `ModelAdapter` 中新增 `temperature` 配置项与 `only 1 is allowed` 自动容错重试机制；新增 `月之暗面（Kimi 官方直连 / kimi-k2.7-code-highspeed）` 在全部 7 套工程的实测记录：**100.0% (13/13) 检出率、0 误报、100.0% (13/13) 修复率、PASS**。
- **阿里云通义千问官方直连实测通过**（`c5b12eb`）：新增 `阿里云（通义千问官方直连 / qwen-plus）` 在全部 7 套工程的实测记录：**100.0% (13/13) 检出率、0 误报、100.0% (13/13) 修复率、总耗时 17.7s、PASS**。
- **智谱 AI 官方直连实测通过**（`6fe449a`）：新增 `智谱 AI（GLM 官方直连 / glm-4-flash-250414）` 在全部 7 套工程的实测记录：**100.0% (13/13) 检出率、对照误报 1、100.0% (13/13) 修复率、PASS**（累计已完成 4 家独立官方直连厂商 + 硅基流动平台共 7 组模型横向实测）。
- **视觉拓扑渲染、一键启动包与 82% 覆盖率**：
  - 新增纯离线 SVG 电路拓扑与故障定位渲染器（`circuitguard/graph/svg_render.py`），自动嵌入独立 `report.html` 与 Web 工作台，故障器件/网络标红高亮；
  - 新增 Windows 零门槛双击启动脚本 `start_web.bat` 与 GitHub 社区“翻车原理图”投稿模板（`.github/ISSUE_TEMPLATE/submit_schematic.md`）；
  - 新增真实多引脚芯片 `.eprj3` 构建脚本 `scripts/build_real_ic_eprj3_case.py`（打开并登录嘉立创 EDA 后一键生成 TP4056 + Type-C 16P 工程）；
  - 补齐多模型适配器重试/温度自适应与 SVG 渲染单测，单元测试达 **27 项全绿**，整体代码覆盖率提升至 **82%**。
- **性能、体验、功能与技术深度全面跃升**：
  - **性能**：`eprj3_parser.py` T 型节点检测升级为二分查找空间索引 $O(S \log P)$；`bench/runner.py` 支持 `ThreadPoolExecutor` 多模型并发评测（`--workers 3`，提速 3×）；
  - **技术**：规则引擎扩充至 **20 条（新增 R17 UART 交叉检测、R18 稳压器输出储能电容、R19 单引脚命名信号网、R20 0Ω 电源轨短路）**；新增轻量级 stdio MCP Server（`circuitguard mcp`），可被任意外部 AI Agent 作为标准工具调用；
  - **体验**：Web 工作台新增多模型下拉切换（`/api/models` 实时标出已配置厂商）、严重度一键筛选按钮及**修复前 vs 修复后双 SVG 拓扑对比图**；
  - 单元测试扩展至 **31 项全绿**（+ 1 项真机闭环集成测试 = **32 项**），核心模块覆盖率 82%–97%。
- **旗舰版 Web 工作台视觉升级 & `start_web.bat` 修复**：
  - 修复 Windows `cmd.exe` 执行 LF+UTF-8 批处理导致的乱码报错（重写为严格 ASCII + CRLF 的 `start_web.bat`）；
  - 新增 SVG 盾牌图标 `/favicon.ico`（消除 404）与 `/api/rules` 接口；
  - 将前端拆分为独立 `circuitguard/web/static/index.html`，全面升级为**深色毛玻璃 + PCB 网格背景 + 顶部吸顶状态栏 + 4 标签页（原理图审查修复 / 20 条安全规则 / 多模型 Benchmark / 历史运行证据）+ 修复前后左右并排 SVG 拓扑对比**。
- **核心算法壁垒升级（电源树图传播 + R21 热耗散 + What-If 升压冲击推演）**：
  - `power_tree.py` 升级为有向图不动点电压传播引擎：即使网络名不含电压数字（如 `V_BUCK_OUT`、`V_CORE`），也能沿 LDO 输出与 Buck `FB` 分压公式自动向下游传播真实电压；
  - 新增 `R21`（LDO 热耗散 $P_{\text{loss}}=(V_{\text{in}}-V_{\text{out}})I$ 与结温 $T_j$ 过热预警）；
  - 新增 `What-If` 电源冲击推演引擎（CLI `circuitguard whatif`、Web 面板独立标签页 `/api/whatif`、MCP `whatif_analysis` 工具），秒级输出升压冲击新增击穿/过热器件清单；
  - 单元测试扩展至 **33 项全绿**（+ 1 项真机闭环集成测试 = **34 项**）。
- **以真实硬件工程师体验为核心的实用性升级**：
  - 新增**本机嘉立创工程自动扫描**（`/api/discover-local`，下拉框直接列出本机 `.eprj3` 工程）、**原生系统文件选择器**（`/api/pick-file`）与**拖拽 `.esch2`/`.json` 文件即拖即审**（`/api/upload`）；
  - 新增**打板健康评分（0–100 分）与直白打板结论横幅**（高危暂勿打板 / 建议修复后打板 / 满分放心打板）；
  - 新增**「在嘉立创 EDA 中打开」**一键联动按钮（`/api/open-in-eda`）；
  - 单元测试扩展至 **35 项全绿**。
