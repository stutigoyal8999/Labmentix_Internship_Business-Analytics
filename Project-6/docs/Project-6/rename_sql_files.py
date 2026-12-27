"""Rename the three SQL files to the names used in the brief and fix every reference.

Run once from the Project-6 folder:   python rename_sql_files.py
"""
from pathlib import Path

renames = {
    "sql/schema.sql": "sql/01_schema.sql",
    "sql/indexes.sql": "sql/02_indexes.sql",
    "sql/analysis_queries.sql": "sql/03_analysis_queries.sql",
}
for old, new in renames.items():
    if Path(old).exists():
        Path(old).rename(new)
        print("renamed", old, "->", new)
    else:
        print("not found (already renamed?)", old)


def replace_in(path, pairs):
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    for a, b in pairs:
        text = text.replace(a, b)
    p.write_text(text, encoding="utf-8")
    print("updated", path)


replace_in("src/load/schema.py", [('SQL_FILES = ["schema.sql", "indexes.sql"]',
                                   'SQL_FILES = ["01_schema.sql", "02_indexes.sql"]')])
replace_in("sql/03_analysis_queries.sql", [("-- analysis_queries.sql :", "-- 03_analysis_queries.sql :")])
nb = Path("notebooks/api_exploration.ipynb")
text = nb.read_text(encoding="utf-8")
if "03_analysis_queries.sql" not in text:
    nb.write_text(text.replace("analysis_queries.sql", "03_analysis_queries.sql"), encoding="utf-8")
    print("updated", nb)
else:
    print("notebook already updated")
