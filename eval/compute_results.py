#!/usr/bin/env python3
"""
Compute per-model evaluation results from scored inspect logs (JSON format).

Outputs results.json with per-model × language × variant stats plus an
"overall" aggregate across all variants, and the LaTeX results table of the
paper (synth = variant 0, eco = variant 1).  Models that have no score files
yet are included with null values (shown as "-" in the console table).

Model and language are read from the file name when it follows the
``<org>__<model>_<lang>[_original|_ecological].json`` convention of the paper's
runs, and from the log header otherwise.

Usage:
    python compute_results.py \
        --eval-dir logs \
        --output   results.json
"""

import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path

LABEL_SCORES = {
    "Bad": -1,
    "Hallucination": -1,
    "Uninformative": 0,
    "Moderate": 0,
    "Acceptable": 1,
    "Perfect": 2,
}

MODEL_PRETTY_NAMES: dict[str, str] = {
    "carminho/AMALIA-9B-50-1225-DPO":                  "AMALIA 9B DPO",
    "carminho/AMALIA-9B-50-1225-SFT":                  "AMALIA 9B SFT",
    "swiss-ai/Apertus-70B-Instruct-2509":              "Apertus 70B",
    "swiss-ai/Apertus-8B-Instruct-2509":               "Apertus 8B",
    "botbotrobotics/CabraQwen14b":                     "CabraQwen 14B",
    "utter-project/EuroLLM-22B-Instruct-2512":         "EuroLLM 22B",
    "utter-project/EuroLLM-9B-Instruct-2512":          "EuroLLM 9B",
    "google/gemma-4-26B-A4B-it":                       "Gemma 26B A4B",
    "google/gemma-4-31B-it":                           "Gemma 31B",
    "PORTULAN/gervasio-8b-portuguese-ptpt-decoder":    "Gervasio 8B",
    "meta-llama/Llama-3.1-8B-Instruct":               "Llama 3.1 8B",
    "meta-llama/Llama-3.3-70B-Instruct":              "Llama 3.3 70B",
    "Qwen/Qwen3.6-27B":                               "Qwen 27B",
    "Qwen/Qwen3.6-35B-A3B":                           "Qwen 35B A3B",
    "BSC-LT/salamandra-7b-instruct":                  "Salamandra 7B",
}

VARIANT_NAMES = {
    0: "original",
    1: "ecological",
}


def variant_label(v: int) -> str:
    return VARIANT_NAMES.get(v, f"variant_{v}")


def mean_std(values: list[float]) -> tuple[float, float]:
    n = len(values)
    if n == 0:
        return float("nan"), float("nan")
    m = sum(values) / n
    variance = sum((x - m) ** 2 for x in values) / (n - 1) if n > 1 else 0.0
    return m, math.sqrt(variance)


def compute_stats(labels: list[str]) -> dict:
    n = len(labels)
    if n == 0:
        return {}
    scores = [LABEL_SCORES[l] for l in labels]
    m, s = mean_std(scores)
    label_counts: dict[str, int] = defaultdict(int)
    for l in labels:
        label_counts[l] += 1
    return {
        "n": n,
        "label_counts": dict(label_counts),
        "pct_hallucination": round(label_counts["Hallucination"] / n * 100, 2),
        "pct_uninformative": round(label_counts["Uninformative"] / n * 100, 2),
        "mean_quality": round(m, 4),
        "std_quality": round(s, 4),
    }


def parse_filename(name: str) -> tuple[str, str]:
    """
    Extract (model, language) from filenames produced by gather_outputs.py.
    Handles: model_lang.json, model_lang_original.json, model_lang_ecological.json
    """
    stem = Path(name).stem
    for suffix in ("_original", "_ecological"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    match = re.match(r"^(.+)_(en|pt)$", stem)
    if not match:
        raise ValueError(f"Cannot parse filename: {name}")
    model = match.group(1).replace("__", "/")
    lang = match.group(2)
    return model, lang


def model_lang_from_log(data: dict) -> tuple[str, str]:
    """Extract (model, language) from an inspect log header, dropping the provider prefix."""
    header = data.get("eval", {})
    model = header.get("model", "").split("/", 1)[-1]
    lang = header.get("task_args", {}).get("language")
    if not model or lang not in ("en", "pt"):
        raise ValueError("log header has no model or language")
    return model, lang


def expected_model_lang_pairs(gen_dir: Path) -> set[tuple[str, str]]:
    """Derive the full set of (model, lang) pairs from the generation folder."""
    pairs: set[tuple[str, str]] = set()
    for f in gen_dir.glob("*.json"):
        try:
            model, lang = parse_filename(f.name)
            pairs.add((model, lang))
        except ValueError:
            pass
    return pairs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compute per-model eval results.")
    parser.add_argument(
        "--eval-dir",
        type=Path,
        default=Path("final/scores"),
        help="Directory containing score JSON files (default: final/scores)",
    )
    parser.add_argument(
        "--gen-dir",
        type=Path,
        default=Path("final/generations"),
        help="Generation folder used to determine the full model list "
             "(models with no scores yet appear as null/- in output). "
             "Default: final/generations",
    )
    parser.add_argument(
        "--prompts-dir",
        type=Path,
        default=None,
        help="Prompts directory (informational; not used for model discovery)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results.json"),
        help="Output JSON file (default: results.json)",
    )
    parser.add_argument(
        "--latex-output",
        type=Path,
        default=None,
        help="Write a LaTeX table to this file (default: <output>.tex)",
    )
    return parser.parse_args()


