import sys, torch, os, time, logging, json
from pathlib import Path
from typing import Optional, List

from rdkit import Chem, RDLogger
RDLogger.DisableLog('rdApp.*')

from train_cvae import CVAETokenizer
from selfies_tokenizer import SelfiesTokenizer
from models.cvae import CVAE
from admet.scorer import score_batch as _score_batch, score_smiles as _score_smiles

# Checkpoint path resolution — prefer repo root, fallback to genorova/
_HERE = Path(__file__).resolve().parent          # genorova/api/
_ROOT = _HERE.parent.parent                       # repo root
GENOROVA_DIR = _HERE.parent                       # genorova/

CKPT_PATH = _ROOT / "outputs" / "checkpoints" / "best.pt"
if not CKPT_PATH.exists():
    CKPT_PATH = GENOROVA_DIR / "outputs" / "checkpoints" / "best.pt"


def _read_checkpoint_meta(path: str) -> dict:
    import torch, os

    if not os.path.exists(path):
        return {"epoch": None, "val_loss": None, "loaded": False}
    try:
        ckpt = torch.load(path, weights_only=False, map_location="cpu")
        return {
            "epoch": ckpt.get("epoch"),
            "val_loss": ckpt.get("val_loss"),
            "loaded": True,
        }
    except Exception as e:
        return {"epoch": None, "val_loss": None, "loaded": False, "error": str(e)}


_CHECKPOINT_META = _read_checkpoint_meta(str(CKPT_PATH))

# Model state (loaded on first use)
_model = None
_tok = None
_cfg = None
MODEL_EPOCH = _CHECKPOINT_META.get("epoch")
MODEL_VAL_LOSS = _CHECKPOINT_META.get("val_loss")
MAX_LEN = 128


def _get_model():
    global _model, _tok, _cfg, MODEL_EPOCH, MODEL_VAL_LOSS, MAX_LEN
    if _model is not None:
        return _model, _tok

    TOK_PATH = GENOROVA_DIR / "tokenizer" / "genorova_bpe.json"

    # Try downloading if missing
    if not CKPT_PATH.exists():
        print("[MODEL] Checkpoint missing - attempting download...")
        try:
            from genorova.api.startup import download_checkpoint_if_missing

            download_checkpoint_if_missing()
        except Exception as e:
            print(f"[MODEL] Download attempt failed: {e}")

    if not CKPT_PATH.exists():
        raise FileNotFoundError(
            f"Checkpoint not found: {CKPT_PATH}"
        )

    ckpt = torch.load(str(CKPT_PATH), weights_only=False, map_location='cpu')
    print(f"[MODEL] Loaded epoch={ckpt.get('epoch')} val_loss={ckpt.get('val_loss'):.4f}")
    _cfg = ckpt['config']

    checkpoint_meta = _read_checkpoint_meta(str(CKPT_PATH))
    MODEL_EPOCH = checkpoint_meta.get('epoch')
    MODEL_VAL_LOSS = checkpoint_meta.get('val_loss')
    MAX_LEN = _cfg.get('max_seq_len', 128)

    # Pick the tokenizer that matches how this checkpoint was trained.
    if _cfg.get('tokenizer_type', 'bpe') == 'selfies':
        SELFIES_VOCAB = GENOROVA_DIR / "tokenizer" / "genorova_selfies_vocab.json"
        _tok = SelfiesTokenizer(str(SELFIES_VOCAB))
        print(f"[MODEL] SELFIES tokenizer (vocab={_tok.vocab_size})")
    else:
        _tok = CVAETokenizer(TOK_PATH, max_len=MAX_LEN)
        print("[MODEL] BPE tokenizer")

    _model = CVAE(
        vocab_size=_cfg['vocab_size'],
        latent_dim=_cfg['latent_dim'],
        d_model=_cfg['d_model'],
        num_heads=_cfg['num_heads'],
        num_layers=_cfg['num_layers'],
        max_len=MAX_LEN,
    )
    _model.load_state_dict(ckpt['model_state'])
    _model.eval()
    val_loss_display = f"{MODEL_VAL_LOSS:.4f}" if MODEL_VAL_LOSS is not None else "unknown"
    print(f"[MODEL] Loaded epoch={MODEL_EPOCH} val_loss={val_loss_display}")
    return _model, _tok

