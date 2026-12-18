# Lusopol eval

An [Inspect AI](https://inspect.aisi.org.uk/) task that runs a model on the Lusopol prompts and scores
each answer with an LLM judge, following the [annotation guidelines](lusopol_annotation_guidelines.txt).
Prompts are loaded from [`amalia-llm/lusopol`](https://huggingface.co/datasets/amalia-llm/lusopol).

| file | |
| --- | --- |
| `lusopol.py` | task, judge scorer and metrics |
| `prompts.py` | judge prompt (English and Portuguese demonstrations), rubric, labels, parsing regexes |
| `compute_results.py` | per-model results and the paper's results table, from scored logs |
| `system-prompts/` | system prompts used for AMALIA, EuroLLM and Gemma 4 in the paper |

## Setup

```bash
cd eval
uv sync                # add --extra vllm to serve models locally with vLLM
```

## Running

One language per run. `subset` is `synth`, `eco` or `all` (default).

```bash
uv run inspect eval lusopol.py \
    --model vllm/utter-project/EuroLLM-9B-Instruct-2512 \
    -T language=pt \
    -T scorer_model=vllm/Qwen/Qwen3.5-122B-A10B \
    --log-format json --log-dir logs/pt
```

Without `scorer_model`, the judge is the model bound to Inspect's `grader` role.

Each sample's id is `{id}_v{variant}`, where variant 0 is synth and 1 (or 2 for the extra Portuguese
rewrites) is eco. The id, category, subset, variant and language are stored in the sample metadata.

### Judging separately

The paper generated all answers first and judged them afterwards, so that the model and the judge
never had to be served at the same time:

```bash
uv run inspect eval lusopol.py --model <model> -T language=pt --no-score --log-format json --log-dir logs/pt
uv run inspect score logs/pt/<log>.json --scorer lusopol.py@lusopol_scorer \
    -S judge_model=<judge> -S language=pt <judge settings, as -S key=value> --output-file scores/<model>_pt.json
```

## Paper setup

- **Judge:** `Qwen/Qwen3.5-122B-A10B`, served with vLLM (`max_model_len` 32768, reasoning parser
  `qwen3`), with temperature 1.0, top-p 0.95, top-k 20, min-p 0, presence penalty 1.5, repetition
  penalty 1.0 and thinking enabled. As task arguments:

  ```
  -T judge_temperature=1.0 -T judge_top_p=0.95 -T judge_top_k=20 -T judge_min_p=0.0 \
  -T judge_presence_penalty=1.5 -T judge_repetition_penalty=1.0 -T judge_enable_thinking=true
  ```

  With `inspect score`, pass the same settings without the `judge_` prefix (`-S temperature=1.0`, …).
- **Models:** seed 42. Each model's sampling settings and system prompt are listed in the
  `judgments` section of the dataset card.

## Results

```bash
uv run python compute_results.py --eval-dir scores --output results.json
```

This writes `results.json` with label counts, hallucination and uninformative rates, and the mean
quality score Q per model, language and variant. It also writes `results.tex`, the paper's results
table. Q maps labels to Bad −1, Hallucination −1, Uninformative 0, Moderate 0, Acceptable 1 and
Perfect 2. Responses the judge could not label are left out. The table reports synth (variant 0)
and eco (variant 1); the extra Portuguese rewrites (variant 2) appear in `results.json` only.

The `quality_level` metric that Inspect prints at the end of a run uses the same mapping, but counts
unlabelled responses as 0.
