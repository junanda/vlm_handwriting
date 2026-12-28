"""docs/database.md lists every table and column with its type, and nothing that does not exist."""

import re

from app.config import ROOT


def documented() -> dict[str, dict[str, str]]:
    tables, current = {}, None
    for line in (ROOT / "docs" / "database.md").read_text().splitlines():
        if line.startswith("#"):
            m = re.fullmatch(r"## `(\w+)`", line)
            current = tables.setdefault(m[1], {}) if m else None
        elif current is not None and (m := re.match(r"\| `(\w+)` \| ([\w ]+) \|", line)):
            current[m[1]] = m[2]
    return tables


async def test_document_matches_the_database(pool):
    rows = await pool.fetch("""SELECT table_name, column_name, data_type FROM information_schema.columns
                               WHERE table_schema = current_schema()""")
    actual = {}
    for r in rows:
        actual.setdefault(r["table_name"], {})[r["column_name"]] = r["data_type"]
    assert documented() == actual


async def test_document_names_every_trigger(pool):
    names = await pool.fetch("""SELECT DISTINCT trigger_name FROM information_schema.triggers
                                WHERE trigger_schema = current_schema()""")
    text = (ROOT / "docs" / "database.md").read_text()
    assert names and all(f"| `{r['trigger_name']}` |" in text for r in names)
