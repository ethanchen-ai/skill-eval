# Real Example: [`figure-provenance`](https://github.com/ethanchen-ai/figure-provenance) on Gemini (24 Local Runs)

Tested locally on **Gemini** via Antigravity (`2` models × `2` tasks × `Off/On` × `3` trials = `24` runs):

- **Models**: `flash_lite` (lightweight) vs. `pro` (frontier)
- **Task definitions**:
  - `T1` (**Stamp**): Embed reproducible provenance metadata (source script, inputs, commit) into a generated figure.
  - `T2` (**Strip**): Losslessly strip local provenance metadata from a figure before publication without degrading the image (e.g., avoiding lossy JPEG re-save).

> **Score**: **10.0 / 10.0** (Grade **A**) · **Payback**: `SKILL.md` costs `~1,011 tokens`, saving a median of **18,840 tokens/run** (**18.6x payback**)

### Off vs. On Summary

| Model | Task | Pass Rate | Tokens / Success (ETPS) | Output Tokens | Time |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `flash_lite` | T1 | 0% → 100% | Unlocked (`Inf (0 pass)` → `20,569`) | -65.7% | -52.9% |
| `flash_lite` | T2 | 33% → 100% | -70.9% (`73,952` → `21,497`) | -31.0% | -12.5% |
| `pro` | T1 | 100% → 100% | -49.5% (`88,753` → `44,811`) | -70.6% | -68.2% |
| `pro` | T2 | 100% → 100% | -23.7% (`90,150` → `68,747`) | -63.7% | -55.4% |

### Model Downgrade Savings (`Frontier Off -> Lightweight On`)

| Comparison | Pass Rate | Speedup | Tokens / Success (ETPS) | Output Tokens |
| :--- | :---: | :---: | :---: | :---: |
| `pro` Off → `flash_lite` On (T1) | 100% → 100% | **19.6x faster** | **-76.8%** | **-97.6%** |
| `pro` Off → `flash_lite` On (T2) | 100% → 100% | **22.4x faster** | **-76.2%** | **-98.4%** |
