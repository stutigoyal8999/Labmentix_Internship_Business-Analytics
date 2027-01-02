"""Read the numbered tasks from sql/03_analysis_queries.sql."""
import re

from src.config import ROOT

QUERY_FILE = ROOT / "sql" / "03_analysis_queries.sql"
_MARKER = re.compile(r"^-- TASK (\d+): (.*)$", re.MULTILINE)


def load_queries(path=QUERY_FILE):
    """Return {task number: (title, sql text)} for every '-- TASK n:' block in the file."""
    text_ = path.read_text(encoding="utf-8")
    markers = list(_MARKER.finditer(text_))
    tasks = {}
    for position, marker in enumerate(markers):
        end = markers[position + 1].start() if position + 1 < len(markers) else len(text_)
        tasks[int(marker.group(1))] = (marker.group(2).strip(), text_[marker.end():end].strip())
    return tasks
