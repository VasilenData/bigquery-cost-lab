# Full evidence

The README is the short version. This page keeps the previous README in full, with links adjusted for this folder.

# BigQuery Cost Lab: what a query costs before you run it

[![ci](https://github.com/VasilenData/bigquery-cost-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/VasilenData/bigquery-cost-lab/actions/workflows/ci.yml)

Measurements of how common SQL habits change BigQuery on-demand cost, plus a small tested tool (`bqcost`) that lints a query and predicts the bytes it will scan. Everything below was measured in the BigQuery console on 2026-11-08, on public data and in a free sandbox project. No money was spent.

**Headline, from dry-run estimates:** `SELECT * ... LIMIT 10` on the public Bitcoin transactions table would scan **2.38 TB (about $14.88 at the stated list price)**. Selecting one column estimates 90.73 GB ($0.55). Adding a one-day filter on the table's timestamp estimates 85.5 MB (under a cent). These are calculated charges before free allowances, not money spent or saved. LIMIT did not reduce the estimated scan in these queries.

![Bytes scanned by query pattern](../reports/public_dryruns.png)

## 1. Public table, dry-run estimates
Table: `bigquery-public-data.crypto_bitcoin.transactions`. Method: the console's "This query will process X when run" text for each query. These are dry runs; nothing was executed. Cost uses the on-demand list price of $6.25 per TiB (first 1 TiB per month free) from [Google's pricing page](https://cloud.google.com/bigquery/pricing).

| Query | Console estimate | Calculated charge before free allowances |
|---|---|---|
| SELECT * ... LIMIT 10 | 2.38 TB | $14.88 |
| SELECT * EXCEPT(inputs, outputs) ... LIMIT 10 | 347.81 GB | $2.12 |
| two columns, no filter | 101.73 GB | $0.62 |
| one column ... LIMIT 10 | 90.73 GB | $0.55 |
| COUNT(DISTINCT hash) | 90.73 GB | $0.55 |
| APPROX_COUNT_DISTINCT(hash) | 90.73 GB | $0.55 |
| one column, filter block_number > 600000 | 69.59 GB | $0.42 |
| one column, filter EXTRACT(YEAR ...) = 2020 | 7.82 GB | $0.05 |
| one column, filter block_timestamp_month = Jan 2020 | 746.59 MB | under $0.01 |
| one column, filter DATE(block_timestamp) = one day | 85.5 MB | under $0.01 |
| COUNT(*) | 0 B | under $0.01 |

What this shows:
- **LIMIT is not a cost control.** Same bytes with or without it.
- **Two nested columns carry most of the table.** Dropping `inputs` and `outputs` from `SELECT *` cuts 2.38 TB to 347.81 GB.
- **APPROX_COUNT_DISTINCT and COUNT(DISTINCT) have the same estimated scan bytes here.** These dry runs do not measure execution time or compute use.
- **COUNT(*) has a 0-byte estimate in this measurement.** This observation is specific to the query on this public table.
- **A filter on `block_number` barely helps** (69.59 GB of 90.73 GB), while time filters cut the scan by 2 to 3 orders of magnitude. I did not determine why the `DATE(block_timestamp)` filter prunes so well: the table's DDL is hidden for public datasets, so I report the measurement without claiming a mechanism.

## 2. Partitioning and clustering, real runs
I copied January 2020 (9,612,337 rows, 9 columns) into three sandbox tables and ran the same queries on each. Bytes are "Bytes processed" and "Bytes billed" from each job's Job information tab (MB means MiB). Raw numbers: `measurements/lab_runs.json`.

| Query | No partition, no cluster | Clustered by block_number | Partitioned by day + clustered |
|---|---|---|---|
| SUM(fee) WHERE block_number BETWEEN 612600 AND 612700 | 220.01 MB (billed 221) | 18.96 MB (billed 19) | 6.67 MB (billed 10) |
| SUM(fee) WHERE DATE(block_timestamp) = '2020-01-15' | 220.01 MB (billed 221) | 11.54 MB (billed 12) | 7.61 MB (billed 10) |

- Clustering cut the range query by 11.6x and partition plus cluster by 33x in bytes processed. Billing floors at 10 MB per table, so the last two cells bill the same.
- Clustering also helped the date filter because `block_number` rises with time in this table. Clustering on an unrelated column would not do that; I did not test that case.
- One table, one month, two queries. These are demonstrations, not a benchmark.

## 3. Predicting bytes from column types
BigQuery documents per-type storage sizes (INT64 8 bytes, NUMERIC 16, BOOL 1, STRING 2 + UTF-8 length). `bqcost.estimate` multiplies the columns a query reads by the row count. I wrote down predictions before dry-running them:

| Query on the lab table | Predicted | Console |
|---|---|---|
| SELECT `hash` | 605.02 MiB | 605.02 MB |
| SELECT * | 1347.55 MiB | 1.32 GB (= 1347.5 MiB) |
| SUM(fee) WHERE block_number ... (fee NUMERIC + block_number INT64) | 220.01 MiB | 220.01 MB |

These are the checks `tests/test_estimate.py` locks in. Catalog average byte lengths are interpreted as decimal values and combined with exact rational arithmetic before multiplying by row counts and taking one byte ceiling per table. This avoids both lost bytes above 2^53 rows and an extra byte from binary `0.1 + 0.2` rounding. It does not make estimated average lengths or null-density assumptions exact. Billing ceilings use integer arithmetic, including counters beyond floating-point integer precision; boundary tests require billed bytes to cover processed bytes and round to whole MiB without an extra MiB at exact boundaries. The `hash` column is a 64-character string, so I used an average length of 64 (66 bytes per value).

## Use it
```
pip install -r requirements.txt
python -m pytest -q                 # estimates, scope handling and lint regressions
python scripts/report.py            # rebuilds the table and chart from measurements/
PYTHONPATH=src python -m bqcost "SELECT * FROM tx_part_clust LIMIT 10"
```
Output for that query: three findings (SELECT *, LIMIT as cost control, no partition filter) and an estimate of 1348 MiB billed.

To build a catalog for your own dataset instead of writing it by hand, export `INFORMATION_SCHEMA.COLUMNS` (`table_name, column_name, data_type, is_partitioning_column`, and optionally `clustering_ordinal_position`, which is stored as `cluster_columns` in order) and `INFORMATION_SCHEMA.TABLE_STORAGE` (`table_name, total_rows`) from the console, then:
```
PYTHONPATH=src python -m bqcost.catalog columns.csv --storage storage.csv --avg-len my_table.my_string_col=64 -o catalog/mine.json
PYTHONPATH=src python -m bqcost --catalog catalog/mine.json "SELECT ..."
```
Metadata does not include the average length of STRING and BYTES values, so those columns have no `avg_len` unless you pass `--avg-len`, and the estimator refuses to price a query that reads one. Types like `NUMERIC(10, 2)` are stored as `NUMERIC`. I tested this by rebuilding the hand-written lab catalog from its own column list and checking it comes out identical; I have not yet run it on a live `INFORMATION_SCHEMA` export from BigQuery.

### Partition pruning (optional)
If a catalog entry has a `partition_column` of type DATE, TIMESTAMP or DATETIME and a `partitions` map of daily partition id to row count (the `partition_id` and `total_rows` columns of `INFORMATION_SCHEMA.PARTITIONS`), the estimator drops the partitions the WHERE clause rules out and prices only the remaining rows:
```
"tx_part_clust": {"rows": 9612337, "partition_column": "block_timestamp", "partitions": {"20200101": 310000, ...}, "columns": {...}}
```
It understands a top-level AND of `=`, `<`, `<=`, `>`, `>=` and `BETWEEN` against date literals (`'2020-01-15'` or `DATE '2020-01-15'`), on the column itself or on `DATE(column)`. A bare TIMESTAMP column compared with `>` a midnight literal keeps that day, because later rows on that day still match. Everything else (OR, NOT, other functions, TIMESTAMP literals, joins, hourly or monthly partitions, `__NULL__` partitions) keeps every partition, so the number stays an upper bound. The CLI says when pruning was applied.

Check against my lab: I did not save per-day row counts of the January copy, so I cannot test this on the real partitions. If the 31 days were exactly equal, the one-day query would predict 7.10 MiB; the real job processed 7.61 MiB, about 7% more, so days are not equal. The tests use synthetic partitions with unequal sizes instead. To build the map from an export instead of by hand, pass `--partitions parts.csv` (columns `table_name, partition_id, total_rows` from `INFORMATION_SCHEMA.PARTITIONS`) to `bqcost.catalog`. It refuses duplicate partitions, empty ids, non-integer or negative counts, and a partition list for a table with no partitioning column. Special ids such as `__NULL__` are stored as given and make the estimator keep every partition. I tested this on synthetic exports, not on a live `PARTITIONS` query.

Lint rules (each tied to a measurement above): `BQ001` SELECT *, `BQ002` LIMIT with no filter or aggregate, `BQ003` no filter on a declared partition column, `BQ004` COUNT(DISTINCT) note (info only), `BQ005` a table with `cluster_columns` in the catalog is queried without a WHERE filter on its leading cluster column (info only; it only says clustering cannot help, the estimate is unchanged and still an upper bound). The lab catalog marks `tx_clust` and `tx_part_clust` as clustered by `block_number`. SQL is parsed with [sqlglot](https://github.com/tobymao/sqlglot).

## Decisions and trade-offs
- **Dry runs over real runs.** A dry run reports bytes without executing or billing, so every public-table number cost nothing and can be reproduced by anyone with a Google account. Only the sandbox experiments ran real jobs.
- **A parsed query tree instead of regular expressions.** `SELECT * EXCEPT(...)`, table aliases and `COUNT(*)` all break string matching. sqlglot's tree made each of them a tested case.
- **Refuse rather than guess.** The estimator raises an error for an unknown table or an unmodeled type (ARRAY, STRUCT, JSON). A silent wrong number is worse than no number for a cost tool.
- **One rule per measurement.** Each lint rule exists because a table above shows what it costs. I left out rules I had not measured.
- **Binary units.** The console's GB and TB are powers of 1024 (the 220.01 figure only reconciles that way), so prices use per-TiB.

## Next steps
Try the catalog builder (including `--partitions`) and the partition pruning model on a live `INFORMATION_SCHEMA` export, model cluster pruning itself (the catalog now records clustering columns and the linter uses them, but the byte estimate does not), and run the same measurements on a table with nested columns of my own.

## Limits, stated plainly
- **Estimates are for column pruning, plus daily partition pruning when the catalog lists partitions.** Cluster pruning is not modeled, and a filtered query on a table without a partition listing gets an upper bound. It supports one SELECT scope with cataloged tables and explicit JOIN ON columns. Qualified stars read only their source table; unknown or ambiguous columns are refused. Qualified table names require matching full catalog keys, rather than borrowing another dataset's same-named table metadata.
- **Unsupported SQL is explicit.** CTEs, subqueries, set operations, self-joins, USING/NATURAL joins and star REPLACE/RENAME are refused. STRING/BYTES estimates require a finite non-negative average byte length; missing metadata is not treated as zero. The linter checks the table alias of partition-column references but cannot prove that a predicate actually prunes data.
- **Console numbers are dry-run estimates or sandbox job stats, not an invoice.** The sandbox has no billing, so nothing here was charged. Costs are computed from bytes at the list price.
- **Unit assumption.** The console's GB/TB are binary (the 220.01 MB figure matches 24 bytes x 9,612,337 rows in MiB exactly), and I price them per TiB.
- **Public-table results are read-only measurements** of one table I did not build. Its layout is not visible to me.
- **Sandbox quirks found:** a table copy using default options came back with 0 rows because the sandbox's default 60-day partition expiry removed the old partitions; creating it with `OPTIONS(partition_expiration_days=3650)` kept the data. The free storage quota (about 10 GB) was also hit once on a larger copy.
- Prices change. Re-check the pricing page before relying on the dollar figures.

## Stack
Python, sqlglot, matplotlib, pytest, ruff, GitHub Actions. BigQuery console for measurement.
