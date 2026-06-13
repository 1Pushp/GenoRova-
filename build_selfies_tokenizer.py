"""
build_selfies_tokenizer.py — Build a SELFIES vocabulary for the CVAE.

Reads the `selfies` column from the converted dataset, builds the symbol
alphabet, prepends the four special tokens, and saves a token->id mapping.

Special-token IDs are pinned to match models/cvae.py so this vocab is a
drop-in replacement for the SMILES BPE tokenizer:
    [PAD]=0, [BOS]=1, [EOS]=2  (cvae.py constants; embedding padding_idx=0)
    [UNK]=3                    (new — for any symbol unseen at train time)
SELFIES symbols are assigned deterministically (sorted) from id 4 onward.

Input : genorova/data/processed/cleaned_molecules_v3_selfies.csv
Output: genorova/tokenizer/genorova_selfies_vocab.json  (token -> id)

Run:  python build_selfies_tokenizer.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import selfies as sf

_ROOT = Path(__file__).resolve().parent
IN_CSV = _ROOT / "genorova" / "data" / "processed" / "cleaned_molecules_v3_selfies.csv"
OUT_VOCAB = _ROOT / "genorova" / "tokenizer" / "genorova_selfies_vocab.json"

# Pinned to match models/cvae.py (PAD_ID=0, BOS_ID=1, EOS_ID=2).
SPECIAL_TOKENS = ["[PAD]", "[BOS]", "[EOS]", "[UNK]"]


def main() -> None:
    print(f"[READ] {IN_CSV}")
    df = pd.read_csv(IN_CSV, usecols=["selfies"])
    all_selfies = df["selfies"].dropna().tolist()
    print(f"[READ] {len(all_selfies):,} SELFIES strings")

    # Build the symbol alphabet from the data.
    alphabet = sf.get_alphabet_from_selfies(all_selfies)
    symbols = sorted(alphabet)                       # deterministic ordering
    print(f"[ALPHABET] {len(symbols)} unique SELFIES symbols")

    # token -> id: special tokens first (ids 0..3), then symbols (ids 4..).
    vocab: dict[str, int] = {}
    for i, tok in enumerate(SPECIAL_TOKENS):
        vocab[tok] = i
    for tok in symbols:
        vocab[tok] = len(vocab)

    OUT_VOCAB.parent.mkdir(parents=True, exist_ok=True)
    OUT_VOCAB.write_text(json.dumps(vocab, indent=2), encoding="utf-8")

    print("\n" + "=" * 64)
    print("SELFIES TOKENIZER BUILT")
    print("=" * 64)
    print(f"  vocab size      : {len(vocab)}  "
          f"({len(SPECIAL_TOKENS)} special + {len(symbols)} symbols)")
    print(f"  output          : {OUT_VOCAB}")
    print("-" * 64)
    print("  special token mapping:")
    for tok in SPECIAL_TOKENS:
        print(f"    {tok:7s} -> {vocab[tok]}")
    print("-" * 64)
    print("  first 8 SELFIES symbols:")
    for tok in symbols[:8]:
        print(f"    {tok:14s} -> {vocab[tok]}")
    print("=" * 64)


if __name__ == "__main__":
    main()
