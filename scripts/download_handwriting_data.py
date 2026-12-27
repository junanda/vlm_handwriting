"""Download Kaggle datasets for training into dataset/training/<name>/.

Usage:
    uv run python scripts/download_handwriting_data.py            # all datasets below
    uv run python scripts/download_handwriting_data.py --force    # re-download

Needs Kaggle credentials once (~/.kaggle/kaggle.json, or KAGGLE_USERNAME/KAGGLE_KEY),
unless the dataset is public and kagglehub allows anonymous access.
"""

import argparse
from pathlib import Path

import kagglehub

ROOT = Path(__file__).resolve().parent.parent
TRAINING_DIR = ROOT / "dataset" / "training"

# local folder name -> Kaggle handle
DATASETS = {
    "appen_indonesian_ocr": "appenlimited/ocr-image-data-of-indonesian-language-documents",
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="download again even if already present")
    args = ap.parse_args()

    TRAINING_DIR.mkdir(parents=True, exist_ok=True)
    for name, handle in DATASETS.items():
        out = TRAINING_DIR / name
        path = kagglehub.dataset_download(handle, output_dir=str(out), force_download=args.force)
        n_files = sum(1 for p in Path(path).rglob("*") if p.is_file())
        print(f"{handle} -> {path} ({n_files} file)")


if __name__ == "__main__":
    main()
