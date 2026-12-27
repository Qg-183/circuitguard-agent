# CircuitGuard Agent 多模型横向评测报告

- **测试集目录**: `cases`（共 4 个用例）
- **运行命令**: `circuitguard bench --cases ./cases`

| 模型 / 基线 | 用例数 | 预设缺陷检出率 | 对照工程误报数 | 自动修复成功率 | 总耗时 (ms) |
|---|---|---|---|---|---|
| `deterministic-baseline` | 4 | 100.0% (9/9) | 0 | 100.0% (10/10) | 11 |
