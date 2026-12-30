import argparse
import json
import sys
from pathlib import Path

from .estimate import UnsupportedQuery, estimate_query
from .lint import lint_sql


def main() -> int:
    ap = argparse.ArgumentParser(prog="bqcost", description="Lint and estimate BigQuery query cost")
    ap.add_argument("sql", help="SQL text or path to a SQL file")
    ap.add_argument("--catalog", default="catalog/lab_tables.json")
    args = ap.parse_args()
    sql_path = Path(args.sql)
    sql = sql_path.read_text() if sql_path.is_file() else args.sql
    with open(args.catalog) as f:
        cat = json.load(f)
    parts = {k: v["partition_column"] for k, v in cat.items() if v.get("partition_column")}
    clusters = {k: v["cluster_columns"] for k, v in cat.items() if v.get("cluster_columns")}
    findings = lint_sql(sql, parts, clusters)
    for f in findings:
        print(f"[{f.severity}] {f.rule}: {f.message}")
    try:
        e = estimate_query(sql, cat)
        pruned = [f"{t}: {k} of {n} partitions" for t, (k, n) in e.partitions_read.items()]
        note = "partition pruning applied, " + ", ".join(pruned) if pruned else "upper bound if filtered"
        proc, billed = e.processed_bytes / 2**20, e.billed_bytes / 2**20
        print(f"estimate: {proc:.2f} MiB processed, {billed:.0f} MiB billed, "
              f"about ${e.cost_usd:.6f} ({note})")
    except UnsupportedQuery as err:
        print(f"estimate unavailable: {err}", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
