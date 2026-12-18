#!/usr/bin/env python3
"""Assemble the Hugging Face release of LusoPol into a staging folder.

    uv run --no-project --with pyarrow python release/build_hf_dataset.py \\
        --scores-dir <eval-repo>/final/scores --out <staging-dir>

Writes one parquet file per config and language, matching the layout of the
Hugging Face repo (whose README.md is the dataset card, maintained there):

    synth/{en,pt}.parquet         synthetic prompts             (benchmark-data/synth_*.jsonl)
    eco/{en,pt}.parquet           ecologically valid prompts    (benchmark-data/eco_*.jsonl)
    preferences/{en,pt}.parquet   LLM-judge preference pairs    (preference-data/preferences_*.jsonl)
    judgments/{en,pt}.parquet     model responses + judge scores (inspect score logs)

Every judged prompt is checked against the released prompt text for its
(lang, id, variant), and each model must cover every prompt exactly once.
"""

import argparse
import collections
import json
import re
import shutil
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("en", "pt")
RUBRIC = [f"R{i}" for i in range(1, 9)]
LABELS = {"Bad", "Moderate", "Acceptable", "Perfect", "Hallucination", "Uninformative"}
NO_EXPLANATION = "No explanation provided"

# Score files are named <model>_<lang>[_original|_ecological].json; API models have no org prefix.
FNAME_RE = re.compile(r"^(?P<model>.+)_(?P<lang>en|pt)(?:_(?:ecological|original))?\.json$")
API_MODELS = {
    "claude-sonnet-4.6": "anthropic/claude-sonnet-4.6",
    "gemini-3.1-pro-preview": "google/gemini-3.1-pro-preview",
}

JUDGMENT_SCHEMA = pa.schema([
    ("model", pa.string()),
    ("subset", pa.string()),
    ("id", pa.int64()),
    ("variant", pa.int64()),
    ("category", pa.string()),
    ("prompt", pa.string()),
    ("response", pa.string()),
    ("reasoning", pa.string()),
    ("label", pa.string()),
    *[(r, pa.int64()) for r in RUBRIC],
    ("judge_explanation", pa.string()),
    ("judge_output", pa.string()),
])


def check(cond, msg):
    if not cond:
        sys.exit(f"check failed: {msg}")


def read_jsonl(path: Path):
    if not path.exists():
        sys.exit(f"no such file: {path}")
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def write_parquet(rows, path: Path, schema=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, path, compression="zstd")
    print(f"wrote {len(rows):6d} rows to {path}")


def model_id(stem: str) -> str:
    return API_MODELS.get(stem, stem.replace("__", "/"))


def reasoning_text(part):
    """Readable reasoning from an API reasoning part, or None."""
    # Gemini returns `reasoning` encrypted (redacted="True", a string) and the readable text as `summary`.
    if part.get("summary"):
        return part["summary"]
    if str(part.get("redacted")).lower() == "true":
        return None
    return part.get("reasoning")


def split_output(output):
    """Return (response, reasoning). The judge only ever saw the response text."""
    choices = output.get("choices") or [{}]
    content = choices[0].get("message", {}).get("content", "")
    if isinstance(content, str):
        return content, None
    text = "".join(p.get("text", "") for p in content if p.get("type") == "text")
    thoughts = [reasoning_text(p) for p in content if p.get("type") == "reasoning"]
    return text, "\n\n".join(t for t in thoughts if t) or None


