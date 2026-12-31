# Intraday seasonality — rejected
Local execution using SHA-verified V205 BTC/ETH/SOL 5m candles, 2023-01-01–2026-12-24 KST, 1454 completed days, 47 full months. Reused data, not independent. Fixed two-hour KST slots; entry +5 minutes, exit +115 minutes; prior 90 days only, abs mean > 0.17%, abs t-stat >= 1.96; up to 3 concurrent positions, 20% margin each; 3% intraday stop trigger, next bar exit. No live endpoints.

| Leverage | Base net % | Stress net % | Base maximum +5% days per full month | Base MDD proxy % |
|---|---:|---:|---:|---:|
| 1 | -35.267 | -62.395 | 0 | 35.549 |
| 2 | -62.115 | -86.320 | 0 | 62.446 |
| 5 | -89.080 | -98.297 | 3 | 89.331 |

All 3 paired gates failed; four existing acceptance unit tests passed from repo root; prefix invariance and current-day perturbation checks passed. 1x base gross +4.18 USDT vs fees 39.12 USDT and funding 0.32 USDT; 1864 exits. No liquidation-proxy events, not proof of actual exchange safety. Assumed fee/slippage 0.07%/0.15% per side; archive funding where present, conservative assumed missing settlement charges at 8h intervals. Maintenance margin and simultaneous extrema are proxies. No new observations acquired. Local code and gates committed at a9001bd; remote branch records report only. Original main unchanged. No raw market data, keys or live orders. Exact V200_return_focus and highest-safe original not found locally; not modified or deleted.
References: https://doi.org/10.1016/j.frl.2019.04.023 (no persistent returns), https://link.springer.com/article/10.1007/s11156-024-01304-1 (intraday patterns), https://www.okx.com/en-gb/help/perps-funding-fee-mechanism. Reproduction: python session.py --archive /path/to/V205_OKX_Intraday.zip --out /path/to/results. No candidate admitted.