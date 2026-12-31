# Candidate decisions — 2027-01-01

Status: no accepted trading model. Live deployment blocked. Initial balance 100 USDT. Target: >=5% net daily account return on >=15 completed KST days in each complete month; at least three consecutive independent months and cost stress required. All completed months in the evaluation window must satisfy the gate. 24-hour development budget is not a substitute for elapsed independent observations.

| Research branch | Decision | Reason |
|---|---|---|
| research/funding-spread-20270101 | REJECTED / audit only | Reused data, incomplete independent months, insufficient hit days and cost/risk sensitivity |
| research/funding-beta-hedge-20270101 | REJECTED / audit only | Best reported base return +105.406%, stress -48.526%, seven hit days in 91 days; 86 intraday stop proxy breaches; only two complete months |

Evidence: [hedge report](https://github.com/pjs0666-cloud/V200/blob/research/funding-beta-hedge-20270101/reports/funding_beta_hedge_20270101.md). Values are prior local research reports, not new executions. Preserve rejected branches and original files for reproducibility; do not merge their trading engines into main. New hypotheses require separate research branches, frozen rules, realistic costs, timestamp/data provenance, and reproducible ledgers. Never upload secrets or raw private account data. No real orders.
