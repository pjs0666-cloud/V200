# Multi-scale buffered EWMAC — audit only, rejected
Sources: https://www.systematicmoney.org/systematic-trading-resources ; https://qoppac.blogspot.com/2016/01/pysystemtrader-estimated-forecast.html ; https://qoppac.blogspot.com/2016/01/correlations-weights-multipliers.html?m=1 ; https://safaia.net/pst-group/pysystemtrade/blob/develop/docs/backtesting.md . Original adaptation, not reproduction of source performance.
Fixed 2/8, 4/16, 8/32 day EMA pairs on lagged hourly log closes; equal-weight volatility-scaled forecast averaging, 30-day volatility, daily rebalancing and no-trade buffer of 25% of equal-slot capital vs no buffer. 8 reused symbols, 670 completed KST days 2025-03-01 through 2026-12-30, 21 full months; 3% proxy stop, next-open exit. Base/stress 0.07%/0.15% per side, observed funding and conservative missing-coverage debits. 1% assumed maintenance margin and OHLC extrema are not verified exchange execution.

| L | Buffer | Base net % | Stress net % | Base orders | Base MDD proxy % | Base daily 5% hits |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 0 | 0.089 | -12.001 | 5392 | 15.287 | 0 |
| 1 | .25 | 1.817 | -7.529 | 586 | 12.806 | 0 |
| 2 | 0 | -8.027 | -30.321 | 5624 | 30.737 | 2 |
| 2 | .25 | -6.799 | -23.314 | 918 | 28.278 | 1 |

Eight runs completed, 3 prefix-invariance and 4 acceptance unit tests passed; all four paired numerical gates failed. Buffer substantially reduced order turnover, but no stress case profitable, no full month passed. 2x cases had simplified liquidation proxy events; all rejected. Local git commit 5993eb8 includes executed source, aggregate results, hashes and gate decisions; this remote branch contains report only. No independent data, live orders, credentials or private raw data uploaded. Main preserved. No source original deleted. Reproduce locally with `python ensemble.py --root /path/to/eight/hourly_csvs --out /path/to/results`. Do not repeat fixed hypothesis without new evidence.