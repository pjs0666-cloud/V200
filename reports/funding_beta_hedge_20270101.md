# Funding beta hedge — exploratory rejection
Period: 2026-10-01 to 2026-12-30 KST inclusive (91 days, only two complete months). Reused supplied hourly data, 11 symbols. No independent validation.
Baseline returns reproduced in all six local runs. Entry estimated BTC beta neutralization verified in all six hedge runs, using lagged 72-hour returns. 12 daily ledgers checked for continuity. Four existing acceptance unit tests passed.
| Portfolio | Leverage | Base net % | Stress net % | Base MDD proxy % | Base +5% days |
|---|---:|---:|---:|---:|---:|
| Baseline | 1 | 48.308 | 22.004 | 14.205 | 5 |
| Baseline | 2 | 61.398 | 16.265 | 34.383 | 5 |
| Baseline | 5 | 26.032 | -45.583 | 46.111 | 6 |
| Beta hedge | 1 | 36.321 | 9.909 | 15.329 | 5 |
| Beta hedge | 2 | 40.636 | -5.217 | 35.451 | 5 |
| Beta hedge | 5 | 105.406 | -48.526 | 48.370 | 7 |
5x hedge monthly base returns: October -18.901%, November -26.630%, December 1–30 +245.203%. Removing the best five days gives -35.136%. Intraday stop threshold proxy breached on 86 of 91 days; no liquidation triggered by the simplified proxy, not proof of exchange liquidation safety. Base fees/slippage combined 0.07% per side, stress 0.15% plus adverse funding. No real order execution. All candidates rejected; no change to main.
Local execution: python funding_beta_hedge.py --data /path/to/user/csv --out results
Data are not uploaded. Source data and result archive remain local. Numerical acceptance of 5x pair failed. GitHub copy has not been executed remotely.
