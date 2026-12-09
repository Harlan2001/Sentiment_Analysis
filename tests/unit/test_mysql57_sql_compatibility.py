"""Prevent MySQL 8-only SQL from slipping into backend/offline scripts.

CI's main integration database is MySQL 8.0, while the SaaS production database
is MySQL 5.7. This guard covers SQL strings that are not necessarily exercised
by integration tests.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYTHON_ROOTS = (ROOT / "backend", ROOT / "scripts")

SQLISH = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|REPLACE)\b", re.IGNORECASE)
FORBIDDEN = {
    "window_function": re.compile(
        r"\b(?:ROW_NUMBER|RANK|DENSE_RANK|PERCENT_RANK|CUME_DIST|NTILE|"
        r"LAG|LEAD|FIRST_VALUE|LAST_VALUE|NTH_VALUE)\s*\(",
        re.IGNORECASE,
    ),
    "over_clause": re.compile(r"\bOVER\s*\(", re.IGNORECASE),
    "cte": re.compile(
        r"\bWITH\s+(?:RECURSIVE\s+)?[A-Za-z_]\w*\s+AS\s*\(", re.IGNORECASE
    ),
    "skip_locked_or_nowait": re.compile(
        r"\b(?:SKIP\s+LOCKED|NOWAIT)\b", re.IGNORECASE
    ),
    "json8": re.compile(r"\b(?:JSON_TABLE|JSON_VALUE)\s*\(", re.IGNORECASE),
    "regexp8": re.compile(
        r"\b(?:REGEXP_REPLACE|REGEXP_SUBSTR|REGEXP_INSTR|REGEXP_LIKE)\s*\(",
        re.IGNORECASE,
    ),
    "lateral": re.compile(r"\bLATERAL\b", re.IGNORECASE),
    "member_of": re.compile(r"\bMEMBER\s+OF\b", re.IGNORECASE),
    "set_op_8": re.compile(
        r"\b(?:INTERSECT|EXCEPT)\s+(?:ALL|DISTINCT|SELECT)\b", re.IGNORECASE
    ),
    "fetch_first": re.compile(r"\bFETCH\s+(?:FIRST|NEXT)\b", re.IGNORECASE),
    "values_row": re.compile(r"\bVALUES\s+ROW\s*\(", re.IGNORECASE),
    "grouping": re.compile(r"\bGROUPING\s*\(", re.IGNORECASE),
}


def _sql_fragments():
    for root in PYTHON_ROOTS:
        for path in root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    values = [node.value]
                elif isinstance(node, ast.JoinedStr):
                    values = [
                        part.value
                        for part in node.values
                        if isinstance(part, ast.Constant) and isinstance(part.value, str)
                    ]
                else:
                    continue
                for value in values:
                    if SQLISH.search(value):
                        yield path, node.lineno, value


def test_no_mysql8_only_sql_constructs():
    findings: list[str] = []
    scanned = 0
    for path, lineno, sql in _sql_fragments():
        scanned += 1
        for name, pattern in FORBIDDEN.items():
            if pattern.search(sql):
                relative = path.relative_to(ROOT)
                snippet = " ".join(sql.split())[:180]
                findings.append(f"{relative}:{lineno} [{name}] {snippet}")

    assert scanned > 500, "SQL scanner unexpectedly found too few fragments"
    assert not findings, "MySQL 5.7-incompatible SQL found:\n" + "\n".join(findings)
