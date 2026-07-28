"""Tests for goal-ladder."""

from __future__ import annotations

import json

import pytest

import goal_ladder as gl
from scoutkit.io import EvidenceError

TODAY = "2026-07-27"

COMPLETE = {
    "statement": "Ship the streaming exporter to every customer",
    "active": True,
    "measures": ["All exports stream with memory under 200MB"],
    "commitments": {
        "quarterly": ["Roll the streaming exporter to all tenants"],
        "weekly": ["Fix the streaming chunk boundary", "Measure exporter memory on staging"],
    },
}


def analyze(goals, tmp_path, as_of=TODAY):
    path = tmp_path / "g.json"
    path.write_text(json.dumps({"goals": goals}), encoding="utf-8")
    return gl.analyze(gl.argparse.Namespace(input=str(path), as_of=as_of))


def codes(report) -> set[str]:
    return {f.code for f in report.findings}


class TestLadderIntegrity:
    def test_a_complete_goal_passes(self, tmp_path):
        report = analyze([COMPLETE], tmp_path)
        assert report.verdict == "pass"
        assert report.sections["ladder"][0]["complete"] is True

    def test_a_goal_without_a_measure_is_high(self, tmp_path):
        goal = {**COMPLETE, "measures": []}
        assert "GL001" in codes(analyze([goal], tmp_path))

    def test_a_goal_without_any_commitment_is_high(self, tmp_path):
        goal = {**COMPLETE, "commitments": {}}
        report = analyze([goal], tmp_path)
        assert "GL002" in codes(report)
        assert report.summary["without_commitments"] == 1

    def test_a_goal_with_only_distant_commitments_is_flagged(self, tmp_path):
        goal = {**COMPLETE, "commitments": {"quarterly": ["Roll the exporter to all tenants"]}}
        report = analyze([goal], tmp_path)
        assert "GL003" in codes(report)
        assert "GL002" not in codes(report)

    def test_daily_commitments_satisfy_the_near_horizon(self, tmp_path):
        goal = {**COMPLETE, "commitments": {"daily": ["Measure exporter memory"]}}
        assert "GL003" not in codes(analyze([goal], tmp_path))


class TestMeasureLinkage:
    def test_commitments_that_serve_the_measure_are_not_flagged(self, tmp_path):
        assert "GL004" not in codes(analyze([COMPLETE], tmp_path))

    def test_disconnected_commitments_are_flagged(self, tmp_path):
        goal = {
            "statement": "Reduce on-call noise",
            "measures": ["Fewer than three pages per week"],
            "commitments": {"weekly": ["Refactor the billing importer"]},
        }
        assert "GL004" in codes(analyze([goal], tmp_path))


class TestDeadlinesAndLoad:
    def test_a_passed_deadline_on_an_open_goal_is_flagged(self, tmp_path):
        goal = {**COMPLETE, "deadline": "2026-06-01"}
        assert "GL006" in codes(analyze([goal], tmp_path))

    def test_a_future_deadline_is_fine(self, tmp_path):
        goal = {**COMPLETE, "deadline": "2026-09-30"}
        assert "GL006" not in codes(analyze([goal], tmp_path))

    def test_an_inactive_goal_with_a_passed_deadline_is_left_alone(self, tmp_path):
        goal = {**COMPLETE, "deadline": "2026-06-01", "active": False}
        assert "GL006" not in codes(analyze([goal], tmp_path))

    def test_too_many_active_goals_is_flagged(self, tmp_path):
        goals = [{**COMPLETE, "statement": f"Goal number {i}"} for i in range(5)]
        report = analyze(goals, tmp_path)
        assert "GL005" in codes(report)
        assert report.summary["active"] == 5

    def test_a_small_set_of_goals_is_not_flagged(self, tmp_path):
        assert "GL005" not in codes(analyze([COMPLETE], tmp_path))


class TestLoading:
    def test_a_single_goal_object_is_accepted(self, tmp_path):
        path = tmp_path / "g.json"
        path.write_text(json.dumps(COMPLETE), encoding="utf-8")
        report = gl.analyze(gl.argparse.Namespace(input=str(path), as_of=TODAY))
        assert report.summary["goals"] == 1

    def test_a_commitment_list_is_accepted_without_horizons(self, tmp_path):
        goal = {**COMPLETE, "commitments": ["Fix the streaming chunk boundary"]}
        report = analyze([goal], tmp_path)
        assert report.sections["ladder"][0]["commitment_count"] == 1

    def test_a_goal_without_a_statement_is_an_evidence_error(self, tmp_path):
        with pytest.raises(EvidenceError):
            analyze([{"measures": ["x"]}], tmp_path)

    def test_missing_file_is_an_evidence_error(self, tmp_path):
        with pytest.raises(EvidenceError):
            gl.load_goals(str(tmp_path / "absent.json"))

    def test_a_bad_as_of_is_an_evidence_error(self, tmp_path):
        with pytest.raises(EvidenceError):
            analyze([COMPLETE], tmp_path, as_of="nope")

    def test_it_never_invents_commitments(self, tmp_path):
        report = analyze([{**COMPLETE, "commitments": {}}], tmp_path)
        assert report.sections["ladder"][0]["commitment_count"] == 0
        assert any("will not" in n and "invent" in n for n in report.notes)


class TestBundledExample:
    def test_the_example_surfaces_its_planted_defects(self, template):
        path = template("goal-ladder", "goal.example.json")
        report = gl.analyze(gl.argparse.Namespace(input=str(path), as_of=TODAY))
        assert {"GL001", "GL002", "GL003", "GL005", "GL006"} <= codes(report)