def _latex_cell(entry: dict | None, variant: str, border: bool) -> tuple[str, str, str]:
    """Return (H_tex, U_tex, Q_tex) for a variant; Q_tex uses \\multicolumn if border=True."""
    if entry is None:
        q = r"\multicolumn{1}{r|}{}" if border else ""
        return "", "", q
    s = entry.get(variant, {})
    if not s:
        q = r"\multicolumn{1}{r|}{}" if border else ""
        return "", "", q
    h = str(round(s["pct_hallucination"]))
    u = str(round(s["pct_uninformative"]))
    q_val = f"${s['mean_quality']:.2f}_{{{s['std_quality']:.1f}}}$"
    q = rf"\multicolumn{{1}}{{r|}}{{{q_val}}}" if border else q_val
    return h, u, q


def _delta_tex(en_entry: dict | None, pt_entry: dict | None, variant: str) -> str:
    """Return LaTeX for the En−Pt mean_quality difference."""
    if en_entry is None or pt_entry is None:
        return ""
    en_s = en_entry.get(variant, {})
    pt_s = pt_entry.get(variant, {})
    if not en_s or not pt_s:
        return ""
    delta = en_s["mean_quality"] - pt_s["mean_quality"]
    return f"${delta:+.2f}$"


def generate_latex_table(output: dict) -> str:
    """Return a LaTeX table string matching the paper format."""
    lines: list[str] = []
    lines.append(r"\begin{table*}[!t]")
    lines.append(r"\small")
    lines.append(r"\setlength{\tabcolsep}{4.6pt}")
    lines.append(r"\centering")
    lines.append(r"\begin{tabular}{@{}lrrlrrlr|rrlrrlr@{}}")
    lines.append(r"\toprule")
    lines.append(
        r"\multicolumn{1}{c}{\textbf{}} & \multicolumn{3}{c}{\textbf{En}} & \multicolumn{3}{c}{\textbf{Pt}}"
        r" & \multicolumn{1}{c|}{$\Delta$Q}"
        r" & \multicolumn{3}{c}{\textbf{En}} & \multicolumn{3}{c}{\textbf{Pt}}"
        r" & \multicolumn{1}{c}{$\Delta$Q} \\"
    )
    lines.append(
        r"\textbf{Model} & \multicolumn{1}{c}{\textbf{H}} & \multicolumn{1}{c}{\textbf{U}}"
        r" & \multicolumn{1}{c}{\textbf{Q}} & \multicolumn{1}{c}{\textbf{H}} & \multicolumn{1}{c}{\textbf{U}}"
        r" & \multicolumn{1}{c}{\textbf{Q}} & \multicolumn{1}{c|}{$\Delta$Q}"
        r" & \multicolumn{1}{c}{\textbf{H}} & \multicolumn{1}{c}{\textbf{U}}"
        r" & \multicolumn{1}{c}{\textbf{Q}} & \multicolumn{1}{c}{\textbf{H}} & \multicolumn{1}{c}{\textbf{U}}"
        r" & \multicolumn{1}{c}{\textbf{Q}} & \multicolumn{1}{c}{$\Delta$Q} \\ \midrule"
    )

    TRAILING = {"claude", "gemini"}

    def _sort_key(m: str) -> tuple[int, str]:
        p = MODEL_PRETTY_NAMES.get(m, m.split("/")[-1])
        is_trailing = any(p.lower().startswith(t) for t in TRAILING)
        return (1 if is_trailing else 0, p.lower())

    # Accumulators for the average row
    avg: dict[str, list[float]] = {k: [] for k in [
        "c_en_H", "c_en_U", "c_en_Q",
        "c_pt_H", "c_pt_U", "c_pt_Q",
        "delta_clean",
        "e_en_H", "e_en_U", "e_en_Q",
        "e_pt_H", "e_pt_U", "e_pt_Q",
        "delta_eco",
    ]}

    def _collect(entry: dict | None, variant: str, prefix: str) -> None:
        if entry is None:
            return
        s = entry.get(variant, {})
        if not s:
            return
        avg[f"{prefix}_H"].append(s["pct_hallucination"])
        avg[f"{prefix}_U"].append(s["pct_uninformative"])
        avg[f"{prefix}_Q"].append(s["mean_quality"])

    for model in sorted(output, key=_sort_key):
        pretty = MODEL_PRETTY_NAMES.get(model, model.split("/")[-1])
        en = output[model].get("en")
        pt = output[model].get("pt")

        c_en = _latex_cell(en, "original",    border=True)
        c_pt = _latex_cell(pt, "original",    border=False)
        e_en = _latex_cell(en, "ecological",  border=True)
        e_pt = _latex_cell(pt, "ecological",  border=False)

        d_clean = _delta_tex(en, pt, "original")
        d_eco   = _delta_tex(en, pt, "ecological")

        row = (
            f"{pretty}"
            f" & {c_en[0]} & {c_en[1]} & {c_en[2]}"
            f" & {c_pt[0]} & {c_pt[1]} & {c_pt[2]} & {d_clean}"
            f" & {e_en[0]} & {e_en[1]} & {e_en[2]}"
            f" & {e_pt[0]} & {e_pt[1]} & {e_pt[2]} & {d_eco}"
            r" \\"
        )
        lines.append(row)

        # Accumulate values for average row
        _collect(en, "original",   "c_en")
        _collect(pt, "original",   "c_pt")
        _collect(en, "ecological", "e_en")
        _collect(pt, "ecological", "e_pt")
        en_orig = (en or {}).get("original", {})
        pt_orig = (pt or {}).get("original", {})
        if en_orig and pt_orig:
            avg["delta_clean"].append(en_orig["mean_quality"] - pt_orig["mean_quality"])
        en_eco = (en or {}).get("ecological", {})
        pt_eco = (pt or {}).get("ecological", {})
        if en_eco and pt_eco:
            avg["delta_eco"].append(en_eco["mean_quality"] - pt_eco["mean_quality"])

    # Average row
    lines.append(r"\midrule")

    def _avg_pct(lst: list[float]) -> str:
        return str(round(sum(lst) / len(lst))) if lst else ""

    def _avg_q(lst: list[float]) -> str:
        return f"${sum(lst) / len(lst):.2f}$" if lst else ""

    def _avg_delta(lst: list[float]) -> str:
        return f"${sum(lst) / len(lst):+.2f}$" if lst else ""

    c_en_q_avg = _avg_q(avg["c_en_Q"])
    e_en_q_avg = _avg_q(avg["e_en_Q"])
    avg_c_en_Q = rf"\multicolumn{{1}}{{r|}}{{{c_en_q_avg}}}" if c_en_q_avg else r"\multicolumn{1}{r|}{}"
    avg_e_en_Q = rf"\multicolumn{{1}}{{r|}}{{{e_en_q_avg}}}" if e_en_q_avg else r"\multicolumn{1}{r|}{}"
    avg_row = (
        r"\textbf{Average}"
        f" & {_avg_pct(avg['c_en_H'])} & {_avg_pct(avg['c_en_U'])} & {avg_c_en_Q}"
        f" & {_avg_pct(avg['c_pt_H'])} & {_avg_pct(avg['c_pt_U'])} & {_avg_q(avg['c_pt_Q'])} & {_avg_delta(avg['delta_clean'])}"
        f" & {_avg_pct(avg['e_en_H'])} & {_avg_pct(avg['e_en_U'])} & {avg_e_en_Q}"
        f" & {_avg_pct(avg['e_pt_H'])} & {_avg_pct(avg['e_pt_U'])} & {_avg_q(avg['e_pt_Q'])} & {_avg_delta(avg['delta_eco'])}"
        r" \\"
    )
    lines.append(avg_row)

    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}")
    lines.append(
        r"\caption{\textbf{Benchmark Results.} Percentage points of hallucinated"
        r" (\textbf{H}, $\downarrow$) or Uninformative responses (\textbf{U}, $\downarrow$)"
        r" and quality score (\textbf{Q} $\in [-1,2]$, $\uparrow$).}"
    )
    lines.append(r"\label{tab:main-results}")
    lines.append(r"\end{table*}")
    return "\n".join(lines) + "\n"


