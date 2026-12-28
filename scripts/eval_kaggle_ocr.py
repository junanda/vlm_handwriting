"""Plain-OCR accuracy + speed on the Kaggle Appen Indonesian OCR sample (LabelMe line labels).

This set has no schema JSON, so it measures the *reading* step only (what Pola 2 stage 1 does,
and what Pola 1 depends on): full-page transcription vs. the concatenated line labels.

    uv run python scripts/eval_kaggle_ocr.py                      # all models, all images
    uv run python scripts/eval_kaggle_ocr.py --models glm-ocr --limit 3
    uv run python scripts/eval_kaggle_ocr.py --resume runs/kaggle-<ts>

Metrics per page (text normalized: lowercase, markup/punctuation removed, whitespace collapsed):
  cer        Levenshtein / len(ref) in reading order (penalizes a different line order too)
  word_p/r/f bag-of-words precision / recall / F1 (order-independent; low precision = hallucination)
  line_hit   share of labelled lines found in the output (fuzzy partial match >= 90)
"""

import argparse
import html
import json
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.adapters.vlm import VLMClient  # noqa: E402
from app.config import get_settings  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "dataset/training/appen_indonesian_ocr/IMG_OCR_IND_CN"
HANDWRITTEN = {"NOTES", "WHITEBOARD (BLACKBOARD)"}
ILLEGIBLE = "###"

QWEN_PROMPT = ("Transkripsikan semua teks yang terlihat pada gambar ini persis apa adanya, baris per baris, "
               "dari atas ke bawah dan kiri ke kanan. Jangan menerjemahkan, meringkas, atau menambah penjelasan.")
MODELS = {
    "glm-ocr": ("mlx-community/GLM-OCR-8bit", "Text Recognition:"),
    "qwen3vl-4b": ("mlx-community/Qwen3-VL-4B-Instruct-4bit", QWEN_PROMPT),
    "qwen25vl-7b": ("mlx-community/Qwen2.5-VL-7B-Instruct-4bit", QWEN_PROMPT),
}


# ground truth

def reading_order_text(shapes: list[dict]) -> tuple[str, list[str]]:
    """Group boxes into lines by vertical overlap, then left-to-right. Returns (text, lines)."""
    boxes = []
    for s in shapes:
        if s["label"].strip() == ILLEGIBLE:
            continue
        ys = [p[1] for p in s["points"]]
        xs = [p[0] for p in s["points"]]
        boxes.append((min(ys), max(ys), min(xs), s["label"].strip()))
    boxes.sort()
    rows: list[list] = []
    for y0, y1, x0, label in boxes:
        cy = (y0 + y1) / 2
        if rows and rows[-1][0] <= cy <= rows[-1][1]:
            rows[-1][2].append((x0, label))
        else:
            rows.append([y0, y1, [(x0, label)]])
    lines = [" ".join(lbl for _, lbl in sorted(r[2])) for r in rows]
    return "\n".join(lines), [s["label"].strip() for s in shapes if s["label"].strip() != ILLEGIBLE]


def load_items(data_dir: Path) -> tuple[list[dict], list[str]]:
    items, problems = [], []
    for j in sorted(data_dir.glob("*/*.json")):
        d = json.loads(j.read_text())
        img = j.parent / Path(d.get("imagePath", "")).name
        if not img.exists():
            problems.append(f"{j.name}: gambar tidak ditemukan")
            continue
        n_illegible = sum(1 for s in d["shapes"] if s["label"].strip() == ILLEGIBLE)
        text, labels = reading_order_text(d["shapes"])
        if not labels:
            problems.append(f"{j.name}: tidak ada label terbaca")
            continue
        items.append({"id": j.stem, "category": j.parent.name, "image": str(img), "ref": text,
                      "labels": labels, "n_illegible": n_illegible,
                      "size": [d.get("imageWidth"), d.get("imageHeight")]})
    return items, problems


# scoring

