"""Antigravity `run_workflow` script to dispatch Layer 3 A/B eval runs and record ConvIDs.

Invoke via Antigravity's `run_workflow` tool:
  run_workflow(
      ScriptPath="~/.gemini/config/skills/skill-eval/scripts/run_eval_workflow.py",
      Args={"manifest": "/abs/path/to/eval_manifest.json", "batch_size": 6},
      Description="Run isolated Layer 3 A/B evals",
  )
"""

import json
import sys
from pathlib import Path

if "agent" not in globals() or "parallel" not in globals():
    print(
        "[INFO] run_eval_workflow.py is an Antigravity `run_workflow` script. "
        "Run it via `run_workflow(ScriptPath=..., Args={'manifest': '.../eval_manifest.json'})`, "
        "not directly with plain `python`.",
        file=sys.stderr,
    )
    raise SystemExit(0)

manifest_path = Path(args["manifest"]).resolve()  # type: ignore[name-defined]
batch_size = max(1, int(args.get("batch_size", 6)))  # type: ignore[name-defined]

manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
pending = [r for r in manifest.get("runs", []) if not r.get("ConvID")]

result_schema = {
    "type": "object",
    "properties": {
        "status": {"type": "string"},
        "conversation_id": {"type": "string"},
        "summary": {"type": "string"},
    },
    "required": ["status", "summary"],
}


def _build_prompt(run_item):
    return (
        f"{run_item['ExecutorPrompt']}\n"
        "Return JSON matching the output schema; set `conversation_id` to your "
        "`ANTIGRAVITY_CONVERSATION_ID` environment variable if available (else empty string)."
    )


phase("Layer 3 Isolated A/B Runs")  # type: ignore[name-defined]
log(f"Dispatching {len(pending)} pending run(s) in batches of {batch_size}")  # type: ignore[name-defined]

completed = []
for start in range(0, len(pending), batch_size):
    chunk = pending[start : start + batch_size]
    results = await parallel(  # type: ignore[name-defined,top-level-await]
        chunk,
        lambda r: agent(  # type: ignore[name-defined]
            prompt=_build_prompt(r),
            schema=result_schema,
            model=r["Tier"],
            role=f"{r['RunID']} {r['Tier']} {r['Condition']} {r['Task']}",
        ),
    )
    for run_item, res in zip(chunk, results):
        conv_id = str(res.get("conversation_id", "")).strip()
        if conv_id:
            run_item["ConvID"] = conv_id
        completed.append({"RunID": run_item["RunID"], "status": res.get("status"), "ConvID": conv_id})
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

log(json.dumps({"dispatched": len(completed), "results": completed}, ensure_ascii=False))  # type: ignore[name-defined]
print(json.dumps({"dispatched": len(completed), "manifest": str(manifest_path)}, ensure_ascii=False))
