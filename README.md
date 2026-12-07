# skill-eval

**English** | [繁體中文](./README.zh-TW.md)

After writing or editing a skill, give the agent the same task with the skill off and on. For example, ask it to sort a list and remove duplicates. Check both outputs and compare how many tokens each run used.

![The same model runs one task with the skill off and on to compare task success, token usage, and time.](./assets/concept_eval.jpg)

## Install with your agent

> Please install <https://github.com/ethanchen-ai/skill-eval> and tell me how to use it.

Agents should install the repository root and confirm that the [skill-eval instructions](./SKILL.md) are discoverable. Evaluation requires Python 3.8+.

## Use

> Evaluate `/path/to/skill` using `<input_file>`, task: `<task>`, pass if `<criteria>`.

Provide the task prompt, input data, and acceptance criteria when requesting an evaluation (`skill-eval` only runs the benchmark and calculates scores).

Quick uses the same model. In the [synthetic sample report](./docs/quick-start.md#sample-report), both runs pass and token usage falls from 1,100 to 1,000 with the skill on, a 9.1% reduction for that task. Ask for a **Full evaluation** to test skill selection, compare results across tasks and models, and generate a [README badge](./references/badges.md) (only completed Full evaluations qualify for a badge). [See cross-model benchmark results](./docs/benchmark-example.md).

[Run an evaluation manually](./docs/quick-start.md#evaluate-a-skill-with-real-sessions) · [MIT License](./LICENSE)
