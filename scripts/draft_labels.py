"""Draft ground truth for dataset/fase0: the models fill it in, a person corrects it against the photo.

    uv run python scripts/draft_labels.py                          # draft every photo without a label
    uv run python scripts/draft_labels.py --profile logbook_operasional foto_01.jpg
    uv run python scripts/draft_labels.py --accept logbook_01      # checked: <id>.draft.json -> <id>.json

Each page is read with Pola 1 and Pola 2. The draft holds the Pola 1 reading; "check" lists where the two
differ and what a model was unsure about. Both can make the same mistake, so the first entry of "check" asks
for every field to be compared with the photo. Delete entries as you check them: --accept refuses a draft
that still has some, and bench.py ignores drafts, so model output never becomes ground truth unseen.

The profile comes from the file name (logbook_01, kesehatan_01, notulensi_01) or --profile.
Requires a running model server (scripts/run_mac_server.sh).
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.adapters.schema_registry import load_profiles  # noqa: E402
from app.adapters.vlm import VLMClient  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.domain.validator import diff_leaves, validate  # noqa: E402
from app.services.intake import UnsupportedImage, image_format  # noqa: E402
from app.services.pipeline import pola1, pola2  # noqa: E402

IMG_EXT = {".jpg", ".jpeg", ".png", ".heic"}
DRAFT = ".draft.json"
CHECK_ALL = "Cocokkan SEMUA isian dengan foto, juga yang tidak ada di daftar ini. Hapus baris ini setelah selesai."


class ServerDown(Exception):
    pass


def guess_profile(stem: str, names) -> str | None:
    """'logbook_01' -> 'logbook_operasional': the first word of the file name is a word of one profile name."""
    word = re.split(r"[_\-\s]", stem.lower())[0]
    found = [n for n in names if word in n.split("_")]
    return found[0] if len(found) == 1 else None


def label_of(envelope: dict, profile: dict) -> dict:
    """The envelope's data in ground-truth form. Flags are left out: they say what a model doubted."""
    header = profile["output_schema"]["properties"]["header_context"]["properties"]
    empty = {k: [] if v.get("type") == "array" else None for k, v in header.items()}
    return {
        "document_type": envelope["document_metadata"]["document_type"],
        "page_number_detected": envelope["document_metadata"]["page_number_detected"],
        "header_context": empty | (envelope["header_context"] or {}),
        "extracted_records": [dict(r, field_flags=[]) for r in envelope["extracted_records"] or []],
    }


def value_at(data, path: str):
    for key in re.findall(r"[^.\[\]]+", path):
        try:
            data = data[int(key)] if isinstance(data, list) else data[key]
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    return data


def draft_page(image: Path, profile: dict, s, make_reader=VLMClient) -> dict:
    once = profile | {"self_consistency": False}  # the two readings below are the comparison
    first, second = pola1(str(image), once, s, make_reader), pola2(str(image), once, s, make_reader)
    if first["quality"]["retryable"] or second["quality"]["retryable"]:
        raise ServerDown
    a, b = label_of(first, profile), label_of(second, profile)
    check = [CHECK_ALL]
    if second["pipeline"] == "pola2":
        check += [f"{p}: pembacaan kedua {json.dumps(value_at(b, p), ensure_ascii=False)}" if "(" not in p
                  else f"{p}: jumlah baris berbeda" for p in sorted(diff_leaves(a, b))
                  if "(" in p or value_at(a, p) != value_at(b, p)]  # 58.0 and 58 are the same weight
    else:
        check.append("Pembacaan kedua gagal, jadi draf ini tidak punya pembanding.")
    for env, name in ((first, "Pola 1"), (second, "Pola 2")):
        check += [f"{r} [{name}]" for r in env["document_metadata"]["review_reasons"]]
    return {"profile": profile["profile_name"], "check": check, "expected": a,
            "models": [first["model"], second["model"]], "ocr_text": second.get("ocr_text")}


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def accept(folder: Path, page_id: str, profiles: dict, force: bool = False) -> list[str]:
    """Turn a checked draft into a label. Returns the reasons it was refused; empty means done."""
    draft, label = folder / f"{page_id}{DRAFT}", folder / f"{page_id}.json"
    if label.exists():
        return [f"{label.name} sudah ada"]
    try:
        d = json.loads(draft.read_text(encoding="utf-8"))
        profile, expected, check = profiles[d["profile"]], d["expected"], d["check"]
    except FileNotFoundError:
        return [f"{draft.name} tidak ada"]
    except json.JSONDecodeError as e:
        return [f"{draft.name} bukan JSON yang benar: {e}"]
    except KeyError as e:
        return [f"{draft.name}: {e} tidak ada atau tidak dikenal"]
    if check:
        return [f"belum dicek: {c}" for c in check]
    issues = [i for i in validate(expected, profile).issues if i.severity == "error"]
    # A page may really break a rule or contain a "?", so those can be forced. The schema cannot.
    refused = [f"{i.path}: {i.message}" for i in issues if i.kind == "schema" or not force]
    if refused:
        return refused
    write_json(label, {"profile": d["profile"], "expected": expected})
    draft.unlink()
    return []


