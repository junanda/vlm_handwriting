"""Token/word confidence vs. correctness on the Kaggle Appen sample: the data behind HITL thresholds.

Step 1 (needs the server, one model per run so memory can be measured per model):
    uv run python scripts/eval_confidence.py run --model glm-ocr --out runs/conf-<ts>
Step 2 (offline):
    uv run python scripts/eval_confidence.py analyze --out runs/conf-<ts>

Word confidence = min probability of the tokens that make up the word (one unsure token is enough
to make a word doubtful). A predicted word counts as correct when it matches an unused word of the
reference (bag-of-words, same normalization as eval_kaggle_ocr.py), so line order does not matter.
"""

import argparse
import json
import math
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.config import get_settings  # noqa: E402
from app.extractor import VLMClient  # noqa: E402
from eval_kaggle_ocr import DEFAULT_DATA, HANDWRITTEN, MODELS, load_items, normalize, score  # noqa: E402

# second opinion used for the disagreement signal (Pola 2 already runs both models)
PARTNER = {"glm-ocr": "qwen3vl-4b", "qwen3vl-4b": "glm-ocr", "qwen25vl-7b": "glm-ocr"}
THRESHOLDS = [0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.98, 0.99, 0.995, 0.999]
BINS = [0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99, 0.999, 1.0001]
_TAG = re.compile(r"<[^>]+>")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def run(args) -> None:
    s = get_settings()
    model, prompt = MODELS[args.model]
    items, _ = load_items(Path(args.data))
    if args.limit:
        items = items[: args.limit]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    client = VLMClient(s)
    w = client.ocr_text(items[0]["image"], model, max_side=args.max_side, prompt=prompt)
    print(f"[{args.model}] warmup {w.latency_s:.1f}s, logprobs={len(w.token_logprobs)}", flush=True)
    with (out / f"{args.model}.jsonl").open("w") as f:
        for n, it in enumerate(items, 1):
            r = client.ocr_text(it["image"], model, max_side=args.max_side, prompt=prompt)
            f.write(json.dumps({"id": it["id"], "category": it["category"],
                                "handwritten": it["category"] in HANDWRITTEN, "latency_s": r.latency_s,
                                "completion_tokens": r.completion_tokens, "prompt_tokens": r.prompt_tokens,
                                "finish_reason": r.finish_reason, "error": r.error, "content": r.content,
                                "tokens": r.token_logprobs}, ensure_ascii=False) + "\n")
            f.flush()
            print(f"[{args.model}] {n}/{len(items)} {r.latency_s:.1f}s tok={len(r.token_logprobs)} {r.error or ''}", flush=True)


def word_confidences(content: str, tokens: list) -> list[tuple[str, float]]:
    """Map token probabilities onto the words of the output text."""
    text = "".join(t for t, _ in tokens)
    if text != content:  # tokens should reproduce the text; if not, align by searching forward
        spans, pos = [], 0
        for t, lp in tokens:
            i = content.find(t, pos) if t else -1
            if i < 0:
                spans.append((pos, pos, lp))
            else:
                spans.append((i, i + len(t), lp))
                pos = i + len(t)
    else:
        spans, pos = [], 0
        for t, lp in tokens:
            spans.append((pos, pos + len(t), lp))
            pos += len(t)
    masked = _TAG.sub(lambda m: " " * len(m.group()), content)  # ignore HTML/markup words
    words, j = [], 0
    for m in _WORD.finditer(masked):
        a, b = m.span()
        while j < len(spans) and spans[j][1] <= a:
            j += 1
        k, lps = j, []
        while k < len(spans) and spans[k][0] < b:
            lps.append(spans[k][2])
            k += 1
        if lps:
            words.append((m.group().lower(), math.exp(min(lps))))
    return words


def label_words(words: list[tuple[str, float]], ref: str) -> list[tuple[str, float, bool]]:
    pool = Counter(normalize(ref).split())
    out = []
    for w, p in words:
        nw = normalize(w)
        if not nw:
            continue
        ok = pool[nw] > 0
        if ok:
            pool[nw] -= 1
        out.append((nw, p, ok))
    return out


def signal_table(words: list[tuple], n_err: int) -> list[dict]:
    """words: (word, p, ok, disagrees, diacritic). Each HITL signal alone and combined."""
    sigs = [("conf < 0.7", lambda x: x[1] < 0.7), ("conf < 0.9", lambda x: x[1] < 0.9),
            ("beda dengan model kedua", lambda x: x[3]), ("diakritik tak lazim", lambda x: x[4]),
            ("conf < 0.7 atau beda", lambda x: x[1] < 0.7 or x[3]),
            ("conf < 0.9 atau beda", lambda x: x[1] < 0.9 or x[3])]
    rows = []
    for name, f in sigs:
        flagged = [x for x in words if f(x)]
        caught = sum(1 for x in flagged if not x[2])
        rows.append({"signal": name, "flag_rate": len(flagged) / max(len(words), 1),
                     "error_recall": caught / max(n_err, 1), "flag_precision": caught / max(len(flagged), 1),
                     "missed": [x[0] for x in words if not x[2] and not f(x)][:12]})
    return rows


