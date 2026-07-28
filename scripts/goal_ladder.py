#!/usr/bin/env python3
"""goal-ladder — check whether a goal is actually connected to anything you do.

Most goals fail structurally rather than through lack of effort: nothing measures them,
no commitment at any horizon references them, or six of them compete for the same week.
This reads a goal definition and reports where the ladder between intent and action has
a missing rung.

It does not invent commitments. A gap is reported as a gap.

Offline. Read-only. No network.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from scoutkit import Finding, Report, Severity, read_json  # noqa: E402
from scoutkit.cli import run  # noqa: E402
from scoutkit.io import EvidenceError  # noqa: E402
from scoutkit.text import significant_tokens  # noqa: E402

SKILL = "goal-ladder"
TITLE = "Goal Ladder — from stated goal to this week's commitments"

HORIZONS = ("quarterly", "monthly", "weekly", "daily")
MAX_CONCURRENT = 3
LINK_THRESHOLD = 0.15


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return parsed.astimezone(timezone.utc).date() if parsed.tzinfo else parsed.date()


def load_goals(path: str) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        raise EvidenceError(f"no such path: {p}")
    payload = read_json(p)
    if isinstance(payload, dict):
        for key in ("goals", "items"):
            if key in payload:
                payload = payload[key]
                break
        else:
            payload = [payload]
    if not isinstance(payload, list):
        raise EvidenceError("goals must be a list of objects")

    goals: list[dict[str, Any]] = []
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise EvidenceError("each goal must be a JSON object")
        statement = str(item.get("statement") or item.get("goal") or item.get("name") or "").strip()
        if not statement:
            raise EvidenceError(f"goal {index} has no statement")
        commitments = item.get("commitments") or {}
        if isinstance(commitments, list):
            commitments = {"unspecified": commitments}
        if not isinstance(commitments, dict):
            raise EvidenceError("commitments must be an object keyed by horizon, or a list")
        goals.append({
            "statement": statement,
            "active": bool(item.get("active", True)),
            "deadline": _parse_date(item.get("deadline") or item.get("by") or item.get("horizon_end")),
            "measures": [str(m).strip() for m in (item.get("measures") or item.get("measure") or []) if str(m).strip()],
            "commitments": {str(k).lower(): [str(c).strip() for c in (v or []) if str(c).strip()]
                            for k, v in commitments.items()},
            "tokens": significant_tokens(statement),
        })
    if not goals:
        raise EvidenceError(f"no goals found in {p}")
    return goals


def analyze(args: argparse.Namespace) -> Report:
    goals = load_goals(args.input)
    supplied = getattr(args, "as_of", None)
    as_of = _parse_date(supplied)
    if supplied and as_of is None:
        raise EvidenceError(f"--as-of is not a date: {supplied}")
    today = as_of or datetime.now(timezone.utc).date()

    report = Report(skill=SKILL, subject=str(Path(args.input).name))

    def add(code: str, severity: str, title: str, detail: str, locator: str, fix: str) -> None:
        report.add(Finding(code=code, severity=severity, title=title,
                           detail=detail, locator=locator, recommendation=fix))

    active = [g for g in goals if g["active"]]
    if len(active) > MAX_CONCURRENT:
        add("GL005", Severity.MEDIUM, "More active goals than a week can carry",
            f"{len(active)} goals are active at once. Past about {MAX_CONCURRENT}, they stop "
            f"competing for attention and start borrowing it from each other.",
            f"{len(active)} goals", "Pick the ones that matter this quarter and park the rest explicitly.")

    ladder: list[dict[str, Any]] = []
    for goal in goals:
        name = goal["statement"][:70]
        commitments = goal["commitments"]
        all_commitments = [c for values in commitments.values() for c in values]

        if not goal["measures"]:
            add("GL001", Severity.HIGH, "Goal has no measure",
                f"\"{name}\" states an intention with nothing that would show whether it happened. "
                f"An unfalsifiable goal cannot be finished, only abandoned.",
                name, "Name one thing that will be observably different, and how you would check it.")

        present = [h for h in HORIZONS if commitments.get(h)]
        if goal["active"] and not all_commitments:
            add("GL002", Severity.HIGH, "Goal has no commitments at any horizon",
                f"\"{name}\" is active but nothing at any horizon is committed to it. This is the "
                f"gap where goals actually die.",
                name, "Add one commitment for this week. Not a plan to plan — an action.")
        elif goal["active"] and "weekly" not in commitments and "daily" not in commitments:
            add("GL003", Severity.MEDIUM, "Nothing lands in the near horizon",
                f"\"{name}\" has commitments at {', '.join(present) or 'a distant horizon'} but "
                f"nothing weekly or daily, so no action touches it before the horizon arrives.",
                name, "Break the nearest commitment down until something fits in a week.")

        if goal["measures"] and all_commitments:
            measure_tokens: set[str] = set()
            for measure in goal["measures"]:
                measure_tokens |= significant_tokens(measure)
            commitment_tokens: set[str] = set()
            for commitment in all_commitments:
                commitment_tokens |= significant_tokens(commitment)
            if measure_tokens and commitment_tokens:
                # Containment, not Jaccard: the question is whether the commitments cover
                # the measure's vocabulary, and a goal with many commitments should not
                # look less connected than one with a single commitment.
                covered = len(measure_tokens & commitment_tokens) / len(measure_tokens)
                if covered < LINK_THRESHOLD:
                    add("GL004", Severity.MEDIUM, "Commitments do not visibly serve the measure",
                        f"\"{name}\" measures one thing and commits to another; the commitments cover "
                        f"{covered:.0%} of the measure's vocabulary. Either the measure is wrong or "
                        f"the work is.",
                        name, "Restate the commitments in the terms the measure uses, or change the measure.")

        if goal["deadline"] and goal["active"] and goal["deadline"] < today:
            overdue = (today - goal["deadline"]).days
            add("GL006", Severity.MEDIUM, "Deadline has passed and the goal is still open",
                f"\"{name}\" was due {overdue} days ago and is still marked active.",
                name, "Close it, extend it deliberately, or admit it is not happening.")

        ladder.append({
            "goal": goal["statement"][:160],
            "active": goal["active"],
            "measures": goal["measures"],
            "deadline": goal["deadline"].isoformat() if goal["deadline"] else None,
            "horizons": {h: commitments.get(h, []) for h in HORIZONS if commitments.get(h)},
            "other_commitments": {k: v for k, v in commitments.items() if k not in HORIZONS},
            "commitment_count": len(all_commitments),
            "complete": bool(goal["measures"]) and bool(all_commitments),
        })

    report.sections["ladder"] = ladder
    report.summary = {
        "goals": len(goals),
        "active": len(active),
        "without_measures": sum(1 for g in goals if not g["measures"]),
        "without_commitments": sum(1 for row in ladder if row["commitment_count"] == 0),
        "complete": sum(1 for row in ladder if row["complete"]),
    }
    report.note("Nothing is generated. Missing rungs are reported as missing; this engine will not "
                "invent a commitment on your behalf.")
    report.note("The link between measure and commitment is lexical, so work described in different "
                "words than its measure will look disconnected when it is not.")
    report.decide_verdict()
    return report


def _extend(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--as-of", help="treat this ISO date as today, for reproducible runs")


def main(argv: list[str] | None = None) -> int:
    return run(
        argv, skill=SKILL, title=TITLE,
        description="Check whether a goal is connected to measures and near-horizon commitments.",
        analyze=analyze, extend=_extend,
    )


if __name__ == "__main__":
    raise SystemExit(main())
