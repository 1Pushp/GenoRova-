# Genorova AI: Generative Molecular Design for Antimicrobial Resistance & Metabolic Targets

A Conditional Variational Autoencoder (CVAE) and autoregressive molecular generation pipeline trained on 500K+ SMILES/SELFIES representations (MOSES) and fine-tuned on DNA Gyrase B and DPP-4 inhibitor scaffolds for de novo small-molecule discovery.

## Pipeline Overview
- **Representation & Tokenization:** SMILES and SELFIES tokenization (`build_selfies_tokenizer.py`, `convert_to_selfies.py`) for syntactically valid molecular generation.
- **Generative Architecture:** Conditional Variational Autoencoder (CVAE) with autoregressive decoding implemented in PyTorch (`genorova/`).
- **Physicochemical & Medicinal Chemistry Filtering:** Automated multi-parameter ADMET scoring (QED, LogP, Molecular Weight, Synthetic Accessibility Score) and RDKit PAINS A+B substructure filtering (`precompute_properties_v3.py`).
- **Structure-Based Evaluation:** Automated receptor-ligand binding affinity screening via AutoDock Vina (`<-8.0 kcal/mol` threshold) against DNA Gyrase B and DPP-4 structures (`data/protein_structures/`).

## Benchmark Results (MOSES)
| Metric | Genorova AI | Notes |
| :--- | :---: | :--- |
| **Validity** | 70.9% | RDKit chemical validity |
| **Uniqueness** | 91.1% | Unique canonical SMILES |
| **Novelty** | 64.1% | Absent from training split |
| **SNN / Test** | 0.611 | Similarity to nearest neighbor in test set |
| **Filters** | 97.3% | Medicinal chemistry & PAINS filter pass rate |

## Lead Computational Candidate (DNA Gyrase B)
- **Identifier:** `GNV-001`
- **IUPAC Name:** *N*-(4-sulfamoylphenyl)-2-oxobutanamide
- **Scaffold Class:** Sulfonamide–alpha-ketoamide hybrid
- **Novelty Check:** Verified absent from PubChem exact-structure search; passes RDKit drug-likeness and PAINS A+B filters.

## Quickstart & Evaluation
```bash
git clone [https://github.com/1Pushp/GenoRova-.git](https://github.com/1Pushp/GenoRova-.git)
cd GenoRova-
pip install -r requirements.txt

# Run generation quality evaluation
python genorova/src/evaluate_generation.py --num-samples 100 --reference-dataset moses --seed 42
