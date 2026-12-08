# skill-eval

**English** | [繁體中文](./README.zh-TW.md)

Built for testing your own workflow skills: after writing or editing a skill, run the same task with the skill off and on to compare task success, token usage, and execution time, giving you concrete metrics to guide further agent refinements.

![The same model runs one task with the skill off and on to compare task success, token usage, and time.](./assets/concept_eval.jpg)

## Install with your agent

> Please install <https://github.com/ethanchen-ai/skill-eval> and tell me how to use it.

Agents should install the repository root and confirm that the [skill-eval instructions](./SKILL.md) are discoverable. Evaluation requires Python 3.8+.

## Use

> Evaluate `/path/to/skill` using `<input_file>`, task: `<task>`.

Provide the input data and task prompt when requesting an evaluation (`skill-eval` only runs the benchmark and calculates scores). Acceptance criteria are optional upfront — if you omit them, the agent will propose concrete pass/fail criteria for your confirmation before running.

Quick uses the same model. In the [synthetic sample report](./docs/quick-start.md#sample-report), both runs pass and token usage falls from 1,100 to 1,000 with the skill on, a 9.1% reduction for that task. Ask for a **Full evaluation** to test skill selection, compare results across tasks and models, and generate a [README badge](./references/badges.md) (only completed Full evaluations qualify for a badge). [See cross-model benchmark results](./docs/benchmark-example.md).

## Modes

| Mode | Best for | What you provide | Output | README Badge |
| :--- | :--- | :--- | :--- | :---: |
| **Quick (default)** | Checking a new or edited skill on 1 task | 1 task prompt & input files (optional pass criteria) | `0–2` score + Off/On token & pass comparison ([sample report](./docs/quick-start.md#sample-report)) | No |
| **Full** | Cross-task, trigger-routing & cross-model benchmarking | Trigger set (`triggers.json`), multi-task inputs & verifiers | `0–10` score, grade & evidence level ([benchmark results](./docs/benchmark-example.md)) | Yes ([badges](./references/badges.md)) |

[Run an evaluation manually](./docs/quick-start.md#evaluate-a-skill-with-real-sessions) · [MIT License](./LICENSE)
