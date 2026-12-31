# Low-volatility factor — rejected, audit only
Public research: https://doi.org/10.1016/j.frl.2026.109851 and contrasting https://doi.org/10.1016/j.frl.2020.101683. Spot findings do not establish perpetual futures profitability. Adaptation: long two least volatile, short two most volatile among eight reused symbols, lagged 60-day hourly realized volatility, weekly/monthly rebalance, 0.8x leverage budget multiplier, 3% daily stop trigger with next-hour exit. 670 completed KST days 2025-03-01–2026-12-30, 21 full months, no independent validation. Base/stress fee-slippage 0.07%/0.15% per side; observed funding plus conservative assumed missing-coverage charges. OHLC extrema and 1% maintenance margin proxy, not exchange liquidation verification.

| Leverage | Rebalance | Base net % | Stress net % | Base MDD proxy % | Base full-month maximum hit days |
|---|---|---:|---:|---:|---:|
|1|weekly|-47.472|-67.044|49.514|0|
|1|monthly|-20.607|-35.183|32.197|0|
|2|weekly|-61.174|-77.131|65.958|0|
|2|monthly|-12.354|-30.017|26.612|0|

Eight executed runs; three prefix-invariance checks, four acceptance unit tests passed. All four paired numerical gates false, no accepted model. Local source/manifest commit 93d6f1f. Remote branch contains this report only. Main preserved; no keys or raw data uploaded, no live orders. No fresh data acquired. Do not repeat fixed hypothesis without new evidence.