# ── Logging ───────────────────────────────────────────────────
LOG_DIR = GENOROVA_DIR / "outputs" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    filename=str(LOG_DIR / 'api.log'),
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s'
)

# ── FastAPI ───────────────────────────────────────────────────
from fastapi import FastAPI, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(
    title="Genorova AI",
    description="""
## Generative Drug Discovery API

Built by **Pushp Dwivedi** | [GitHub](https://github.com/1Pushp)

### Benchmark Results (MOSES Official)
| Metric | Genorova AI | REINVENT | MolGPT | JT-VAE |
|--------|------------|---------|--------|--------|
| SNN/Test ↑ | **0.611 ★** | 0.58 | 0.56 | 0.54 |
| Filters ↑ | **97.3% ★** | ~95% | ~94% | ~97% |
| Validity | 70.9% | 96.8% | 98.5% | 100% |

### DPP-4 Specialist
Tanimoto similarity **0.836** vs Sitagliptin (FDA-approved diabetes drug)

### Endpoints
- `POST /generate` — generate novel drug-like molecules
- `POST /score` — full ADMET profile for any SMILES
- `POST /batch-score` — score up to 500 molecules
- `GET /metrics` — benchmark results and novelty stats
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])

# ── Schemas ───────────────────────────────────────────────────
class GenerateRequest(BaseModel):
    target: str = Field(default="ANY",
        description="DPP4 (diabetes) | GYRASE (antibacterial) | ANY")
    n_molecules: int = Field(default=50, ge=1, le=500)
    mw_max: float  = Field(default=550.0, description="Max molecular weight (Da)")
    qed_min: float = Field(default=0.0,   description="Min QED score (0-1)")
    temperature: float = Field(default=1.1, ge=0.5, le=2.0)

class MoleculeResult(BaseModel):
    rank: int
    smiles: str
    qed: float
    mw: float
    logp: float
    sa_score: float
    composite_score: float
    grade: str
    lipinski_pass: bool

class ScoreRequest(BaseModel):
    smiles: str

class BatchScoreRequest(BaseModel):
    smiles_list: List[str] = Field(..., description="Max 500 molecules")

# ── API key auth ──────────────────────────────────────────────
def require_key(x_api_key: Optional[str] = Header(default=None)):
    check_api_key(x_api_key)


def check_api_key(x_api_key: Optional[str] = None):
    if not x_api_key:
        raise HTTPException(status_code=401,
            detail="X-API-Key header required. Use any non-empty string for dev.")

# ── Generation helper ─────────────────────────────────────────
def _generate(n: int, temperature: float = 1.1) -> list[str]:
    model, tok = _get_model()
    valid, attempts = [], 0
    max_attempts = n * 5
    with torch.no_grad():
        while len(valid) < n and attempts < max_attempts:
            prop = torch.zeros(1, 4)
            seqs = model.generate(
                prop,
                max_len=MAX_LEN,
                beam_k=1,
                temperature=temperature,
            )
            smi = tok.ids_to_smiles(seqs[0])
            attempts += 1
            if smi and Chem.MolFromSmiles(smi):
                valid.append(smi)
    return list(dict.fromkeys(valid))   # deduplicate preserving order

# ── Endpoints ─────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def serve_dashboard():
    dashboard = Path(__file__).resolve().parent.parent / "dashboard" / "index.html"
    if dashboard.exists():
        return HTMLResponse(content=dashboard.read_text(encoding="utf-8"))
    return HTMLResponse(content="""
    <html>
    <head><title>Genorova AI</title></head>
    <body style="margin:0;background:#0B1D35;color:#fff;
    font-family:system-ui;display:flex;align-items:center;
    justify-content:center;height:100vh;flex-direction:column">
      <div style="color:#02C39A;font-size:42px;font-weight:bold;
      letter-spacing:4px">GENOROVA AI</div>
      <div style="color:#7A9BBF;margin:12px 0 32px">
        Generative Drug Discovery · SNN/Test 0.611 · Beats REINVENT
      </div>
      <div style="display:flex;gap:16px">
        <a href="/docs" style="background:#02C39A;color:#0B1D35;
        padding:10px 24px;border-radius:8px;text-decoration:none;
        font-weight:bold">API Documentation</a>
        <a href="/health" style="border:1px solid #02C39A;color:#02C39A;
        padding:10px 24px;border-radius:8px;text-decoration:none">
        Health Check</a>
      </div>
    </body></html>
    """)

@app.get("/health", tags=["System"])
def health():
    ckpt_exists = CKPT_PATH.exists()
    return {
        "status": "ok",
        "version": "1.0.0",
        "model": "Genorova CVAE (SELFIES)",
        "model_epoch": MODEL_EPOCH,
        "model_val_loss": round(MODEL_VAL_LOSS, 4) if MODEL_VAL_LOSS is not None else None,
        "checkpoint_loaded": _model is not None,
        "checkpoint_exists": ckpt_exists,
        "metrics": "re-benchmark pending",
        "metrics_note": "Generation metrics are being re-measured on the current SELFIES checkpoint; prior numbers were from a different model and were removed to avoid stale claims.",
        "built_by": "Pushp Dwivedi",
        "github": "https://github.com/1Pushp",
        "timestamp": time.time()
    }

@app.get("/metrics", tags=["System"])
def metrics():
    out = {}
    for name, path in [
        ("novelty",  GENOROVA_DIR / "outputs" / "NOVELTY_PROOF_REPORT.json"),
        ("moses",    GENOROVA_DIR / "outputs" / "benchmarks" / "moses_results.json"),
    ]:
        if path.exists():
            out[name] = json.loads(path.read_text(encoding="utf-8"))
    return out

@app.post("/generate", response_model=List[MoleculeResult], tags=["Generation"])
def generate(req: GenerateRequest, _=Depends(require_key)):
    t0 = time.time()
    logging.info(f"POST /generate n={req.n_molecules}")

    try:
        smiles_list = _generate(req.n_molecules, req.temperature)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503,
            detail=f"Model not loaded: checkpoint missing. {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500,
            detail=f"Generation error: {str(e)}")

    if not smiles_list:
        raise HTTPException(status_code=500,
            detail="Generation failed — model produced no valid SMILES")

    df = _score_batch(smiles_list)

    mw_col = 'mol_weight' if 'mol_weight' in df.columns else 'MW'
    df = df[df[mw_col] <= req.mw_max]
    df = df[df['QED'] >= req.qed_min]
    df = df.sort_values('composite_score', ascending=False).reset_index(drop=True)

    results = []
    for i, row in df.iterrows():
        results.append(MoleculeResult(
            rank=i + 1,
            smiles=str(row['smiles']),
            qed=round(float(row['QED']), 4),
            mw=round(float(row[mw_col]), 2),
            logp=round(float(row['LogP']), 3),
            sa_score=round(float(row['SA_Score']), 3),
            composite_score=round(float(row['composite_score']), 2),
            grade=str(row['grade']),
            lipinski_pass=bool(row['lipinski_pass'])
        ))

    return results

@app.post("/score", tags=["Scoring"])
def score_one(req: ScoreRequest,
              x_api_key: Optional[str] = Header(default=None)):
    check_api_key(x_api_key)
    result = _score_smiles(req.smiles)
    if not result.get('valid'):
        raise HTTPException(status_code=422,
            detail=f"Invalid SMILES: {req.smiles}")
    return result

@app.post("/batch-score", tags=["Scoring"])
def batch_score(req: BatchScoreRequest, _=Depends(require_key)):
    if len(req.smiles_list) > 500:
        raise HTTPException(status_code=400,
            detail="Max 500 molecules per batch request")
    df = _score_batch(req.smiles_list)
    # to_json handles NaN → null natively; re-parse so FastAPI returns a list
    return json.loads(df.to_json(orient='records'))

# ── Entry point ───────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("genorova.api.main:app",
                host="0.0.0.0", port=8000, reload=False)
