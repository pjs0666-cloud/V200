# Freqtrade-inspired triple Supertrend — rejected
Source: https://github.com/freqtrade/freqtrade-strategies/blob/main/user_data/strategies/futures/FSupertrendStrategy.py
Independent adaptation, not an exact Freqtrade reproduction. Eight reused 1h datasets, 724 completed KST days (2025-01-06 to 2026-12-30), 22 full months. Source signal parameters, own ATR initialization, portfolio and execution rules. Hourly input has no volume. Four-hour candles are available only after completion. Six prefix-invariance tests passed. Four existing acceptance unit tests passed. Local source and results committed as 682229f; this remote commit is a report only.

| Timeframe | Leverage | Base net % | Stress net % | Maximum +5% days in any full month (base) |
|---|---:|---:|---:|---:|
| 1h | 1 | 66.28 | -26.16 | 2 |
| 1h | 2 | 25.14 | -79.42 | 7 |
| 1h | 5 | -67.64 | -99.56 | 7 |
| 4h | 1 | -5.83 | -46.81 | 3 |
| 4h | 2 | 13.25 | -59.26 | 5 |
| 4h | 5 | -1.73 | -92.11 | 6 |

All six paired numerical gates failed. No full month met the 15-day target. 1h 1x MDD proxy 33.02%, 910 exits including research-end exits, 91 daily stop proxy breaches. Fee/slippage 0.07%/0.15% per side; observed funding where available, conservative assumed missing funding debit 0.03%/0.06% on assumed settlement schedule; adverse observed funding for stress. Liquidation proxy not exchange verification. No independent data. Additional combined timeframe experiment interrupted and excluded. No accepted model; no live orders; main remains unchanged. No raw data or keys uploaded.