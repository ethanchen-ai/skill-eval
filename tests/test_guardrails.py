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

    def test_missing_codex_model_suggests_same_session_rollout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quick.csv"
            on = _row("r02", "On", model="")
            on["Harness"] = "codex"
            _write_results(path, [_row("r01", "Off"), on])
            code, error = self._run_quick_report(path)
            self.assertEqual(code, 1)
            self.assertIn("ActualModel", error)
            self.assertIn("rollout", error)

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


class CollectorAndIsolationTests(unittest.TestCase):
    def test_codex_exec_json_log_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = root / "codex_exec.jsonl"
            events = [
                {"type": "thread.started", "thread_id": "t-123"},
                {"type": "turn.started"},
                {"type": "item.completed", "item": {"id": "item_0", "type": "command_execution", "command": "python -V"}},
                {"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": "done"}},
                {"type": "turn.completed", "usage": {"input_tokens": 1200, "cached_input_tokens": 800, "output_tokens": 50}},
            ]
            log_path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
            metrics = summarize_eval.parse_transcript(conv_id="t-123", brain_dir=root, harness="auto", log_path=str(log_path))
            self.assertEqual(metrics["Harness"], "codex")
            self.assertEqual(metrics["UncachedInputTokens"], 400)
            self.assertEqual(metrics["CacheReadTokens"], 800)
            self.assertEqual(metrics["OutputTokens"], 50)
            self.assertEqual(metrics["TotalUncachedPlusOutput"], 450)
            self.assertEqual(metrics["Turns"], 1)
            self.assertEqual(metrics["ToolCalls"], 1)

    def test_off_isolation_leak_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_log = root / "clean_off.jsonl"
            clean_events = [
                {"type": "SYSTEM_MESSAGE", "content": "Do not load C:/skills/figure-provenance/SKILL.md"},
                {"type": "PLANNER_RESPONSE", "model": "m", "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 10,
                 "tool_calls": [{"name": "run_command", "args": {"CommandLine": "python -c 'print(1)'"}}]},
                {"type": "PLANNER_RESPONSE", "model": "m", "input_tokens": 50, "cache_read_tokens": 50, "output_tokens": 5,
                 "tool_calls": [{"name": "send_message", "args": {"Message": "Done without figure-provenance"}}]},
            ]
            clean_log.write_text("\n".join(json.dumps(e) for e in clean_events) + "\n", encoding="utf-8")

            leaky_log = root / "leaky_off.jsonl"
            leaky_events = [
                {"type": "PLANNER_RESPONSE", "model": "m", "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 10,
                 "tool_calls": [{"name": "read_file", "args": {"Path": "C:/skills/figure-provenance/SKILL.md"}}]},
            ]
            leaky_log.write_text("\n".join(json.dumps(e) for e in leaky_events) + "\n", encoding="utf-8")

            child_id = "4802928d-1738-468f-8b36-c3d3d5835d5d"
            child_log = root / child_id / ".system_generated" / "logs" / "transcript.jsonl"
            child_log.parent.mkdir(parents=True)
            child_log.write_bytes(leaky_log.read_bytes())
            parent_log = root / "parent.jsonl"
            child_event = {"type": "GENERIC", "content": "Subagent started " + json.dumps({"conversationId": child_id})}
            parent_log.write_text("\n".join(map(json.dumps, [*clean_events, child_event])), encoding="utf-8")

            gemini_log = root / "gemini.json"
            target = "C:/skills/figure-provenance/SKILL.md"
            gemini_log.write_text(json.dumps({"messages": [{
                "type": "gemini", "toolCalls": [{"name": "read_file", "args": {"file_path": target}}],
            }]}), encoding="utf-8")
            gemini_clean = root / "gemini_clean.json"
            gemini_clean.write_text(json.dumps({"messages": [
                {"type": "user", "content": target},
                {"type": "gemini", "toolCalls": [{"name": "read_file", "args": {"file_path": "task.txt"},
                                                  "result": target}]},
            ]}, indent=2), encoding="utf-8")

            work_dir = root / "work"
            work_dir.mkdir()
            manifest_path = root / "manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "eval_mode": "quick",
                    "skill_name": "figure-provenance",
                    "runs": [
                        {"RunID": "r01", "Tier": "selected", "Condition": "Off", "Task": "T1", "Rep": 1,
                         "WorkDir": str(work_dir), "PassFail": "Pass", "LogPath": str(clean_log)},
                        {"RunID": "r02", "Tier": "selected", "Condition": "Off", "Task": "T1", "Rep": 1,
                         "WorkDir": str(work_dir), "PassFail": "Pass", "LogPath": str(leaky_log)},
                        {"RunID": "r03", "Tier": "selected", "Condition": "Off", "Task": "T1", "Rep": 1,
                         "WorkDir": str(work_dir), "PassFail": "Pass", "LogPath": str(parent_log)},
                        {"RunID": "r04", "Tier": "selected", "Condition": "Off", "Task": "T1", "Rep": 1,
                         "WorkDir": str(work_dir), "PassFail": "Pass", "LogPath": str(gemini_log)},
                        {"RunID": "r05", "Tier": "selected", "Condition": "Off", "Task": "T1", "Rep": 1,
                         "WorkDir": str(work_dir), "PassFail": "Pass", "LogPath": str(gemini_clean)},
                    ],
                }),
                encoding="utf-8",
            )
            out_csv = root / "results.csv"
            out_diag = root / "diag.json"
            args = SimpleNamespace(
                manifest=str(manifest_path), brain_dir=str(root), logs_dir="",
                verifier_cmd="", verifier_timeout=10.0, reverify=False,
                harness="auto", out=str(out_csv), out_diagnostics=str(out_diag),
            )
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = summarize_eval.cmd_collect(args)
            self.assertEqual(code, 0)
            self.assertNotIn("r01", stderr.getvalue())
            self.assertIn("Potential Off isolation leak in r02", stderr.getvalue())
            diag = json.loads(out_diag.read_text(encoding="utf-8"))
            self.assertEqual(diag["isolation_leaks"], [
                {"run_id": run_id, "matches": ["figure-provenance/skill.md"]}
                for run_id in ("r02", "r03", "r04")
            ])
            with out_csv.open(encoding="utf-8", newline="") as f:
                rows = {row["RunID"]: row for row in csv.DictReader(f)}
            self.assertEqual(rows["r03"]["SubagentCount"], "1")
            self.assertEqual(rows["r03"]["ToolCalls"], "3")


if __name__ == "__main__":
    unittest.main()
