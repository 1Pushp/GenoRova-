"""
convert_to_selfies.py — Convert the SMILES dataset to SELFIES.

SELFIES (Self-rEferencing embedded strings) are valid-by-construction: every
SELFIES string decodes to a valid molecule. Training the CVAE on SELFIES tokens
should push generation validity from ~0.2% (SMILES) toward ~100%.

This is a REPRESENTATION change only. It writes a NEW CSV alongside the SMILES
data so the existing SMILES pipeline stays intact as a fallback.

Input : genorova/data/processed/cleaned_molecules_v3_enriched.csv
        columns: smiles, qed, logp, mol_weight, sa_score
Output: genorova/data/processed/cleaned_molecules_v3_selfies.csv
        columns: smiles, selfies, qed, logp, mol_weight, sa_score

Run:  python convert_to_selfies.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import selfies as sf
from tqdm import tqdm

_ROOT = Path(__file__).resolve().parent
DATA_DIR = _ROOT / "genorova" / "data" / "processed"
IN_CSV = DATA_DIR / "cleaned_molecules_v3_enriched.csv"
OUT_CSV = DATA_DIR / "cleaned_molecules_v3_selfies.csv"

PROP_COLS = ["qed", "logp", "mol_weight", "sa_score"]


def main() -> None:
    print(f"[READ] {IN_CSV}")
    df = pd.read_csv(IN_CSV)
    print(f"[READ] {len(df):,} rows; columns = {list(df.columns)}")

    # Keep only the columns we need, drop rows with no SMILES.
    keep = ["smiles"] + [c for c in PROP_COLS if c in df.columns]
    df = df[keep].dropna(subset=["smiles"]).copy()
    df["smiles"] = df["smiles"].str.strip()

    selfies_list: list[str] = []
    kept_rows: list[int] = []
    skipped = 0

    print("[CONVERT] SMILES -> SELFIES ...")
    for idx, smi in tqdm(zip(df.index, df["smiles"]), total=len(df),
                         desc="  encoding", unit="mol", leave=False):
        try:
            enc = sf.encoder(smi)
            if not enc:                 # empty result -> treat as failure
                skipped += 1
                continue
            selfies_list.append(enc)
            kept_rows.append(idx)
        except Exception:
            skipped += 1
            continue

    out = df.loc[kept_rows].copy()
    out.insert(1, "selfies", selfies_list)   # smiles, selfies, qed, logp, ...

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_CSV, index=False)

    # ---- Stats needed for tokenizer + max_len config ----
    token_lengths = [len(list(sf.split_selfies(s))) for s in selfies_list]
    max_tokens = max(token_lengths) if token_lengths else 0
    p99 = int(pd.Series(token_lengths).quantile(0.99)) if token_lengths else 0
    alphabet = sf.get_alphabet_from_selfies(selfies_list)
    alphabet_size = len(alphabet)

    print("\n" + "=" * 64)
    print("SELFIES CONVERSION COMPLETE")
    print("=" * 64)
    print(f"  total converted : {len(selfies_list):,}")
    print(f"  total skipped   : {skipped:,}")
    print(f"  output          : {OUT_CSV}")
    print("-" * 64)
    print("  5 example SMILES -> SELFIES:")
    for smi, sel in list(zip(out['smiles'], out['selfies']))[:5]:
        print(f"    SMILES : {smi}")
        print(f"    SELFIES: {sel}")
        print()
    print("-" * 64)
    print(f"  max SELFIES length (tokens) : {max_tokens}")
    print(f"  99th-pct length (tokens)    : {p99}")
    print(f"  alphabet size (symbols)     : {alphabet_size}")
    print("=" * 64)


if __name__ == "__main__":
    main()
