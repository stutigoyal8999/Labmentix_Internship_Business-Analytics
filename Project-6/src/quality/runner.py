"""Run the data-quality rules, store the results in dq_results and enforce the ERROR gate."""
import logging
from dataclasses import dataclass

from sqlalchemy import text

from src.load.run_log import logged_step
from src.quality.rules import RULES, Rule

log = logging.getLogger("quality")


class DataQualityError(Exception):
    """Raised when at least one ERROR rule fails. The pipeline must stop before loading the marts."""


@dataclass
class RuleResult:
    rule: Rule
    failed_rows: int
    total_rows: int
    passed: bool


def evaluate(rule, failed_rows, total_rows):
    """A rule passes when the failures stay within its allowed share (default 0)."""
    return failed_rows <= rule.max_fail_share * total_rows


def select_rules(stage=None, dialect="postgresql", rules=None):
    chosen = RULES if rules is None else rules
    return [r for r in chosen
            if (stage is None or r.stage == stage) and (r.portable or dialect == "postgresql")]


def run_rules(conn, rules):
    """Run every rule on an open connection and return one RuleResult per rule."""
    results = []
    for rule in rules:
        failed, total = conn.execute(text(rule.sql)).one()
        failed, total = int(failed or 0), int(total or 0)
        results.append(RuleResult(rule, failed, total, evaluate(rule, failed, total)))
    return results


def save_results(conn, results, run_id=None):
    """Write one dq_results row per rule."""
    for r in results:
        conn.execute(text(
            "INSERT INTO dq_results (run_id, rule_name, table_name, severity, passed, failed_rows) "
            "VALUES (:run_id, :rule, :tbl, :sev, :passed, :failed)"
        ), {"run_id": run_id, "rule": r.rule.name, "tbl": r.rule.table, "sev": r.rule.severity,
            "passed": r.passed, "failed": r.failed_rows})


def enforce_gate(results):
    """Raise DataQualityError if any ERROR rule failed. WARN failures never stop the pipeline."""
    broken = [r for r in results if r.rule.severity == "ERROR" and not r.passed]
    if broken:
        names = ", ".join(f"{r.rule.name} ({r.failed_rows} of {r.total_rows})" for r in broken)
        raise DataQualityError(f"ERROR rules failed: {names}")


def run_quality_checks(engine, stage="core", enforce=True):
    """Run the rules of one stage, log the step, store the results, and enforce the gate."""
    rules = select_rules(stage, engine.dialect.name)
    with logged_step(engine, f"dq_{stage}") as stats:
        with engine.begin() as conn:
            results = run_rules(conn, rules)
            save_results(conn, results, stats["run_id"])
        stats["rows_extracted"] = len(results)
        stats["rows_loaded"] = len(results)
    for r in results:
        level = logging.INFO if r.passed else (logging.ERROR if r.rule.severity == "ERROR" else logging.WARNING)
        log.log(level, "%-42s %-5s %s (%d of %d rows)", r.rule.name, r.rule.severity,
                "PASS" if r.passed else "FAIL", r.failed_rows, r.total_rows)
    if enforce:
        enforce_gate(results)
    return results
