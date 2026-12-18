"""Parse the main results table (LaTeX) into a tidy pandas DataFrame."""
import re
from pathlib import Path

import pandas as pd

TABLE_PATH = Path(__file__).parent / "data" / "main_table.tex"

# Blocks of the table separated by \addlinespace (see the table caption).
GROUPS = ["EU-targeted", "Open-weight", "Commercial"]

# Column offset of each prompt set; each block is H, U, Q (En), H, U, Q (Pt), dQ.
SETS = {"Synth": 1, "Eco": 8}

_MULTICOLUMN = re.compile(r"\\multicolumn\{\d+\}\{[^}]*\}")
_SUBSCRIPT = re.compile(r"_\{([^}]*)\}")
_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _clean_name(cell: str) -> str:
    name = re.sub(r"\\textsubscript\{([^}]*)\}", r" \1", cell)
    return re.sub(r"\s+", " ", name).strip()


def _number(cell: str) -> float:
    cell = _SUBSCRIPT.sub("", _MULTICOLUMN.sub("", cell))
    return float(_NUMBER.search(cell).group())


def _subscript(cell: str) -> float:
    match = _SUBSCRIPT.search(cell)
    return float(match.group(1)) if match else float("nan")


def _body_lines(text: str):
    """Yield data lines between the header's \\midrule and the \\bottomrule."""
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if r"\midrule" in l and "&" in l)
    for line in lines[start + 1 :]:
        line = line.strip()
        if line.startswith(r"\bottomrule"):
            return
        yield line


def load_models(path: Path = TABLE_PATH) -> pd.DataFrame:
    """One row per (model, prompt set). The final 'Average' row is excluded.

    Columns: model, group, set, h_en, u_en, q_en, q_en_sub, h_pt, u_pt, q_pt,
    q_pt_sub, dq. The ``_sub`` columns hold the small subscript next to each Q.
    """
    rows, group = [], 0
    for line in _body_lines(path.read_text()):
        if not line or line.startswith("%"):
            continue
        if line.startswith(r"\midrule"):
            break  # what follows is the Average row
        end_of_group = r"\addlinespace" in line
        line = line.replace(r"\addlinespace", "").replace(r"\\", "")
        cells = [c.strip() for c in line.split("&")]
        if len(cells) != 15:
            raise ValueError(f"Expected 15 cells, got {len(cells)}: {line[:60]}")
        for set_name, o in SETS.items():
            q_en, q_pt, dq = _number(cells[o + 2]), _number(cells[o + 5]), _number(cells[o + 6])
            if abs((q_en - q_pt) - dq) > 0.0151:  # three 2-decimal roundings
                raise ValueError(f"dQ mismatch for {cells[0]} ({set_name}): {q_en} - {q_pt} != {dq}")
            rows.append(
                dict(
                    model=_clean_name(cells[0]),
                    group=GROUPS[group],
                    set=set_name,
                    h_en=_number(cells[o]),
                    u_en=_number(cells[o + 1]),
                    q_en=q_en,
                    q_en_sub=_subscript(cells[o + 2]),
                    h_pt=_number(cells[o + 3]),
                    u_pt=_number(cells[o + 4]),
                    q_pt=q_pt,
                    q_pt_sub=_subscript(cells[o + 5]),
                    dq=dq,
                )
            )
        if end_of_group:
            group += 1
    df = pd.DataFrame(rows)
    df["group"] = pd.Categorical(df["group"], GROUPS, ordered=True)
    df["set"] = pd.Categorical(df["set"], list(SETS), ordered=True)
    return df


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    print(load_models().drop(columns=["h_en", "u_en", "h_pt", "u_pt"]).to_string())