def main(argv: list[str] | None = None, make_reader=VLMClient) -> int:
    ap = argparse.ArgumentParser(description="Draf label untuk dataset Fase 0.")
    ap.add_argument("photos", nargs="*", help="nama file foto; bawaan: semua foto tanpa label")
    ap.add_argument("--dataset", type=Path, default=ROOT / "dataset" / "fase0")
    ap.add_argument("--profile", help="profil untuk foto yang namanya tidak menunjukkan jenis buku")
    ap.add_argument("--accept", nargs="+", metavar="ID", help="jadikan draf yang sudah dicek sebagai label")
    ap.add_argument("--force", action="store_true",
                    help="dengan --accept: terima isian yang melanggar aturan karena memang begitu tertulis")
    args = ap.parse_args(argv)
    s = get_settings()
    profiles = load_profiles(s.schemas_dir)
    if args.profile and args.profile not in profiles:
        ap.error(f"profil tidak dikenal: {args.profile}. Tersedia: {', '.join(profiles)}")

    if args.accept:
        failed = 0
        for page_id in args.accept:
            page_id = page_id.removesuffix(DRAFT)
            why = accept(args.dataset, page_id, profiles, args.force)
            failed += bool(why)
            print(f"{page_id}: " + ("BELUM diterima\n  - " + "\n  - ".join(why) if why else "menjadi label"))
        return 1 if failed else 0

    photos = [args.dataset / Path(p).name for p in args.photos] or sorted(
        p for p in args.dataset.glob("*") if p.suffix.lower() in IMG_EXT)
    made = failed = 0
    for photo in photos:
        target = photo.with_name(photo.stem + DRAFT)
        if photo.with_suffix(".json").exists() or target.exists():
            print(f"{photo.name}: dilewati, sudah punya label atau draf")
            continue
        if not photo.exists():
            print(f"{photo.name}: tidak ada di {args.dataset}")
            failed += 1
            continue
        name = args.profile or guess_profile(photo.stem, profiles)
        if name is None:
            print(f"{photo.name}: jenis buku tidak diketahui dari nama file; pakai --profile")
            failed += 1
            continue
        try:
            image_format(photo)
            draft = draft_page(photo, profiles[name], s, make_reader)
        except ServerDown:
            print(f"Server model tidak menjawab ({s.vlm_base_url}). Jalankan ./scripts/run_mac_server.sh dulu.")
            return 1
        except UnsupportedImage as e:
            print(f"{photo.name}: {e}")
            failed += 1
            continue
        write_json(target, draft)
        made += 1
        print(f"{photo.name}: {target.name}, {len(draft['check']) - 1} hal ditandai", flush=True)
    print(f"{made} draf dibuat. Cek tiap draf dengan fotonya, lalu --accept.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
