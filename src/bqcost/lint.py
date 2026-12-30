"""Rule-based linter for BigQuery SQL cost anti-patterns. Each rule cites a measurement in the README."""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str      # "high" | "medium" | "info"
    message: str


def _source_line(node: exp.Expression) -> int:
    return next((child.meta["line"] for child in node.walk() if child.meta.get("line")), 0)


def _real_stars(tree):
    return [s for s in tree.find_all(exp.Star) if not isinstance(s.parent, exp.Count)]


def _filters_on(tree, column: str, alias: str, single: bool) -> bool:
    where = tree.args.get("where")
    if where is None:
        return False
    return any(c.name.lower() == column.lower() and
               (c.table.lower() == alias or (not c.table and single)) for c in where.find_all(exp.Column))


def lint_sql(
    sql: str,
    partition_columns: dict[str, str] | None = None,
    cluster_columns: dict[str, list[str]] | None = None,
) -> list[Finding]:
    """Return findings ordered by source line, then rule code and message.

    partition_columns maps table name to partition column; cluster_columns maps
    table name to clustering columns in order.
    """
    tree = sqlglot.parse_one(sql, read="bigquery")
    out: list[tuple[int, Finding]] = []

    def add(node: exp.Expression, finding: Finding) -> None:
        out.append((_source_line(node), finding))

    stars = _real_stars(tree)
    if stars:
        star = min(stars, key=_source_line)
        add(
            star,
            Finding(
                "BQ001",
                "high",
                "SELECT * reads every column; list the columns you need "
                "(or use SELECT * EXCEPT(...) to drop wide nested ones).",
            ),
        )
    limit = tree.find(exp.Limit)
    has_filter = tree.find(exp.Where) is not None
    has_agg = tree.find(exp.AggFunc) is not None or tree.find(exp.Group) is not None
    if limit is not None and not has_filter and not has_agg:
        add(
            limit,
            Finding(
                "BQ002",
                "high",
                "LIMIT does not reduce bytes scanned. Filter on a partition "
                "column or sample the table instead.",
            ),
        )
    tables = list(tree.find_all(exp.Table))
    for table in tables:
        name, alias = table.name.lower(), (table.alias or table.name).lower()
        col = (partition_columns or {}).get(name)
        if col and not _filters_on(tree, col, alias, single=len(tables) == 1):
            add(
                table,
                Finding(
                    "BQ003",
                    "high",
                    f"No matching WHERE filter on partition column {alias}.{col}; "
                    "check the dry-run estimate before running this query.",
                ),
            )
    for table in tables:
        name, alias = table.name.lower(), (table.alias or table.name).lower()
        cols = (cluster_columns or {}).get(name)
        if cols and not _filters_on(tree, cols[0], alias, single=len(tables) == 1):
            add(
                table,
                Finding(
                    "BQ005",
                    "info",
                    f"{alias} is clustered by {', '.join(cols)} but there is no WHERE filter on "
                    f"the leading column {cols[0]}, so clustering cannot reduce bytes scanned.",
                ),
            )
    counts = [c for c in tree.find_all(exp.Count) if isinstance(c.this, exp.Distinct)]
    if counts:
        count = min(counts, key=_source_line)
        add(
            count,
            Finding(
                "BQ004",
                "info",
                "COUNT(DISTINCT x) reads the same bytes as "
                "APPROX_COUNT_DISTINCT(x); the approximate form saves compute, not scan cost.",
            ),
        )
    return [finding for _, finding in sorted(out, key=lambda item: (item[0], item[1].rule, item[1].message))]
