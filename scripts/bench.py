"""Fase 0 bake-off: run every model variant x image size over the labelled dataset.

Dataset layout (dataset/fase0/):
    <id>.jpg|.jpeg|.png|.heic   photo of one page
    <id>.json                   {"profile": "<schema file stem>", "expected": {...output_schema...}}

Usage:
    uv run python scripts/bench.py                                # all variants, all sizes
    uv run python scripts/bench.py --variants qwen3vl-4b --sizes 1600 --limit 3

Requires a running OpenAI-compatible server (scripts/run_mac_server.sh).
"""

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.adapters.schema_registry import get_profile  # noqa: E402
from app.adapters.vlm import VLMClient  # noqa: E402
from app.domain.evaluation import aggregate, score_page  # noqa: E402
from app.domain.normalize import normalize  # noqa: E402
from app.domain.reading import CallResult  # noqa: E402
from app.domain.validator import validate  # noqa: E402

IMG_EXT = (".jpg", ".jpeg", ".png", ".heic", ".HEIC", ".JPG", ".JPEG", ".PNG")


def load_dataset(d: Path, limit: int | None):
    items = []
    for gt in sorted(d.glob("*.json")):
        if gt.name.endswith(".draft.json"):  # model output nobody has checked yet (scripts/draft_labels.py)
            print(f"  ! skip {gt.name}: draft, not checked")
            continue
        img = next((gt.with_suffix(e) for e in IMG_EXT if gt.with_suffix(e).exists()), None)
        if img is None:
            print(f"  ! skip {gt.name}: no image")
            continue
        spec = json.loads(gt.read_text(encoding="utf-8"))
        items.append({"id": gt.stem, "image": str(img), "profile": get_profile(spec["profile"]), "expected": spec["expected"]})
    return items[:limit] if limit else items


def warmup(client: VLMClient, model: str, item: dict, size: int):
    """First request loads the model into memory; keep its latency out of the results."""
    print(f"  warming up {model} ...", flush=True)
    client.ocr_text(item["image"], model, max_side=min(size, 640))


def run_variant(client: VLMClient, name: str, cfg: dict, items: list, size: int) -> list[dict]:
    rows = []
    mode = cfg["mode"]
    if mode == "two_stage":
        warmup(client, cfg["ocr_model"], items[0], size)
        ocr = {}
        for it in items:
            ocr[it["id"]] = client.ocr_text(it["image"], cfg["ocr_model"], max_side=size)
            print(f"  [{name}@{size}] OCR {it['id']}: {ocr[it['id']].latency_s:.1f}s", flush=True)
        warmup(client, cfg["text_model"], items[0], size)
        for it in items:
            stage2 = client.map_text(ocr[it["id"]].content, it["profile"], cfg["text_model"])
            rows.append(_row(name, size, it, [ocr[it["id"]], stage2], extra={"ocr_text": ocr[it["id"]].content}))
        return rows

    warmup(client, cfg["model"], items[0], size)
    for it in items:
        if mode == "vlm":
            res = client.extract_vlm(it["image"], it["profile"], model=cfg["model"], max_side=size)
        elif mode == "glm_ie":
            res = client.extract_glm_ie(it["image"], it["profile"], model=cfg["model"], max_side=size)
        else:
            raise ValueError(f"unknown mode {mode}")
        rows.append(_row(name, size, it, [res]))
    return rows


def _row(name: str, size: int, it: dict, calls: list[CallResult], extra: dict | None = None) -> dict:
    final = calls[-1]
    data = normalize(final.data, it["profile"]) if final.data is not None else None
    sc = score_page(it["expected"], data, it["profile"])
    report = validate(data, it["profile"], final.mean_token_prob) if data is not None else None
    row = {
        "variant": name, "size": size, "id": it["id"], "profile": it["profile"]["profile_name"],
        "json_valid": final.data is not None and final.finish_reason != "length",
        "schema_valid": report is not None and not any(i.message.startswith("skema:") for i in report.issues),
        "needs_review": report.needs_human_review if report else True,
        "review_reasons": report.review_reasons if report else [final.error],
        "latency_s": sum(c.latency_s for c in calls),
        "completion_tokens": sum(c.completion_tokens or 0 for c in calls),
        "prompt_tokens": sum(c.prompt_tokens or 0 for c in calls),
        "mean_token_prob": final.mean_token_prob,
        "error": "; ".join(c.error for c in calls if c.error) or None,
        "score": sc.__dict__,
        "predicted": data,
        "raw": final.content if final.data is None else None,
    }
    row.update(extra or {})
    ok = "✓" if row["json_valid"] else "✗"
    print(f"  [{name}@{size}] {it['id']}: {ok} {row['latency_s']:.1f}s, "
          f"fields {sc.fields_ok}/{sc.fields_total}, review={row['needs_review']}", flush=True)
    return row


def summarize(rows: list[dict]) -> str:
    from app.domain.evaluation import PageScore

    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["variant"], r["size"]), []).append(r)
    pct = lambda v: "–" if v is None else f"{v * 100:.1f}%"
    lines = [
        "| Variant | Size | Pages | Klasifikasi | Field EM | CER teks bebas | CER semua teks | JSON valid | Skema valid | Perlu review | Detik/hal (median) | Token output (median) |",
        "| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: |",
    ]
    for (variant, size), rs in sorted(groups.items()):
        agg = aggregate([PageScore(**r["score"]) for r in rs])
        n = len(rs)
        lines.append(
            f"| {variant} | {size} | {n} | {pct(agg['classification_acc'])} | {pct(agg['field_exact_match'])} | "
            f"{pct(agg['cer_free_text'])} | {pct(agg['cer_all_text'])} | "
            f"{pct(sum(r['json_valid'] for r in rs) / n)} | {pct(sum(r['schema_valid'] for r in rs) / n)} | "
            f"{pct(sum(r['needs_review'] for r in rs) / n)} | {statistics.median(r['latency_s'] for r in rs):.1f} | "
            f"{statistics.median(r['completion_tokens'] for r in rs):.0f} |"
        )
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(ROOT / "dataset" / "fase0"))
    ap.add_argument("--config", default=str(ROOT / "bench" / "models.yaml"))
    ap.add_argument("--variants", nargs="*")
    ap.add_argument("--sizes", nargs="*", type=int)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", default=str(ROOT / "runs"))
    args = ap.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text())
    variants = {k: v for k, v in cfg["variants"].items() if not args.variants or k in args.variants}
    sizes = args.sizes or cfg["sizes"]
    items = load_dataset(Path(args.dataset), args.limit)
    if not items:
        sys.exit(f"No labelled images in {args.dataset}")

    out = Path(args.out) / datetime.now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    client = VLMClient()
    rows = []
    with open(out / "results.jsonl", "w", encoding="utf-8") as f:
        for name, vcfg in variants.items():
            for size in sizes:
                print(f"== {name} @ {size}px ({len(items)} pages)", flush=True)
                for row in run_variant(client, name, vcfg, items, size):
                    rows.append(row)
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush()

    table = summarize(rows)
    (out / "summary.md").write_text(f"# Fase 0 benchmark: {out.name}\n\nDataset: `{args.dataset}`\n\n{table}\n", encoding="utf-8")
    print("\n" + table + f"\n\nSaved: {out}")


if __name__ == "__main__":
    main()