_TAGS = re.compile(r"<[^>]+>")
_MD = re.compile(r"[#*_`|>\-]{1,}")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def normalize(text: str) -> str:
    text = html.unescape(_TAGS.sub(" ", text or ""))
    text = _MD.sub(" ", text)
    text = _PUNCT.sub(" ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def score(ref: str, labels: list[str], pred: str) -> dict:
    r, p = normalize(ref), normalize(pred)
    cer = Levenshtein.distance(r, p) / max(len(r), 1)
    rw, pw = Counter(r.split()), Counter(p.split())
    hit = sum((rw & pw).values())
    prec = hit / max(sum(pw.values()), 1)
    rec = hit / max(sum(rw.values()), 1)
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    norm_labels = [normalize(lbl) for lbl in labels if normalize(lbl)]
    line_hit = sum(1 for lbl in norm_labels if fuzz.partial_ratio(lbl, p) >= 90) / max(len(norm_labels), 1)
    return {"cer": cer, "word_p": prec, "word_r": rec, "word_f": f1, "line_hit": line_hit}


# run

def summarize(rows: list[dict], out_dir: Path) -> str:
    def agg(sub):
        ok = [x for x in sub if not x["error"]]
        lat = [x["latency_s"] for x in sub]
        med = lambda k: statistics.median([x[k] for x in ok]) if ok else float("nan")  # noqa: E731
        mean = lambda k: statistics.mean([x[k] for x in ok]) if ok else float("nan")  # noqa: E731
        return {"n": len(sub), "errors": len(sub) - len(ok),
                "cer_mean": mean("cer"), "cer_median": med("cer"), "word_f": mean("word_f"),
                "word_p": mean("word_p"), "word_r": mean("word_r"), "line_hit": mean("line_hit"),
                "s_mean": statistics.mean(lat), "s_median": statistics.median(lat), "s_max": max(lat),
                "tok_s": sum(x["completion_tokens"] or 0 for x in sub) / max(sum(lat), 1e-9)}

    lines = ["| Model | Subset | n | Akurasi karakter (1-CER) | CER median | Word F1 | Presisi kata | Recall kata | Baris ditemukan | Detik/hal (rata2 / median / maks) | Token/detik | Error |",
             "| :-- | :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: |"]
    summary = {}
    for m in sorted({x["model_key"] for x in rows}):
        for subset, pred in [("semua", lambda x: True), ("tulisan tangan", lambda x: x["handwritten"]),
                             ("cetak", lambda x: not x["handwritten"])]:
            sub = [x for x in rows if x["model_key"] == m and pred(x)]
            if not sub:
                continue
            a = agg(sub)
            summary[f"{m}|{subset}"] = a
            lines.append(f"| {m} | {subset} | {a['n']} | {max(0, 1 - a['cer_mean']):.1%} | {a['cer_median']:.1%} | "
                         f"{a['word_f']:.1%} | {a['word_p']:.1%} | {a['word_r']:.1%} | {a['line_hit']:.1%} | "
                         f"{a['s_mean']:.1f} / {a['s_median']:.1f} / {a['s_max']:.1f} | {a['tok_s']:.1f} | {a['errors']} |")
    cat_lines = ["| Kategori | " + " | ".join(f"{m} Word F1 / CER / s" for m in sorted({x['model_key'] for x in rows})) + " |"]
    models = sorted({x["model_key"] for x in rows})
    cat_lines.append("| :-- |" + " --: |" * len(models))
    for cat in sorted({x["category"] for x in rows}):
        cells = []
        for m in models:
            sub = [x for x in rows if x["model_key"] == m and x["category"] == cat]
            ok = [x for x in sub if not x["error"]]
            if not ok:
                cells.append("-")
                continue
            cells.append(f"{statistics.mean(x['word_f'] for x in ok):.0%} / {statistics.mean(x['cer'] for x in ok):.0%} / "
                         f"{statistics.mean(x['latency_s'] for x in sub):.0f}")
        cat_lines.append(f"| {cat} | " + " | ".join(cells) + " |")
    text = "\n".join(lines) + "\n\n" + "\n".join(cat_lines) + "\n"
    (out_dir / "summary.md").write_text(text)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--max-side", type=int, default=None, help="default: IMG_MAX_SIDE")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--resume", default=None, help="existing run dir; skips pages already done")
    args = ap.parse_args()

    s = get_settings()
    max_side = args.max_side or s.img_max_side
    items, problems = load_items(Path(args.data))
    if args.limit:
        items = items[: args.limit]
    out_dir = Path(args.resume) if args.resume else ROOT / "runs" / time.strftime("kaggle-%Y%m%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    res_path = out_dir / "results.jsonl"
    rows = [json.loads(line) for line in res_path.read_text().splitlines()] if res_path.exists() else []
    done = {(r["model_key"], r["id"]) for r in rows}
    (out_dir / "dataset_check.json").write_text(json.dumps({
        "pages": len(items), "problems": problems,
        "labels": sum(len(i["labels"]) for i in items),
        "illegible_labels_excluded": sum(i["n_illegible"] for i in items),
        "ref_chars": sum(len(i["ref"]) for i in items), "max_side": max_side,
    }, indent=2))
    print(f"{len(items)} halaman, masalah data: {problems or 'tidak ada'} -> {out_dir}")

    client = VLMClient(s)
    with res_path.open("a") as f:
        for key in args.models:
            model, prompt = MODELS[key]
            todo = [i for i in items if (key, i["id"]) not in done]
            if not todo:
                continue
            w = client.ocr_text(todo[0]["image"], model, max_side=max_side, prompt=prompt)  # load + warm up
            print(f"[{key}] warmup {w.latency_s:.1f}s {w.error or ''}", flush=True)
            for n, it in enumerate(todo, 1):
                r = client.ocr_text(it["image"], model, max_side=max_side, prompt=prompt)
                row = {"model_key": key, "model": model, "id": it["id"], "category": it["category"],
                       "handwritten": it["category"] in HANDWRITTEN, "latency_s": round(r.latency_s, 2),
                       "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
                       "finish_reason": r.finish_reason, "error": r.error, "prediction": r.content,
                       **{k: round(v, 4) for k, v in score(it["ref"], it["labels"], r.content).items()}}
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                print(f"[{key}] {n}/{len(todo)} {it['category'][:12]:12} {it['id'][-12:]} "
                      f"F1={row['word_f']:.2f} CER={row['cer']:.2f} {row['latency_s']:.1f}s {r.error or ''}", flush=True)
    print(summarize(rows, out_dir))


if __name__ == "__main__":
    main()
