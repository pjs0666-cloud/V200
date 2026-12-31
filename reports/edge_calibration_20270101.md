# Empirical expected-return gate — research only
Executed 12 final runs on eight previously used hourly crypto series, 548 KST days July 1 2025 through December 30 2026, 17 complete months, independent=false. Same daily EWMAC and volatility scaling, 25% turnover buffer, 1x/2x, 0.07%/0.15% per-side cost and prior simulator funding assumptions. Compare ungated baseline with asset/direction-specific rolling 90-day mean signed daily return gate (minimum 30 matching observations, mean >0.30%) and mean minus one standard error gate. Extra one-day lag avoids using current execution open to fit gate. The standard-error heuristic is not a calibrated confidence interval. Three prefix cutoffs for all forecasts and volatility passed. Initial same-open diagnostic corrected and rerun; final results below.

| Mode | L | Base net % | Stress net % | Base MDD proxy % | Base max monthly +5% days |
|---|---:|---:|---:|---:|---:|
| Baseline |1|8.3226|-0.3760|12.0903|0|
| Baseline |2|8.5198|-8.8131|24.8624|1|
| Mean gate |1|3.1180|-2.0269|8.3814|0|
| Mean gate |2|-3.8467|-15.4654|19.2581|0|
| Mean-minus-SE gate |1|-0.0242|-1.9460|3.1436|0|
| Mean-minus-SE gate |2|-0.3963|-3.5975|6.2076|0|

All six pairs fail target. Reduced exposure and drawdown did not create a durable net edge. 4384 eligible asset-days ungated, 1532 mean gate, 318 mean-minus-SE. Stress losses across all cases; no independent data or real execution validation. Hourly OHLC proxy, next-open stops and estimated funding coverage/maintenance margins remain limitations. No new trade/order book/OI data. Do not repeat fixed thresholds without new evidence. Local commit 8f456c38eee290a19128216cf5d4f1aa3e9f6409 contains code, source hashes and summary; remote report only. Main unchanged, no live orders, credentials or raw data uploaded. Next prioritize independently sourced signed trade flow and causal order book features.