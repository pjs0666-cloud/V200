# Regime routing and adaptive selection — audit only
Direct hypothesis: strategy switching must improve the after-cost edge rather than just change market exposure. Compare five rules on the identical hourly execution proxy, turnover buffer .25, 1x/2x and base/stress. Prior completed BTC 14-day efficiency >=.30 routes EWMAC trend, otherwise 7-day deviation reversal; relative BTC volatility >1.5 routes cash. Compare trend-only gate and trailing 60-day positive shadow-net-return / volatility selector with cash if neither eligible. Selection uses only earlier completed base shadow daily returns; base/stress use the same decisions. Fixed thresholds, not optimized.
Eight previously used symbols; 670 completed KST days 2025-03-01–2026-12-30; 21 complete months; no independent data. 20 executed runs, 10 paired acceptance gates false, 4 acceptance tests passed. Prefix invariance at three cutoffs for forecasts/regimes and at three cutoffs per leverage for selector passed. State days: range 380, trend 251, shock 39. All stress returns negative. No accepted candidate.

| Mode | L | Base net % | Stress net % | Base MDD proxy % | Base max monthly +5% days |
|---|---:|---:|---:|---:|---:|
|Trend|1|1.817|-7.529|12.806|0|
|Trend|2|-6.799|-23.314|28.278|1|
|Reversal|1|-37.404|-50.476|48.068|0|
|Reversal|2|-59.017|-75.712|69.739|1|
|Regime routing|1|-35.314|-46.600|38.674|0|
|Regime routing|2|-62.270|-75.155|66.637|1|
|Trend/cash|1|-11.448|-17.800|18.812|0|
|Trend/cash|2|-21.062|-30.561|33.321|1|
|Adaptive|1|-23.206|-30.703|27.808|0|
|Adaptive|2|-19.619|-32.904|32.700|1|

Reversal and routed cases have negative gross PnL; switching cannot repair absent signal edge and adds turnover. Do not repeat these fixed combinations without new evidence. Next prioritize pre-cost signal quality and verified point-in-time funding/mark/quote/liquidity coverage before adding allocation complexity. Existing funding estimates, hourly OHLC, 1% maintenance-margin proxy and next-open stops are limitations; some liquidation proxy events and stop breaches occurred. No live orders or credentials. Local commit 8feac2fdbdbc8c5a1a7827fcfb01da8abd925d03 includes executed source and source hashes; aggregate CSVs remain local (ignored by Git). Remote branch is report only; main unchanged. No raw data uploaded.