"""Download the Kaggle invoice dataset into dataset/training/invoice/ (not committed: its license is unknown).

Usage:
    uv run python scripts/download_invoice_data.py
"""

from pathlib import Path

import kagglehub

OUT = Path(__file__).resolve().parent.parent / "dataset" / "training" / "invoice"

path = kagglehub.dataset_download("simranray/invoice-dataset", output_dir=str(OUT))

print("Path to dataset files:", path)
