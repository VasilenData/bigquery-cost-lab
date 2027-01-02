# BigQuery Cost Lab: what a query costs before you run it

[![ci](https://github.com/VasilenData/bigquery-cost-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/VasilenData/bigquery-cost-lab/actions/workflows/ci.yml)

**A tested SQL linter and byte estimator that shows how query choices affect BigQuery scan cost before execution.**

[Full evidence](docs/DETAILS.md)

## Result

- **Public-table dry runs:** `SELECT * ... LIMIT 10` estimates 2.38 TB scanned (about $14.88 at the stated list price); one column estimates 90.73 GB ($0.55), and a one-day timestamp filter estimates 85.5 MB (under $0.01). LIMIT did not reduce the estimated scan in these queries.
- **Sandbox query comparison:** on a January 2020 copy, clustering cut a range query from 220.01 MB processed to 18.96 MB; partitioning plus clustering cut it to 6.67 MB. That is 11.6x and 33x fewer bytes processed. Both optimized runs were billed at 10 MB.
- **Estimator checks:** predicted `hash` bytes (605.02 MiB) matched the console (605.02 MB); `SELECT *` predicted 1347.55 MiB versus 1.32 GB (1347.5 MiB); `SUM(fee)` predicted 220.01 MiB versus 220.01 MB.
- **Partition-pruning check:** equal-sized days would predict 7.10 MiB; the real job processed 7.61 MiB, about 7% more. Daily row counts were not saved, so the tests use synthetic partitions.

## Run it

```bash
pip install -r requirements.txt
python -m pytest -q
python scripts/report.py
PYTHONPATH=src python -m bqcost "SELECT * FROM tx_part_clust LIMIT 10"
PYTHONPATH=src python -m bqcost path/to/query.sql
```

The argument can be inline SQL or the path of a `.sql` file. Findings print ordered by line, then rule. The command exits 1 when there are any findings and 0 when there are none, so it can gate a script or CI step.

## Decisions

1. **Use dry runs for public-table measurements.** They report bytes without executing or billing, but do not measure execution time or compute use. Only the sandbox experiments ran real jobs.
2. **Parse SQL instead of matching text.** A query tree handles `SELECT * EXCEPT(...)`, aliases and `COUNT(*)`, which break string matching. Unsupported query forms are refused rather than guessed.
3. **Refuse rather than guess.** Unknown tables and unmodeled types such as ARRAY, STRUCT and JSON raise errors. Unsupported queries stay unpriced.

## Limits

- Measured in the BigQuery console on 2026-11-08 using public data in a free sandbox. Nothing was charged; public-table results are dry runs, not executed queries or money spent/saved. The sandbox has no billing. Not invoices; prices change. Console GB/TB are binary, priced per TiB. Charges are before free allowances.
- One public table's layout is hidden. Its 0 B `COUNT(*)` estimate is table-specific; the `DATE(block_timestamp)` pruning mechanism is unknown. `COUNT(DISTINCT)` and `APPROX_COUNT_DISTINCT` scan bytes matched here, not execution or compute.
- Real runs: one table, one month and two queries, not a benchmark. Unrelated-column clustering was not tested. Default 60-day expiry removed copied rows; 3650-day expiry kept them. A larger copy once hit the about 10 GB free-storage quota.
- Estimates model column and optional daily partition pruning, not cluster pruning; no partition listing means filtered queries are upper bounds. January daily rows weren't saved, so its real partitions weren't tested. Synthetic tests only; no live `PARTITIONS` query or `INFORMATION_SCHEMA` export. Daily pruning handles top-level AND date comparisons on the partition column or `DATE(column)`; OR, NOT, other functions, TIMESTAMP literals, joins, and hourly, monthly or NULL partitions keep all partitions.
- Average STRING/BYTES lengths and null density are not exact; metadata omits string lengths, which must be supplied. The linter cannot prove pruning. It supports one SELECT scope. CTEs, subqueries, set operations, self-joins, USING/NATURAL joins and star REPLACE/RENAME, plus unknown or ambiguous columns, are refused.

More: [full evidence](docs/DETAILS.md) · [BigQuery pricing](https://cloud.google.com/bigquery/pricing) · [sqlglot parser](https://github.com/tobymao/sqlglot)

**Stack:** Python, sqlglot, matplotlib, pytest, ruff, GitHub Actions, BigQuery console for measurement.
