"""Replay saved sample outputs and synthetic logs through the Quick CLI."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

EXAMPLE = Path(__file__).resolve().parent
ROOT = EXAMPLE.parents[1]


def run(script, *args):
    subprocess.run([sys.executable, str(ROOT / "scripts" / script), *map(str, args)], check=True)


def main():
    skill = EXAMPLE / "sort-lines"
    with TemporaryDirectory(prefix="skill-eval-quick-") as temp:
        out = Path(temp)
        lint = out / "lint.json"
        manifest = out / "eval_manifest.json"
        csv = out / "quick_results.csv"

        run("validate_skill.py", skill, "--out", lint)
        run(
            "prepare_eval.py", "init-runs", "--mode", "quick",
            "--template", EXAMPLE / "template", "--prompts-json", EXAMPLE / "prompts.json",
            "--skill-dir", skill, "--out-dir", out, "--models", "selected", "--tasks", "T1",
            "--verifier-cmd", "python verify.py",
        )

        data = json.loads(manifest.read_text(encoding="utf-8"))
        for item in data["runs"]:
            log = f"{item['Condition'].lower()}.json"
            item["LogPath"] = str(EXAMPLE / "logs" / log)
            (Path(item["WorkDir"]) / "result.txt").write_text("apple\nbanana\n", encoding="utf-8")
        manifest.write_text(json.dumps(data, indent=2), encoding="utf-8")

        run("summarize_eval.py", "collect", "--manifest", manifest, "--harness", "gemini-cli", "--reverify", "--out", csv)
        run("summarize_eval.py", "quick-report", "--csv", csv, "--lint-json", lint)


if __name__ == "__main__":
    main()