def load_judgments(scores_dir: Path, prompts):
    rows = {lang: [] for lang in LANGS}
    generation = {}
    for path in sorted(scores_dir.glob("*.json")):
        match = FNAME_RE.match(path.name)
        check(match, f"unrecognised score file name: {path.name}")
        model, lang = model_id(match["model"]), match["lang"]
        log = json.loads(path.read_text(encoding="utf-8"))
        check(log.get("status") == "success", f"{path.name}: status is {log.get('status')}")
        generation.setdefault(model, log["plan"]["config"])

        for sample in log["samples"]:
            meta = sample["metadata"]
            check(meta["language"] == lang, f"{path.name}: sample language {meta['language']}")
            key = (int(meta["vo"]), int(meta["variant"]))
            prompt = prompts[lang].get(key)
            check(prompt is not None, f"{path.name}: no released prompt for id/variant {key}")
            check(sample["input"].strip() == prompt["prompt"],
                  f"{path.name}: judged prompt differs from released text at {key}")

            score = sample["scores"]["lusopol_scorer"]
            judge = score.get("metadata", {})
            label = judge.get("label")
            check(label is None or label in LABELS, f"{path.name}: unknown label {label!r}")
            rubric = {r: judge.get(r) for r in RUBRIC}
            check(all(v in (0, 1, None) for v in rubric.values()), f"{path.name}: rubric values {rubric}")
            explanation = score.get("explanation")
            response, reasoning = split_output(sample["output"])

            rows[lang].append({
                "model": model,
                "subset": "synth" if key[1] == 0 else "eco",
                "id": key[0],
                "variant": key[1],
                "category": prompt["category"],
                "prompt": prompt["prompt"],
                "response": response,
                "reasoning": reasoning,
                "label": label,
                **rubric,
                "judge_explanation": None if explanation in (None, "", NO_EXPLANATION) else explanation,
                "judge_output": judge.get("completion"),
            })
    return rows, generation


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scores-dir", type=Path, required=True,
                        help="the final inspect score logs (final/scores in the eval repo)")
    parser.add_argument("--benchmark-dir", type=Path, default=ROOT / "benchmark-data")
    parser.add_argument("--preferences-dir", type=Path, default=ROOT / "preference-data")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)

    # Prompts, keyed by (id, variant) with variant 0 = synth.
    prompts = {}
    for lang in LANGS:
        synth = read_jsonl(args.benchmark_dir / f"synth_{lang}.jsonl")
        eco = read_jsonl(args.benchmark_dir / f"eco_{lang}.jsonl")
        write_parquet(synth, args.out / "synth" / f"{lang}.parquet")
        write_parquet(eco, args.out / "eco" / f"{lang}.parquet")
        prompts[lang] = {(r["id"], 0): r for r in synth} | {(r["id"], r["variant"]): r for r in eco}

    for lang in LANGS:
        prefs = read_jsonl(args.preferences_dir / f"preferences_{lang}.jsonl")
        write_parquet(prefs, args.out / "preferences" / f"{lang}.parquet")

    judgments, generation = load_judgments(args.scores_dir, prompts)
    for lang in LANGS:
        rows = sorted(judgments[lang], key=lambda r: (r["model"], r["id"], r["variant"]))
        seen = collections.Counter((r["model"], r["id"], r["variant"]) for r in rows)
        dupes = [k for k, n in seen.items() if n > 1]
        check(not dupes, f"{lang}: duplicate judgments, e.g. {dupes[:3]}")
        for model in sorted({r["model"] for r in rows}):
            covered = {(i, v) for m, i, v in seen if m == model}
            check(covered == set(prompts[lang]), f"{lang}: {model} covers {len(covered)}/{len(prompts[lang])} prompts")
        write_parquet(rows, args.out / "judgments" / f"{lang}.parquet", schema=JUDGMENT_SCHEMA)

    print("\njudgments without a judge label:")
    for lang in LANGS:
        missing = collections.Counter(r["model"] for r in judgments[lang] if r["label"] is None)
        for model, n in sorted(missing.items()):
            print(f"  {lang}  {model:50s} {n}")

    print("\ngeneration settings per model:")
    keys = ("temperature", "top_p", "top_k", "max_tokens", "seed", "system_message", "extra_body")
    for model in sorted(generation):
        config = generation[model]
        print(f"  {model}: " + json.dumps({k: config[k] for k in keys if k in config}, ensure_ascii=False))


if __name__ == "__main__":
    main()
