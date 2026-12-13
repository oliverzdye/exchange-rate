# 美元兑人民币汇率趋势预测（USD/CNY & USD/CNH）

面向外贸财务人员的汇率趋势预测与决策参考应用，支持桌面端与移动端（响应式 + 底部导航）。

## 核心功能（V2.0 全量）

| 模块 | 说明 |
|---|---|
| 双市场预测 | 在岸 CNY + 离岸 CNH，1W / 2W / 4W / 8W / 13W / 26W 六个期限 |
| 预测输出 | 方向判断 + 期末点位 + P10–P90 置信带 + 美元走强概率 |
| 模型 | ARIMA（AIC 网格选阶）+ Holt 阻尼指数平滑 双模型融合，分歧加成不确定度 |
| 驱动因素分析 | 规则引擎输出结构化因素卡片（方向/权重/时间窗口/通俗解读/数据来源），覆盖货币政策、宏观经济、贸易与资本流动、市场情绪四类 |
| 多空力量条 | 全部因素按类别权重汇总为利多美元 vs 利多人民币的百分比对比 + 操作倾向建议 |
| 事件日历 | 未来 6 个月关键事件（FOMC、LPR、中美 CPI、NFP、贸易数据、PMI）时间轴 |
| 回测验证 | 月度滚动 walk-forward 回测：方向命中率 / MAE / RMSE / MAPE + 预测 vs 实际明细 |
| 结汇/购汇模拟器 | 输入金额与方向，输出预期收益、最好/最坏情形、优于当前汇率的概率与操作建议 |
| 汇率预警 | 目标汇率触达提醒（页内轮询），支持 `ALERT_WEBHOOK_URL` 推送到企业微信/钉钉/飞书 |
| 月度展望报告 | 结构化模板引擎生成；配置 `OPENAI_API_KEY` 后自动切换 LLM 生成 |
| 中行牌价 | 抓取中国银行美元现汇买入价作为银行结算参考（借鉴开源项目 Daily-USD-CNY-Dashboard） |

## 数据源

- **CNY 在岸**：Frankfurter API（欧央行官方参考价，免费无 Key，历史 2 年）
- **DXY 美元指数**：Yahoo Finance 的 ICE 美元指数日线（`DX-Y.NYB`）
- **CNH 离岸**：新浪财经独立离岸日线（`fx_susdcnh`）。新浪最新报价只用于最新价展示和预警，与历史数据分开。
- **中行现汇买入价**：中国银行官网牌价页
- 在岸可回退演示数据并提示；离岸和美元指数只使用同口径的真实历史缓存，无历史时显示暂不可用。回填会替换同日旧记录。仍在库中的旧推算和混合口径记录会被排除，历史接口、预测及回测分别使用标记为 `sina-daily` 的 CNH 和 `yahoo` 的 DXY 记录。

## 快速启动

```bash
pip install -r requirements.txt
python run.py
# 打开 http://localhost:8000
```

- 桌面端：顶部导航（总览 / 预测详情 / 验证 / 操作中心）
- 移动端：底部 Tab 导航，卡片式布局自动适配

## 目录结构

```
app/
  main.py              # FastAPI 入口 + 静态资源挂载
  config.py            # 期限映射、市场配置、类别权重、LLM/Webhook 配置
  database.py          # SQLite（汇率/预测/预警/报告）
  services.py          # 编排层：缓存、后台调度（每 6 小时自动刷新）
  data/fetcher.py      # 多源行情采集与在岸演示数据兜底
  forecast/engine.py   # ARIMA + Holt 融合预测，P10-P90 置信带
  forecast/backtest.py # 月度滚动回测
  analysis/factors.py  # 驱动因素规则引擎
  analysis/calendar.py # 事件日历
  analysis/simulator.py# 结汇/购汇模拟器
  analysis/alerts.py   # 预警检查 + webhook 推送
  analysis/report.py   # 月度展望报告（模板/LLM）
  api/routes.py        # REST API
  static/              # 响应式前端（ECharts 本地化，无 CDN 依赖）
data/macro.json        # 宏观指标快照（可手工更新，驱动因素分析输入）
reference/             # 借鉴的开源参考项目 Daily-USD-CNY-Dashboard
```

## API 一览

| 接口 | 说明 |
|---|---|
| `GET /api/overview` | 汇率现价 + 价差 + 中行牌价 + 预测卡片 + 多空汇总 |
| `GET /api/history?market=&days=` | 历史序列 |
| `GET /api/forecast?market=&horizon=` | 历史走势 + 预测带完整数据（期限以周为单位：1W/2W/4W/8W/13W/26W） |
| `GET /api/factors` | 驱动因素卡片 + 多空力量汇总 |
| `GET /api/calendar?months=` | 未来关键事件 |
| `GET /api/backtest?market=` | 回测统计与明细 |
| `GET /api/simulate?amount=&market=&action=&horizon=` | 结汇/购汇模拟 |
| `GET/POST/DELETE /api/alerts` | 预警管理；`GET /api/alerts/check` 手动触发检查 |
| `GET /api/report?market=`、`POST /api/report/refresh?market=` | 按市场生成月度展望报告 |
| `POST /api/refresh` | 手动刷新数据并重算预测 |

## 可选环境变量

```bash
OPENAI_API_KEY=sk-xxx        # 启用 LLM 生成月度报告
OPENAI_BASE_URL=...          # 自定义 OpenAI 兼容端点
OPENAI_MODEL=gpt-4o-mini
ALERT_WEBHOOK_URL=https://...# 预警触发时 POST 推送
```

## 维护建议

- 宏观指标请定期更新 `data/macro.json`（CPI、PMI、利率、贸易顺差等），因素分析质量取决于该快照的新鲜度
- 服务启动时后台线程自动抓取数据并计算预测；每 6 小时自动刷新一次
- 免责声明：预测仅供决策参考，不构成投资建议

## 致谢

- [Daily-USD-CNY-Dashboard](https://github.com/sean198604/Daily-USD-CNY-Dashboard)（中行牌价抓取与看板思路）
- [Frankfurter](https://frankfurter.dev/)（汇率数据 API）
- Prophet / Nixtla 的多模型融合与可解释性设计思想
