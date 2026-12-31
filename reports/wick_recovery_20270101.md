# Wick recovery — rejected
Executed locally on 63 previously used perpetual symbols, 2026-12-03 to 2026-12-30 KST, 28 completed days, zero full months. Signal uses completed 5m wick recovery after prior-hour high/low break, range >=2.5x lagged 48-bar median, >=55% wick and close recovery, last-hour quote volume >=200,000 USDT; 3x median volume filter versus no filter. Maximum four concurrent positions, 1.5R target, signal-extreme stop, one-hour exit, 3% daily stop trigger with next-open exit. No live order endpoints.

| Volume filter | Leverage | Base net % | Stress net % | Base gross PnL USDT | Base MDD proxy % | Base daily +5% hits |
|---|---:|---:|---:|---:|---:|---:|
| Yes | 1 | -23.431 | -35.491 | -7.987 | 25.678 | 0 |
| Yes | 2 | -34.470 | -47.315 | -10.781 | 37.093 | 0 |
| Yes | 5 | -43.250 | -51.787 | -11.814 | 46.123 | 0 |
| No | 1 | -25.254 | -38.645 | -9.318 | 26.881 | 0 |
| No | 2 | -36.387 | -48.431 | -11.718 | 38.452 | 0 |
| No | 5 | -45.723 | -57.375 | -14.304 | 47.786 | 0 |

All 12 cases failed the numerical acceptance gate, zero daily hit days, negative gross and net PnL. Six prefix-invariance checks and four existing acceptance unit tests passed. 5x cases each have one simplified liquidation proxy event. 1x filtered base: 626 exits, 4 daily stop proxy breaches. Actual supplied funding at observed timestamps and conservative accrued debit elsewhere (may overcharge observed symbols); 0.07%/0.15% assumed combined fee/slippage per side. OHLC extrema and 1% maintenance margin proxy cannot verify exchange liquidation. Reused universe and data; no independent validation. Local commit 4fb4249 contains executed code and summary. This remote branch contains report only; main trading code unchanged. Do not repeat fixed hypothesis without new evidence. No raw data or secrets uploaded.