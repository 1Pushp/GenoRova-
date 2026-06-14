import os, sys, shutil
from pathlib import Path

CHECKPOINT_PATH = Path(__file__).resolve().parent.parent / "outputs" / "checkpoints" / "best.pt"
TOKENIZER_PATH  = Path(__file__).resolve().parent.parent / "tokenizer" / "genorova_bpe.json"
SELFIES_VOCAB_PATH = Path(__file__).resolve().parent.parent / "tokenizer" / "genorova_selfies_vocab.json"
HF_REPO_ID      = os.getenv("GENOROVA_HF_REPO_ID", "pushp1/genorova-cvae")
# Which HF file holds the SELFIES weights; saved locally as best.pt.
HF_CHECKPOINT_FILE = os.getenv("GENOROVA_HF_CKPT", "selfies_epoch_030.pt")
# Expected identity of the cached checkpoint; used to detect a stale/wrong model.
EXPECTED_TOKENIZER = "selfies"
EXPECTED_EPOCH     = int(os.getenv("GENOROVA_CKPT_EPOCH", "29"))  # epoch_030 stores epoch=29


def _cached_checkpoint_is_valid():
    """
    True only if best.pt exists AND is the expected SELFIES model.

    Existence alone is never trusted: a stale BPE checkpoint (wrong
    tokenizer_type), a wrong epoch, or a corrupt/unloadable file all return
    False and get deleted, so the correct SELFIES checkpoint is re-downloaded.
    A matching checkpoint is kept for a fast boot. This makes the swap
    self-healing — it can never silently serve the old model.
    """
    if not CHECKPOINT_PATH.exists():
        return False
    try:
        import torch
        ckpt = torch.load(str(CHECKPOINT_PATH), weights_only=False, map_location="cpu")
        cfg = ckpt.get("config", {}) or {}
        tok, epoch = cfg.get("tokenizer_type"), ckpt.get("epoch")
        if tok == EXPECTED_TOKENIZER and epoch == EXPECTED_EPOCH:
            size_mb = CHECKPOINT_PATH.stat().st_size / 1024**2
            print(f"[STARTUP] Cached checkpoint valid "
                  f"(tokenizer={tok}, epoch={epoch}, {size_mb:.1f}MB) — reusing")
            return True
        print(f"[STARTUP] Cached checkpoint is wrong model "
              f"(tokenizer={tok}, epoch={epoch}); expected "
              f"({EXPECTED_TOKENIZER}, {EXPECTED_EPOCH}) — replacing")
    except Exception as e:
        print(f"[STARTUP] Cached checkpoint failed to load ({e}) — replacing")
    CHECKPOINT_PATH.unlink(missing_ok=True)
    return False


def download_checkpoint_if_missing():
    # Reuse the cache only if it's the correct SELFIES model; otherwise re-download.
    if _cached_checkpoint_is_valid():
        return True

    print(f"[STARTUP] Downloading {HF_CHECKPOINT_FILE} from HuggingFace: {HF_REPO_ID}")
    CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)

    try:
        from huggingface_hub import hf_hub_download

        local_path = hf_hub_download(
            repo_id=HF_REPO_ID,
            filename=HF_CHECKPOINT_FILE,
            local_dir=str(CHECKPOINT_PATH.parent),
        )
        # hf_hub_download saves under the original name; normalize to best.pt.
        local_path = Path(local_path)
        if local_path.resolve() != CHECKPOINT_PATH.resolve():
            shutil.copyfile(local_path, CHECKPOINT_PATH)
        print(f"[STARTUP] Downloaded {HF_CHECKPOINT_FILE} -> {CHECKPOINT_PATH.name}")

        if CHECKPOINT_PATH.exists() and CHECKPOINT_PATH.stat().st_size > 50 * 1024**2:
            size_mb = CHECKPOINT_PATH.stat().st_size / 1024**2
            print(f"[STARTUP] Checkpoint ready: {size_mb:.1f}MB")
            return True

        CHECKPOINT_PATH.unlink(missing_ok=True)
        raise RuntimeError("HuggingFace download produced a missing or too-small file")

    except Exception as hf_error:
        print(f"[STARTUP] HuggingFace download error: {hf_error}")
        CHECKPOINT_PATH.unlink(missing_ok=True)
        return False


def check_required_files():
    missing = []
    # SELFIES vocab is required for the current model; BPE json kept for fallback.
    if not SELFIES_VOCAB_PATH.exists():
        missing.append(str(SELFIES_VOCAB_PATH))
    if missing:
        print(f"[STARTUP] WARNING — missing files: {missing}")
    return len(missing) == 0
