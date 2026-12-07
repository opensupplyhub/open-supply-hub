#!/usr/bin/env python3
"""Tests for check-platform-dependencies.py.

Stdlib only, no pytest: the hook itself depends on nothing beyond the
standard library, and a test that needs an install would not run in the
pre-push hook path where the script is also used.

    .claude/hooks/test_check_platform_dependencies.py

The cases below pin the one judgement the blocking finding rests on:
whether a migration physically writes to an indexed table. A false
positive here blocks every PR carrying such a migration; a false
negative lets a per-row reindex reach production. Both directions are
covered deliberately.
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys


def load_hook():
    """Import the hook module despite its non-identifier filename."""
    path = pathlib.Path(__file__).resolve().parent / "check-platform-dependencies.py"
    spec = importlib.util.spec_from_file_location("check_platform_dependencies", path)
    module = importlib.util.module_from_spec(spec)
    # Registered before exec so the module's @dataclass decorators can resolve
    # their own __module__ during class creation.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def sql(statement: str) -> str:
    return f"migrations.RunSQL('{statement}')"


# (expects_write, label, migration text)
WRITE_SIGNAL_CASES = [
    # --- Catalog-only: must NOT be flagged ------------------------------
    # ALTER TABLE ... SET (...) writes pg_class.reloptions and nothing
    # else. facility_post_update_insert_indexing_trigger is AFTER UPDATE
    # OR INSERT ... FOR EACH ROW, so no row event means it cannot fire.
    (False, "storage parameters, single line",
     sql("ALTER TABLE api_facility SET (autovacuum_analyze_threshold = 5000);")),
    (False, "storage parameters, split across concatenated literals",
     "migrations.RunSQL(\n"
     "    'ALTER TABLE api_facility SET ('\n"
     "    'autovacuum_analyze_scale_factor = 0.0);'\n"
     ")"),
    (False, "RESET of storage parameters",
     sql("ALTER TABLE api_facility RESET (autovacuum_analyze_threshold);")),
    (False, "ANALYZE only",
     sql("ANALYZE api_facility;")),
    (False, "several storage actions in one statement",
     sql("ALTER TABLE api_facility SET (fillfactor = 70), RESET (n_distinct);")),
    (False, "storage parameters without a trailing semicolon",
     sql("ALTER TABLE api_facility SET (fillfactor = 70)")),

    # --- Mixed action lists: the storage action must not launder the rest ---
    # PostgreSQL allows several comma-separated actions in one statement, so
    # matching only the leading action would miss the ADD COLUMN here.
    (True, "storage action followed by ADD COLUMN in one statement",
     sql("ALTER TABLE api_facility SET (fillfactor=50), ADD COLUMN x integer;")),
    (True, "ADD COLUMN followed by a storage action in one statement",
     sql("ALTER TABLE api_facility ADD COLUMN x integer, SET (fillfactor=50);")),
    (True, "storage action followed by DROP COLUMN in one statement",
     sql("ALTER TABLE api_facility RESET (n_distinct), DROP COLUMN x;")),

    # --- Real writes: must stay flagged ---------------------------------
    (True, "ADD COLUMN",
     sql("ALTER TABLE api_facility ADD COLUMN is_candidate boolean;")),
    (True, "DROP COLUMN",
     sql("ALTER TABLE api_facility DROP COLUMN is_candidate;")),
    (True, "ALTER COLUMN ... SET NOT NULL",
     sql("ALTER TABLE api_facility ALTER COLUMN name SET NOT NULL;")),
    # Column-level attribute options are catalog-only too, but the
    # conservative verdict is the safe one: flagging costs a review,
    # missing costs a production reindex.
    (True, "ALTER COLUMN ... SET (n_distinct)",
     sql("ALTER TABLE api_facility ALTER COLUMN name SET (n_distinct = 1);")),
    (True, "SET SCHEMA is not a storage parameter",
     sql("ALTER TABLE api_facility SET SCHEMA archive;")),
    (True, "SET LOGGED rewrites the table",
     sql("ALTER TABLE api_facility SET LOGGED;")),
    (True, "SET TABLESPACE rewrites the table",
     sql("ALTER TABLE api_facility SET TABLESPACE fast;")),
    (True, "UPDATE rows",
     sql("UPDATE api_facility SET is_candidate = false;")),
    (True, "DELETE rows",
     sql("DELETE FROM api_facility WHERE id IS NULL;")),
    (True, "INSERT rows",
     sql("INSERT INTO api_facility (id) VALUES (1);")),
    # The exemption is per statement, not per file: one safe statement
    # must never launder a real schema change in the same migration.
    (True, "storage parameters alongside a real column change",
     sql("ALTER TABLE api_facility SET (fillfactor = 70);") + "\n"
     + sql("ALTER TABLE api_facility ADD COLUMN x int;")),
    (True, "AddField on the model",
     "migrations.AddField(model_name='facility', name='x', field=None)"),
    (True, "ONLY qualifier still matches",
     sql("ALTER TABLE ONLY api_facility ADD COLUMN y int;")),

    # --- A different table must not be picked up ------------------------
    (False, "write targets another table entirely",
     sql("ALTER TABLE api_contributor ADD COLUMN z int;")),

    # --- SQL the static reader cannot see through -----------------------
    # Built at runtime, so the action list is unknowable: stay conservative.
    (True, "SQL assembled from a variable",
     "stmt = 'ALTER TABLE api_facility ' + action\nmigrations.RunSQL(stmt)"),
    # An unparseable file has no literals to read, so the raw text is scanned
    # instead. The statement is still legible up to its semicolon, so a
    # storage-only one stays exempt and a mixed one stays a write.
    (False, "unparseable file, storage-only statement",
     "migrations.RunSQL('ALTER TABLE api_facility SET (fillfactor=70);'"),
    (True, "unparseable file, mixed action list",
     "migrations.RunSQL('ALTER TABLE api_facility SET (fillfactor=70), ADD COLUMN x int;'"),
]


def main() -> int:
    hook = load_hook()
    failures = []

    for expects_write, label, content in WRITE_SIGNAL_CASES:
        actual = hook.table_has_write_signal(content, "api_facility", ["facility"])
        ok = actual == expects_write
        if not ok:
            failures.append((label, expects_write, actual))
        print(f"{'ok  ' if ok else 'FAIL'} write={str(actual):5} {label}")

    total = len(WRITE_SIGNAL_CASES)
    print(f"\n{total - len(failures)}/{total} passed")

    for label, expected, actual in failures:
        print(f"  FAILED: {label}: expected write={expected}, got write={actual}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