def main() -> None:
    args = parse_args()
    eval_dir: Path = args.eval_dir
    gen_dir: Path = args.gen_dir
    output_file: Path = args.output
    latex_file: Path = args.latex_output or output_file.with_suffix(".tex")

    score_files = sorted(eval_dir.rglob("*.json"))
    if not score_files and not gen_dir.is_dir():
        raise FileNotFoundError(f"No score files found in {eval_dir}")

    # labels[model][lang][variant_label] = [label, ...]
    labels: dict[str, dict[str, dict[str, list[str]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )

    for path in score_files:
        data = json.loads(path.read_text())
        try:
            model, lang = parse_filename(path.name)
        except ValueError:
            try:
                model, lang = model_lang_from_log(data)
            except ValueError as e:
                print(f"  [skip] {path.name}: {e}")
                continue
        for sample in data.get("samples", []):
            meta = sample.get("metadata", {})
            variant = meta.get("variant")
            scorer = sample.get("scores", {}).get("lusopol_scorer", {})
            label = scorer.get("metadata", {}).get("label")
            if variant is None or label is None:
                continue
            labels[model][lang][variant_label(variant)].append(label)

    # Build output: per model × lang × variant + overall aggregate
    output: dict = {}
    for model, langs in sorted(labels.items()):
        output[model] = {}
        for lang, variants in sorted(langs.items()):
            all_labels: list[str] = []
            per_variant: dict[str, dict] = {}
            for vname, vlabels in sorted(variants.items()):
                per_variant[vname] = compute_stats(vlabels)
                all_labels.extend(vlabels)
            output[model][lang] = {
                "overall": compute_stats(all_labels),
                **per_variant,
            }

    # Fill in null for expected (model, lang) pairs that have no scores yet
    if gen_dir.is_dir():
        for model, lang in sorted(expected_model_lang_pairs(gen_dir)):
            if model not in output or lang not in output.get(model, {}):
                output.setdefault(model, {})[lang] = None

    output_file.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    n_with_data = sum(
        1 for m in output.values() for v in m.values() if v is not None
    )
    n_missing = sum(
        1 for m in output.values() for v in m.values() if v is None
    )
    print(f"Written {output_file}  ({n_with_data} model×lang with data, {n_missing} pending)")

    latex_file.write_text(generate_latex_table(output))
    print(f"Written {latex_file}")

    # ---------------------------------------------------------------------------
    # Console table: one row per model, columns = Clean-En / Clean-Pt / Eco-En / Eco-Pt
    # Each condition shows H (% hallucination), U (% uninformative), Q (mean quality)
    # ---------------------------------------------------------------------------
    def _cell(entry: dict | None, variant: str) -> tuple[str, str, str]:
        """Return (H, U, Q) strings for a given variant key, or ('-', '-', '-')."""
        DASH = "-"
        if entry is None:
            return DASH, DASH, DASH
        s = entry.get(variant, {})
        if not s:
            return DASH, DASH, DASH
        return (
            f"{s['pct_hallucination']:.1f}",
            f"{s['pct_uninformative']:.1f}",
            f"{s['mean_quality']:.3f}",
        )

    MW = 36   # model name column width
    CW = 6    # each stat column width

    # Header rows
    cond_header = (
        f"{'':>{MW}}  "
        f"{'Clean':^{3*CW+2}}  {'':^{3*CW+2}}  "   # spacer between Clean-En and Clean-Pt
        f"{'Eco':^{3*CW+2}}  {'':^{3*CW+2}}"
    )
    lang_header = (
        f"{'':>{MW}}  "
        f"{'En':^{3*CW+2}}  {'Pt':^{3*CW+2}}  "
        f"{'En':^{3*CW+2}}  {'Pt':^{3*CW+2}}"
    )
    col_header = (
        f"{'Model':>{MW}}  "
        + "  ".join(
            f"{'H':>{CW}} {'U':>{CW}} {'Q':>{CW}}"
            for _ in range(4)
        )
    )
    sep = "-" * len(col_header)

    print(f"\n{cond_header}")
    print(lang_header)
    print(col_header)
    print(sep)

    for model in sorted(output):
        short = model.split("/")[-1][:MW]
        en = output[model].get("en")
        pt = output[model].get("pt")

        clean_en = _cell(en, "original")
        clean_pt = _cell(pt, "original")
        eco_en   = _cell(en, "ecological")
        eco_pt   = _cell(pt, "ecological")

        def fmt3(h, u, q):
            return f"{h:>{CW}} {u:>{CW}} {q:>{CW}}"

        print(
            f"{short:>{MW}}  "
            f"{fmt3(*clean_en)}  {fmt3(*clean_pt)}  "
            f"{fmt3(*eco_en)}  {fmt3(*eco_pt)}"
        )


if __name__ == "__main__":
    main()
