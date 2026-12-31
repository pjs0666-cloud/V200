# BTC shock lead-lag — rejected
Local executed experiment: 2025-01-06 through 2026-12-30 KST, 724 days, 22 complete months, 8 symbols. Previously used data; not independent. 2.5-sigma BTC shock, lagged 168h beta, 0.3% altcoin underreaction threshold, up to three positions, four-hour holding period, 3% daily stop trigger with next-open exit. Single basket only. No order endpoints.

| Mode | Leverage | Base net % | Stress net % | Base max monthly +5% days |
|---|---:|---:|---:|---:|
| Follow | 1 | -44.999 | -65.949 | 1 |
| Follow | 2 | -73.523 | -88.854 | 3 |
| Follow | 5 | -90.222 | -98.734 | 5 |
| Fade | 1 | -42.813 | -63.878 | 1 |
| Fade | 2 | -67.329 | -85.538 | 2 |
| Fade | 5 | -94.992 | -99.196 | 6 |

All 12 runs negative even before fees and funding; all 6 paired numerical gates failed. Four existing acceptance tests passed. Fees/slippage assumed 0.07%/0.15% per side. Actual provided funding records begin September 2026; earlier expected settlements assumed conservative debits 0.03%/0.06%, and adverse observed funding in stress. Hourly extrema and isolated maintenance margin assumptions are not real exchange liquidation tests. Local commit dbcdc39 contains code and summary; remote branch contains this report only. No candidate admitted; main unchanged; no raw data or secrets uploaded. Do not repeat this fixed hypothesis without new evidence.