def analyze(args) -> None:
    out = Path(args.out)
    all_pages = {p.stem: {json.loads(line)["id"]: json.loads(line) for line in p.read_text().splitlines()}
                 for p in out.glob("*.jsonl")}
    items = {i["id"]: i for i in load_items(Path(args.data))[0]}
    mem = json.loads((out / "memory.json").read_text()) if (out / "memory.json").exists() else {}
    report = {"thresholds": THRESHOLDS, "bins": BINS, "models": {}}
    for path in sorted(out.glob("*.jsonl")):
        key = path.stem
        pages = [json.loads(line) for line in path.read_text().splitlines()]
        per_subset = {}
        for subset, keep in [("tulisan_tangan", lambda p: p["handwritten"]), ("semua", lambda p: True)]:
            words, page_rows, sig_words = [], [], []
            for p in filter(keep, pages):
                if p["finish_reason"] == "length":  # repetition loop pages are caught by another guard
                    continue
                lw = label_words(word_confidences(p["content"], p["tokens"]), items[p["id"]]["ref"])
                words += lw
                other = all_pages.get(PARTNER[key], {}).get(p["id"])
                bag = Counter(normalize(other["content"]).split()) if other else None
                sig_words += [(w, pr, ok, bool(bag is not None and bag[w] == 0), bool(re.search(r"[^\x00-\x7f]", w)))
                              for w, pr, ok in lw]
                sc = score(items[p["id"]]["ref"], items[p["id"]]["labels"], p["content"])
                probs = [math.exp(lp) for _, lp in p["tokens"]] or [1.0]
                page_rows.append({"id": p["id"], "category": p["category"], "word_f": sc["word_f"], "cer": sc["cer"],
                                  "mean_tok_p": statistics.mean(probs), "min_word_p": min((x[1] for x in lw), default=1.0),
                                  "low_words_09": sum(1 for x in lw if x[1] < 0.9), "n_words": len(lw),
                                  "errors": sum(1 for x in lw if not x[2])})
            n_err = sum(1 for _, _, ok in words if not ok)
            thr = []
            for t in THRESHOLDS:
                flagged = [x for x in words if x[1] < t]
                caught = sum(1 for x in flagged if not x[2])
                thr.append({"t": t, "flag_rate": len(flagged) / max(len(words), 1),
                            "error_recall": caught / max(n_err, 1),
                            "flag_precision": caught / max(len(flagged), 1),
                            "residual_error_rate": (n_err - caught) / max(len(words), 1)})
            bins = []
            for lo, hi in zip(BINS, BINS[1:]):
                b = [x for x in words if lo <= x[1] < hi]
                bins.append({"lo": lo, "hi": min(hi, 1.0), "n": len(b),
                             "accuracy": sum(1 for x in b if x[2]) / len(b) if b else None})
            err_p = [x[1] for x in words if not x[2]]
            ok_p = [x[1] for x in words if x[2]]
            per_subset[subset] = {
                "n_words": len(words), "n_errors": n_err, "word_accuracy": 1 - n_err / max(len(words), 1),
                "median_p_correct": statistics.median(ok_p) if ok_p else None,
                "median_p_wrong": statistics.median(err_p) if err_p else None,
                "thresholds": thr, "bins": bins, "pages": page_rows,
                "partner": PARTNER[key] if PARTNER[key] in all_pages else None,
                "signals": signal_table(sig_words, n_err),
                "examples_wrong": sorted([(w, round(p, 4)) for w, p, ok in words if not ok], key=lambda x: x[1])[:12],
                "examples_confident_wrong": sorted([(w, round(p, 4)) for w, p, ok in words if not ok], key=lambda x: -x[1])[:8],
            }
        lat = [p["latency_s"] for p in pages]
        report["models"][key] = {"subsets": per_subset, "memory": mem.get(key),
                                 "latency_mean": statistics.mean(lat), "pages": len(pages),
                                 "truncated": sum(1 for p in pages if p["finish_reason"] == "length")}
        hw = per_subset["tulisan_tangan"]
        print(f"{key}: words={hw['n_words']} err={hw['n_errors']} p_ok={hw['median_p_correct']} "
              f"p_err={hw['median_p_wrong']}")
        for r in hw["thresholds"]:
            print(f"   t<{r['t']:<6} flag {r['flag_rate']:6.1%}  catch {r['error_recall']:6.1%}  prec {r['flag_precision']:6.1%}")
    (out / "confidence_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "analyze"])
    ap.add_argument("--model", choices=list(MODELS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", default=str(DEFAULT_DATA))
    ap.add_argument("--max-side", type=int, default=1600)
    ap.add_argument("--limit", type=int)
    args = ap.parse_args()
    run(args) if args.cmd == "run" else analyze(args)


if __name__ == "__main__":
    main()
