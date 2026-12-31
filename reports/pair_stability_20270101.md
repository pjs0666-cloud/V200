# Rolling hedged spread stability — research only
Eight previously used hourly symbols, 670 KST days March 1 2025–December 30 2026, 21 complete months. Estimate rolling 60-day log-level regression on completed daily closes excluding latest observation, select highest absolute residual z >=2, beta 0.25–4, opposite sides weighted 1:beta. Compare unfiltered versus prior-fit half-life <=10 days, daily return correlation >=0.5 and positive split-half beta deviations <=30%. These are heuristic stability filters, not a formal cointegration test. Daily rebalancing, 80% gross margin cap, 1x/2x, 0.07/0.15% per-side estimated fee/slippage, existing observed funding and missing-coverage reserve, 3% adverse intraday stop trigger at next open. Eight runs completed; six forecast prefix checks and four acceptance unit tests passed.

| Stability filter | L | Base net % | Stress net % | Base MDD proxy % | Base max monthly +5% days |
|---|---:|---:|---:|---:|---:|
| No |1|-78.0550|-89.3616|79.5055|3|
| No |2|-92.6445|-98.4960|93.5909|4|
| Yes |1|-59.7554|-74.6410|63.9709|0|
| Yes |2|-85.9060|-94.5140|86.2497|1|

All gross PnL negative, all four pairs rejected. Stability filter reduces exposure and losses but is insufficient to predict spread convergence. Existing hourly simulator uses assumed funding timestamps, approximate maintenance margin, fractional quantities and next-open exit; zero liquidation proxy flags not proof of safety. Stop breaches occurred. No new independent data, no real orders, no credentials uploaded. Local commit e3b5c644af3a493764a4f28c27026b731308b2b0 contains executed source, source hashes and summary. Remote branch contains report only; main unchanged. Reproduce locally: python research/pair_stability/pair_audit.py --root /path/to/hourly_csv --out /path/to/results. Do not rerun fixed thresholds without new evidence. New signed trade flow and actual order book remain the priority.