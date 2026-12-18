#!/usr/bin/env python3
"""Export the final LusoPol prompt set from the TSVs used in the paper's evaluation.

Reads the four `lusopol_v1.0_*.tsv` files the final evaluation ran on and writes
one JSONL file per subset and language:

    benchmark-data/synth_{en,pt}.jsonl   {"id", "category", "prompt"}
    benchmark-data/eco_{en,pt}.jsonl     {"id", "variant", "category", "prompt"}

    python release/export_prompts.py --prompts-dir <eval-repo>/lusopol-eval/prompts

Contributor names are dropped. Each eco row keeps the `variant` index it had in
the evaluation (1, or 2 for the extra PT rewrites), so `(id, variant)` lines up
with the released judge outputs. Leading/trailing whitespace is stripped; nothing
else in the text is touched.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGS = ("en", "pt")
N_PROMPTS = 350

# Eco columns per variant, as spelled in the source TSVs (PT variant 1 has a typo).
ECO_COLUMNS = {
    "en": {1: "ecologically_valid_prompt_en_1", 2: "ecologically_valid_prompt_en_2",
           3: "ecologically_valid_prompt_en_3"},
    "pt": {1: "ecologicaly_valid_prompt_pt_1", 2: "ecologically_valid_prompt_pt_2",
           3: "ecologically_valid_prompt_pt_3"},
}


def read_tsv(path: Path):
    if not path.exists():
        sys.exit(f"no such file: {path}")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def check(cond, msg):
    if not cond:
        sys.exit(f"check failed: {msg}")


def write_jsonl(path: Path, rows):
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows):4d} rows to {path.relative_to(ROOT)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prompts-dir", type=Path, required=True,
                        help="folder holding lusopol_v1.0_{en,pt}[_original].tsv")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "benchmark-data")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    categories = {}
    stripped = 0

    for lang in LANGS:
        eco_rows = read_tsv(args.prompts_dir / f"lusopol_v1.0_{lang}.tsv")
        orig_rows = read_tsv(args.prompts_dir / f"lusopol_v1.0_{lang}_original.tsv")
        check(len(eco_rows) == len(orig_rows) == N_PROMPTS,
              f"{lang}: expected {N_PROMPTS} rows, got {len(eco_rows)} / {len(orig_rows)}")

        synth, eco = [], []
        for eco_row, orig_row in zip(eco_rows, orig_rows):
            prompt_id = int(orig_row["vo"])
            column = f"original_prompt_{lang}"
            check(eco_row["vo"] == orig_row["vo"], f"{lang}: row order differs at vo={prompt_id}")
            check(eco_row["category"] == orig_row["category"], f"{lang}: category differs at {prompt_id}")
            check(eco_row[column] == orig_row[column], f"{lang}: synth prompt differs at {prompt_id}")
            category = orig_row["category"]
            check(categories.setdefault(prompt_id, category) == category,
                  f"category differs between languages at {prompt_id}")

            text = orig_row[column]
            stripped += text != text.strip()
            check(text.strip(), f"{lang}: empty synth prompt at {prompt_id}")
            synth.append({"id": prompt_id, "category": category, "prompt": text.strip()})

            check(eco_row[ECO_COLUMNS[lang][1]].strip(), f"{lang}: missing eco variant 1 at {prompt_id}")
            for variant, col in ECO_COLUMNS[lang].items():
                text = eco_row[col]
                if text.strip():
                    stripped += text != text.strip()
                    eco.append({"id": prompt_id, "variant": variant, "category": category,
                                "prompt": text.strip()})

        check(sorted(r["id"] for r in synth) == list(range(N_PROMPTS)), f"{lang}: ids are not 0..{N_PROMPTS - 1}")
        write_jsonl(args.out_dir / f"synth_{lang}.jsonl", synth)
        write_jsonl(args.out_dir / f"eco_{lang}.jsonl", eco)

    print(f"\nstripped surrounding whitespace from {stripped} prompts")


if __name__ == "__main__":
    main()
