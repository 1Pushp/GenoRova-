"""
selfies_tokenizer.py — SELFIES tokenizer with the same interface as CVAETokenizer.

The model trains on SELFIES tokens (valid-by-construction), but the rest of the
pipeline (validity scoring, novelty, reporting) still speaks SMILES. The trick:
`ids_to_smiles` decodes SELFIES -> SMILES, so externally everything looks like
SMILES while internally the representation is SELFIES.

Drop-in replacement for CVAETokenizer:
    encode(s) -> list[int]      (BOS + symbol ids + EOS, NOT padded here)
    encode_batch(list) -> list
    ids_to_smiles(ids) -> str   (SELFIES symbols -> sf.decoder -> SMILES)
    pad_id / vocab_size properties

Special-token ids are pinned in the vocab JSON to match models/cvae.py:
    [PAD]=0, [BOS]=1, [EOS]=2, [UNK]=3
"""

from __future__ import annotations

import json
from pathlib import Path

import selfies as sf


class SelfiesTokenizer:
    """SELFIES <-> token-id tokenizer mirroring the CVAETokenizer interface."""

    def __init__(self, vocab_path):
        """Load the token->id vocab and cache special-token ids."""
        with open(vocab_path) as f:
            self.token_to_id = json.load(f)
        self.id_to_token = {v: k for k, v in self.token_to_id.items()}
        self.pad_id = self.token_to_id["[PAD]"]   # 0
        self.bos_id = self.token_to_id["[BOS]"]   # 1
        self.eos_id = self.token_to_id["[EOS]"]   # 2
        self.unk_id = self.token_to_id["[UNK]"]   # 3
        self.vocab_size = len(self.token_to_id)

    def encode(self, selfies_str):
        """Encode a SELFIES string to a BOS/EOS-framed token-id list (unpadded)."""
        toks = list(sf.split_selfies(selfies_str))
        ids = [self.bos_id]
        ids += [self.token_to_id.get(t, self.unk_id) for t in toks]
        ids.append(self.eos_id)
        return ids

    def encode_batch(self, selfies_list):
        """Encode a list of SELFIES strings to a list of token-id lists."""
        return [self.encode(s) for s in selfies_list]

    def ids_to_smiles(self, ids):
        """Convert token ids -> SELFIES symbols -> SMILES (valid by construction)."""
        toks = []
        for i in ids:
            t = self.id_to_token.get(int(i), "[UNK]")
            if t in ("[BOS]", "[PAD]"):
                continue
            if t == "[EOS]":
                break
            if t == "[UNK]":
                continue
            toks.append(t)
        selfies_str = "".join(toks)
        try:
            return sf.decoder(selfies_str)   # always returns valid SMILES or ''
        except Exception:
            return ""


# ---------------------------------------------------------------------------
# Example usage / quick self-check
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    _ROOT = Path(__file__).resolve().parents[1]
    vocab = _ROOT / "tokenizer" / "genorova_selfies_vocab.json"
    tok = SelfiesTokenizer(vocab)
    print(f"vocab_size={tok.vocab_size}  pad={tok.pad_id} bos={tok.bos_id} "
          f"eos={tok.eos_id} unk={tok.unk_id}")
    example = sf.encoder("CCO")   # ethanol
    ids = tok.encode(example)
    print("SELFIES:", example, "-> ids:", ids, "-> SMILES:", tok.ids_to_smiles(ids))
