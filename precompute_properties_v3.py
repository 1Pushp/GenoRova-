"""
precompute_properties_v3.py
===========================

Standalone, one-time precompute of training properties for the v3 dataset.

Why this exists
---------------
train_cvae.py computes RDKit properties (QED, LogP, MW) on-the-fly for every
molecule at the START of every run (see genorova/src/train_cvae.py `_load_v2_csv`,
which falls into the "Computing properties" branch when those columns are absent).
On the 500K-row v3 CSV this costs ~40 minutes of CPU time per launch, with the
GPU sitting idle.

This script does that computation ONCE and writes an enriched CSV that already
contains the qed / logp / mol_weight / sa_score columns. When train_cvae.py is
pointed at the enriched file, it takes the v2 "fast-path" (train_cvae.py ~line 332)
that reads the columns directly and SKIPS the slow per-molecule computation.

The RDKit calls below are copied EXACTLY from train_cvae.py `_compute_props()`
so the precomputed values are identical to what training would compute itself.

Usage
-----
    python precompute_properties_v3.py
"""

from pathlib import Path
from typing import Optional

import pandas as pd

# --- RDKit imports: same modules/aliases as train_cvae.py -------------------
from rdkit import Chem, RDLogger
from rdkit.Chem import Descriptors, QED as QEDCalc
from rdkit.Chem.rdMolDescriptors import CalcTPSA

# Silence RDKit's per-molecule parse warnings so progress output stays clean.
RDLogger.DisableLog("rdApp.*")

# --- Paths ------------------------------------------------------------------
ROOT      = Path(__file__).resolve().parent
INPUT_CSV = ROOT / "genorova" / "data" / "processed" / "cleaned_molecules_v3.csv"
OUTPUT_CSV = ROOT / "genorova" / "data" / "processed" / "cleaned_molecules_v3_enriched.csv"

CHUNK_SIZE = 50_000


def compute_props(smi: str) -> Optional[dict]:
    """
    Compute training properties for one SMILES string.

    This is a faithful copy of `_compute_props()` in genorova/src/train_cvae.py
    so that the values written here are byte-for-byte what training would derive.

    Returns a dict {qed, logp, mol_weight, sa_score} or None if the SMILES is
    invalid (the molecule fails to parse), in which case the row is skipped.
    """
    try:
        mol = Chem.MolFromSmiles(smi)
        if mol is None:
            return None
        # Called for its side effect, exactly as _compute_props does.
        CalcTPSA(mol)
        return {
            "qed":        round(QEDCalc.qed(mol), 4),
            "logp":       round(Descriptors.MolLogP(mol), 4),
            "mol_weight": round(Descriptors.MolWt(mol), 4),
            "sa_score":   2.0,   # safe default, identical to _compute_props
        }
    except Exception:
        return None


def main() -> None:
    """Read v3 CSV in chunks, compute properties, write the enriched CSV."""
    print(f"[precompute] Reading: {INPUT_CSV}")
    if not INPUT_CSV.exists():
        raise SystemExit(f"[precompute] ERROR — input not found: {INPUT_CSV}")

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)

    processed = 0          # total input rows seen
    enriched_rows = 0      # rows successfully written (valid molecules)
    skipped = 0            # invalid SMILES skipped
    wrote_header = False

    # Stream the input in 50K-row chunks so we never hold the whole 500K
    # result set in memory and can flush progress as we go.
    reader = pd.read_csv(INPUT_CSV, chunksize=CHUNK_SIZE)
    for chunk in reader:
        out_records = []
        for smi in chunk["smiles"].astype(str):
            smi = smi.strip()
            props = compute_props(smi)
            if props is None:
                skipped += 1
                continue
            out_records.append(
                {
                    "smiles":     smi,
                    "qed":        props["qed"],
                    "logp":       props["logp"],
                    "mol_weight": props["mol_weight"],
                    "sa_score":   props["sa_score"],
                }
            )

        processed += len(chunk)

        # Append this chunk to the output CSV (write header only once).
        out_df = pd.DataFrame(
            out_records,
            columns=["smiles", "qed", "logp", "mol_weight", "sa_score"],
        )
        out_df.to_csv(
            OUTPUT_CSV,
            mode="w" if not wrote_header else "a",
            header=not wrote_header,
            index=False,
        )
        wrote_header = True
        enriched_rows += len(out_records)

        # Progress every 50,000 input rows.
        print(f"[precompute] {processed}/500000 done")

    print(f"[precompute] DONE — {enriched_rows} rows enriched")
    if skipped:
        print(f"[precompute] ({skipped} invalid SMILES skipped)")
    print(f"[precompute] Written to: {OUTPUT_CSV}")
    print("[precompute] This file hits the v2 fast-path in train_cvae.py (line ~332)")


if __name__ == "__main__":
    main()
