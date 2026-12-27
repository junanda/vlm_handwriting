"""Build the web report (reports/web/ocr-eval.html) from the run files, so the page can be rebuilt
after every new test without hand-copying numbers.

    uv run python scripts/build_report_page.py --eval runs/kaggle-20261227-160958 --conf runs/conf-20261227
"""

import argparse
import glob
import json
import os
import statistics
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "reports/web/template.html"
OUT = ROOT / "reports/web/ocr-eval.html"

META = {
    "glm-ocr": {"name": "GLM-OCR", "hf": "mlx-community/GLM-OCR-8bit", "arch": "glm_ocr",
                "role": "Pembaca teks khusus dokumen (Pola 2, tahap 1)"},
    "qwen3vl-4b": {"name": "Qwen3-VL-4B", "hf": "mlx-community/Qwen3-VL-4B-Instruct-4bit", "arch": "qwen3_vl",
                   "role": "VLM umum: baca + isi skema sekaligus (Pola 1) atau pemeta teks (Pola 2, tahap 2)"},
    "qwen25vl-7b": {"name": "Qwen2.5-VL-7B", "hf": "mlx-community/Qwen2.5-VL-7B-Instruct-4bit", "arch": "qwen2_5_vl",
                    "role": "VLM umum lebih besar, pembanding"},
}
ORDER = ["glm-ocr", "qwen3vl-4b", "qwen25vl-7b"]


def model_facts(hf_id: str) -> dict:
    snap = glob.glob(os.path.expanduser(f"~/.cache/huggingface/hub/models--{hf_id.replace('/', '--')}/snapshots/*"))[0]
    cfg = json.load(open(f"{snap}/config.json"))
    q = cfg.get("quantization") or {}
    bits, tens, disk = q.get("bits"), {}, 0
    for f in glob.glob(f"{snap}/*.safetensors"):
        disk += os.path.getsize(os.path.realpath(f))
        with open(f, "rb") as fh:
            n = struct.unpack("<Q", fh.read(8))[0]
            h = json.loads(fh.read(n))
        h.pop("__metadata__", None)
        tens.update(h)
    total = vision = 0
    for k, v in tens.items():
        base = k.rsplit(".", 1)[0] + ".weight"
        if k.endswith((".scales", ".biases")) and tens.get(base, {}).get("dtype") == "U32":
            continue
        n = 1
        for d in v["shape"]:
            n *= d
        if v["dtype"] == "U32":
            n = n * 32 // bits
        total += n
        if any(s in k for s in ("visual", "vision", "vit")):
            vision += n
    return {"params_b": round(total / 1e9, 2), "vision_b": round(vision / 1e9, 2), "bits": bits,
            "group_size": q.get("group_size"), "disk_gb": round(disk / 1e9, 2)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", required=True)
    ap.add_argument("--conf", required=True)
    args = ap.parse_args()

    summary = json.loads(Path(args.eval, "summary.json").read_text())
    rows = [json.loads(line) for line in Path(args.eval, "results.jsonl").read_text().splitlines()]
    dcheck = json.loads(Path(args.eval, "dataset_check.json").read_text())
    conf = json.loads(Path(args.conf, "confidence_report.json").read_text())
    mem = json.loads(Path(args.conf, "memory.json").read_text())

    cats = sorted({r["category"] for r in rows}, key=lambda c: (c not in ("NOTES", "WHITEBOARD (BLACKBOARD)"), c))
    models = []
    for key in ORDER:
        mrows = [r for r in rows if r["model_key"] == key]
        facts = model_facts(META[key]["hf"])
        per_cat = {}
        for c in cats:
            sub = [r for r in mrows if r["category"] == c and not r["error"]]
            per_cat[c] = {"word_f": statistics.mean(r["word_f"] for r in sub) if sub else None,
                          "cer": statistics.median(r["cer"] for r in sub) if sub else None,
                          "s": statistics.mean(r["latency_s"] for r in mrows if r["category"] == c)}
        cm = conf["models"][key]
        hw = cm["subsets"]["tulisan_tangan"]
        allw = cm["subsets"]["semua"]
        raw = [json.loads(line) for line in Path(args.conf, f"{key}.jsonl").read_text().splitlines()]
        levels = len({round(lp, 4) for p in raw for _, lp in p["tokens"] if lp < 0})
        models.append({
            "key": key, **META[key], **facts,
            "logprob_levels": levels,
            "peak_mem_gb": round(mem[key]["peak_mb"] / 1024, 2),
            "acc": {s: summary[f"{key}|{s}"] for s in ("tulisan tangan", "cetak", "semua")},
            "per_cat": per_cat,
            "total_min": sum(r["latency_s"] for r in mrows) / 60,
            "p90_s": sorted(r["latency_s"] for r in mrows)[int(0.9 * len(mrows))],
            "conf": {"hw": {k: v for k, v in hw.items() if k != "pages"}, "all": {k: v for k, v in allw.items() if k != "pages"},
                     "hw_pages": hw["pages"]},
        })
    data = {"generated": "27 Desember 2026", "dataset": dcheck, "categories": cats, "models": models,
            "bins": conf["bins"], "thresholds": conf["thresholds"]}
    html = TEMPLATE.read_text().replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False))
    html = html.replace("/*__NARRATIVE__*/", (ROOT / "reports/web/narrative.js").read_text())
    OUT.write_text(html)
    print(f"{OUT} ({len(html) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
