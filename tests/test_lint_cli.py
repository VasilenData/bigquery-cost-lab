import sys

from bqcost.__main__ import main


def test_cli_reads_sql_file_and_orders_findings_by_line_then_rule(tmp_path, monkeypatch, capsys):
    sql_file = tmp_path / "findings.sql"
    sql_file.write_text("SELECT *\nFROM tx_part_clust\nLIMIT 10\n")
    monkeypatch.setattr(sys, "argv", ["bqcost", str(sql_file)])

    exit_code = main()
    output = capsys.readouterr().out
    rules = [line.split("] ", 1)[1].split(":", 1)[0] for line in output.splitlines()
              if line.startswith("[")]

    assert exit_code == 1
    assert rules == ["BQ001", "BQ003", "BQ005", "BQ002"]


def test_cli_clean_sql_file_returns_zero(tmp_path, monkeypatch, capsys):
    sql_file = tmp_path / "clean.sql"
    sql_file.write_text("SELECT fee\nFROM tx_plain\nWHERE block_number > 0\n")
    monkeypatch.setattr(sys, "argv", ["bqcost", str(sql_file)])

    exit_code = main()
    output = capsys.readouterr().out

    assert exit_code == 0
    assert not any(line.startswith("[") for line in output.splitlines())


def test_cli_accepts_inline_sql_longer_than_a_path(monkeypatch, capsys):
    columns = ", ".join(f"col_{i}" for i in range(80))
    sql = f"SELECT {columns} FROM tx_plain WHERE block_number > 0"
    assert len(sql) > 300
    monkeypatch.setattr(sys, "argv", ["bqcost", sql])

    exit_code = main()

    assert exit_code == 0
    assert not any(line.startswith("[") for line in capsys.readouterr().out.splitlines())
