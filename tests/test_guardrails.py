import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import prepare_eval
import publish_badge
import summarize_eval
import validate_skill


def _write_results(path: Path, rows):
    fields = [
        "EvalMode", "RunID", "Tier", "ActualModel", "Harness", "Condition",
        "Task", "Rep", "PassFail", "UncachedInputTokens", "CacheReadTokens",
        "OutputTokens", "TotalUncachedPlusOutput", "WallTimeSec",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _row(run_id, condition, task="T1", tier="selected", model="test-model"):
    return {
        "EvalMode": "quick",
        "RunID": run_id,
        "Tier": tier,
        "ActualModel": model,
        "Harness": "test",
        "Condition": condition,
        "Task": task,
        "Rep": "1",
        "PassFail": "Pass",
        "UncachedInputTokens": "100",
        "CacheReadTokens": "0",
        "OutputTokens": "20",
        "TotalUncachedPlusOutput": "120",
        "WallTimeSec": "1",
    }


class QuickReportGuardrailTests(unittest.TestCase):
    def _run_quick_report(self, csv_path):
        args = SimpleNamespace(
            csv=str(csv_path), lint_json="", noise_threshold=5.0,
            quality_verdict="equivalent", invalid_comparison="",
            out="", out_json="", json=False,
        )
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = summarize_eval.cmd_quick_report(args)
        return code, stderr.getvalue()

    def test_accepts_one_matching_off_on_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.csv"
            _write_results(path, [_row("r01", "Off"), _row("r02", "On")])
            code, _ = self._run_quick_report(path)
            self.assertEqual(code, 0)

    def test_rejects_more_than_one_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.csv"
            _write_results(path, [
                _row("r01", "Off"), _row("r02", "On"),
                _row("r03", "Off"), _row("r04", "On"),
            ])
            code, error = self._run_quick_report(path)
            self.assertEqual(code, 1)
            self.assertIn("exactly 2 rows", error)

    def test_rejects_mismatched_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.csv"
            _write_results(path, [_row("r01", "Off"), _row("r02", "On", task="T2")])
            code, error = self._run_quick_report(path)
            self.assertEqual(code, 1)
            self.assertIn("do not match on Task", error)

    def test_full_report_rejects_quick_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.csv"
            _write_results(path, [_row("r01", "Off"), _row("r02", "On")])
            args = SimpleNamespace(csv=str(path))
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = summarize_eval.cmd_report(args)
            self.assertEqual(code, 1)
            self.assertIn("cannot consume Quick", stderr.getvalue())

    def test_full_report_rejects_ambiguous_legacy_two_run_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.csv"
            rows = [_row("r01", "Off"), _row("r02", "On")]
            for row in rows:
                row.pop("EvalMode")
            _write_results(path, rows)
            args = SimpleNamespace(csv=str(path))
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = summarize_eval.cmd_report(args)
            self.assertEqual(code, 1)
            self.assertIn("2 model tiers and 2 tasks", stderr.getvalue())

    def test_badge_builder_rejects_quick_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.csv"
            _write_results(path, [_row("r01", "Off"), _row("r02", "On")])
            with self.assertRaisesRegex(ValueError, "Quick Evaluation"):
                publish_badge.build_eval_payload(path, "owner/repo", "skill")

    def test_full_report_rejects_incomplete_full_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "full.csv"
            rows = []
            for tier in ("lite", "pro"):
                for task in ("T1", "T2"):
                    for condition in ("Off", "On"):
                        row = _row(f"{tier}-{task}-{condition}", condition, task=task, tier=tier, model=tier)
                        row["EvalMode"] = "full"
                        rows.append(row)
            _write_results(path, rows)
            args = SimpleNamespace(csv=str(path))
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = summarize_eval.cmd_report(args)
            self.assertEqual(code, 1)
            self.assertIn("3 distinct repetitions", stderr.getvalue())

    def test_badge_builder_rejects_incomplete_full_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "full.csv"
            rows = []
            for tier in ("lite", "pro"):
                for task in ("T1", "T2"):
                    for condition in ("Off", "On"):
                        row = _row(f"{tier}-{task}-{condition}", condition, task=task, tier=tier, model=tier)
                        row["EvalMode"] = "full"
                        rows.append(row)
            _write_results(path, rows)
            with self.assertRaisesRegex(ValueError, "3 distinct repetitions"):
                publish_badge.build_eval_payload(path, "owner/repo", "skill")

    def test_badge_builder_accepts_complete_full_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "full.csv"
            rows = []
            for tier in ("lite", "pro"):
                for task in ("T1", "T2"):
                    for condition in ("Off", "On"):
                        for rep in (1, 2, 3):
                            row = _row(
                                f"{tier}-{task}-{condition}-{rep}", condition,
                                task=task, tier=tier, model=tier,
                            )
                            row["EvalMode"] = "full"
                            row["Rep"] = str(rep)
                            rows.append(row)
            _write_results(path, rows)
            payload = publish_badge.build_eval_payload(path, "owner/repo", "skill")
            self.assertEqual(payload["total_tasks"], 4)

    def test_reports_include_task_definitions_from_prompts_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            quick_csv = root / "quick.csv"
            _write_results(quick_csv, [_row("r01", "Off"), _row("r02", "On")])
            (root / "prompts.json").write_text(
                json.dumps({
                    "T1": "Embed provenance into signal.png.",
                    "T2": "Strip provenance from signal.png.",
                }),
                encoding="utf-8",
            )
            quick_out = root / "quick_report.md"
            qargs = SimpleNamespace(
                csv=str(quick_csv), lint_json="", noise_threshold=5.0,
                quality_verdict="equivalent", invalid_comparison="",
                out=str(quick_out), out_json="", json=False,
            )
            self.assertEqual(summarize_eval.cmd_quick_report(qargs), 0)
            self.assertIn("- Task (T1): Embed provenance into signal.png.", quick_out.read_text(encoding="utf-8"))

            full_csv = root / "full.csv"
            rows = []
            for tier in ("lite", "pro"):
                for task in ("T1", "T2"):
                    for condition in ("Off", "On"):
                        for rep in (1, 2, 3):
                            row = _row(
                                f"{tier}-{task}-{condition}-{rep}", condition,
                                task=task, tier=tier, model=tier,
                            )
                            row["EvalMode"] = "full"
                            row["Rep"] = str(rep)
                            row["ToolCalls"] = "3"
                            rows.append(row)
            with full_csv.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            full_out = root / "report.md"
            fargs = SimpleNamespace(
                csv=str(full_csv), lint_json="", trigger_json="", prompts_json="",
                out=str(full_out), baseline="", max_token_regression=0.20,
                baseline_skill="", candidate_skill="", max_skill_growth=0.10,
                history_tsv="", tier_order="", badge_json="", publish=False,
                publish_url="", repo="", skill_name="", skill_md="",
                badge_tier="", badge_style="", badge_branch="main",
            )
            self.assertEqual(summarize_eval.cmd_report(fargs), 0)
            report_text = full_out.read_text(encoding="utf-8")
            self.assertIn("### Task Definitions", report_text)
            self.assertIn("- **T1**: Embed provenance into signal.png.", report_text)
            self.assertIn("- **T2**: Strip provenance from signal.png.", report_text)


class PreparationSafetyTests(unittest.TestCase):
    def test_existing_run_data_requires_force_and_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            template = base / "template"
            (template / "T1").mkdir(parents=True)
            (template / "T1" / "fixture.txt").write_text("fixture", encoding="utf-8")
            out_dir = base / "eval"
            argv = [
                "prepare_eval.py", "init-runs", "--mode", "quick",
                "--template", str(template), "--out-dir", str(out_dir),
                "--tasks", "T1", "--models", "selected",
            ]
            with patch.object(sys, "argv", argv):
                self.assertEqual(prepare_eval.main(), 0)
            marker = out_dir / "runs" / "r01" / "keep.txt"
            marker.write_text("keep", encoding="utf-8")
            stderr = io.StringIO()
            with patch.object(sys, "argv", argv), contextlib.redirect_stderr(stderr):
                self.assertEqual(prepare_eval.main(), 1)
            self.assertTrue(marker.is_file())
            self.assertIn("--force", stderr.getvalue())

    def test_force_replaces_managed_outputs_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            template = base / "template"
            (template / "T1").mkdir(parents=True)
            (template / "T1" / "fixture.txt").write_text("fixture", encoding="utf-8")
            out_dir = base / "eval"
            report = out_dir / "old_report.md"
            argv = [
                "prepare_eval.py", "init-runs", "--mode", "quick",
                "--template", str(template), "--out-dir", str(out_dir),
                "--tasks", "T1", "--models", "selected",
            ]
            with patch.object(sys, "argv", argv):
                self.assertEqual(prepare_eval.main(), 0)
            (out_dir / "runs" / "r01" / "old.txt").write_text("old", encoding="utf-8")
            report.write_text("preserve", encoding="utf-8")
            with patch.object(sys, "argv", argv + ["--force"]):
                self.assertEqual(prepare_eval.main(), 0)
            self.assertFalse((out_dir / "runs" / "r01" / "old.txt").exists())
            self.assertEqual(report.read_text(encoding="utf-8"), "preserve")


class VerifierGuardrailTests(unittest.TestCase):
    def test_verifier_timeout_is_recorded_as_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work_dir = root / "work"
            work_dir.mkdir()
            manifest_path = root / "manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "eval_mode": "quick",
                    "verifier_cmd": 'python -c "import time; time.sleep(2)"',
                    "runs": [{
                        "RunID": "r01", "Tier": "selected", "Condition": "Off",
                        "Task": "T1", "Rep": 1, "WorkDir": str(work_dir),
                    }],
                }),
                encoding="utf-8",
            )
            out_path = root / "results.csv"
            args = SimpleNamespace(
                manifest=str(manifest_path), brain_dir="", logs_dir="",
                verifier_cmd="", verifier_timeout=0.1, reverify=True,
                harness="auto", out=str(out_path), out_diagnostics="",
            )
            self.assertEqual(summarize_eval.cmd_collect(args), 0)
            with out_path.open("r", encoding="utf-8", newline="") as f:
                row = next(csv.DictReader(f))
            self.assertEqual(row["PassFail"], "Fail")
            self.assertIn("timed out", row["FailureReason"])


class StaticAuditTests(unittest.TestCase):
    def test_imported_internal_modules_are_not_reported_as_orphans(self):
        result = validate_skill.validate_skill(ROOT)
        orphan_warnings = [warning for warning in result["warns"] if "Orphan file" in warning]
        self.assertNotIn(
            "Orphan file not referenced in SKILL.md or references/: scripts/eval_contracts.py",
            orphan_warnings,
        )
        self.assertNotIn(
            "Orphan file not referenced in SKILL.md or references/: scripts/publish_badge.py",
            orphan_warnings,
        )


if __name__ == "__main__":
    unittest.main()
