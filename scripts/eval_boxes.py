"""How often the box of a field is where the text is, on pages whose text positions are known.

    uv run python scripts/eval_boxes.py                 # needs the VLM server (VLM_BASE_URL)
    uv run python scripts/eval_boxes.py --show DIR      # also draws the boxes: green = truth, red = model

Three sets. Only the first one is real handwriting:
  foto     Kaggle Appen notes and whiteboards
  tabel    generated logbook tables in handwriting fonts: repeated values, dates written the Indonesian way
  buku     generated pages of the three projects (make_synthetic_samples.py): tilted, with labels, several lines per record
Each is scored with the right text and with about one character in five misread. Fields whose text is not on the
page are added to the tables; any box for them is a guess.

"menunjuk benar": the box covers its own text more than any other text on the page.
"""

import argparse
import json
import math
import random
import statistics
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.adapters.vlm import VLMClient  # noqa: E402
from app.domain.location import Target, _text, locate, pieces  # noqa: E402
from scripts.make_synthetic_samples import SAMPLES, id_date, page_lines  # noqa: E402

PHOTOS = ROOT / "dataset/training/appen_indonesian_ocr/IMG_OCR_IND_CN"
FONTS = ["/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", "/System/Library/Fonts/Noteworthy.ttc",
         "/System/Library/Fonts/MarkerFelt.ttc"]
LOOKALIKE = dict(zip("0156789aegilnorstu", "6718017oqqllmanfrlo"))
WORK = ["Cek suhu trafo", "Cek level oli", "Bersihkan panel", "Kencangkan baut", "Ganti lampu", "Cek tekanan gas",
        "Catat beban", "Cek kebocoran", "Uji alarm"]


def misread(text: str, rnd: random.Random) -> str:
    """About one character in five read as another one, at least one."""
    chars = list(text)
    spots = [i for i, c in enumerate(chars) if c.lower() in LOOKALIKE] or list(range(len(chars)))
    for i in rnd.sample(spots, min(len(spots), max(1, len(chars) // 5))):
        chars[i] = LOOKALIKE.get(chars[i].lower(), "?")
    return "".join(chars)


def photo_pages():
    for group in ("NOTES", "WHITEBOARD (BLACKBOARD)"):
        for file in sorted((PHOTOS / group).glob("*.json")):
            d = json.loads(file.read_text())
            labels = [s["label"].strip() for s in d["shapes"]]
            truth, asked = {}, []
            for s in d["shapes"]:
                text = s["label"].strip()
                if text == "###" or labels.count(text) > 1 or len(asked) == 20:
                    continue
                xs, ys = zip(*s["points"])
                t = Target(f"t{len(asked)}", "teks", text)
                asked.append(t)
                truth[t.path] = (min(xs) / d["imageWidth"], min(ys) / d["imageHeight"],
                                 max(xs) / d["imageWidth"], max(ys) / d["imageHeight"])
            yield file.stem[-6:], file.parent / Path(d["imagePath"]).name, asked, truth


def table_page(seed: int, folder: Path):
    rnd = random.Random(seed)
    font = ImageFont.truetype(FONTS[seed % 3], 34)
    img = Image.new("RGB", (1500, 1900), (250, 248, 240))
    d = ImageDraw.Draw(img)
    asked, truth = [], {}

    def write(x, y, shown, target=None):
        d.text((x, y), shown, font=font, fill=(25, 35, 110))
        if target:
            asked.append(target)
            box = d.textbbox((x, y), shown, font=font)
            truth[target.path] = (box[0] / 1500, box[1] / 1900, box[2] / 1500, box[3] / 1900)

    write(90, 90, "Tanggal :")
    write(260, 90, f"{seed + 3}/12/2026", Target("h.tanggal", "tanggal", f"2026-12-{seed + 3:02}"))
    write(90, 150, "Petugas :")
    write(260, 150, "Ahmad Fauzi", Target("h.petugas", "petugas_piket", "Ahmad Fauzi"))
    for x, name in ((90, "Jam"), (240, "Aktivitas"), (720, "Status"), (980, "Tindak lanjut")):
        write(x, 250, name)
    for r in range(8):
        y = 330 + r * 90 + rnd.randint(-8, 8)
        d.line([(60, 315 + r * 90), (1440, 315 + r * 90)], fill=(170, 190, 220), width=2)
        for x, key, text in ((90, "jam", f"{7 + r:02}:{rnd.choice(['00', '15', '30'])}"),
                             (240, "aktivitas_atau_temuan", rnd.choice(WORK[:4]) if r % 2 else rnd.choice(WORK)),
                             (720, "status", rnd.choice(["Normal", "Normal", "Selesai"])),
                             (980, "tindak_lanjut", rnd.choice(["Pantau", "Pantau", "-", "Lapor"]))):
            write(x, y, text, None if text == "-" else Target(f"r{r}.{key}", key, text, r))
    path = folder / f"table-{seed}.jpg"
    img.save(path, quality=88)
    return f"tabel {seed}", path, asked, truth


def book_page(n: int, folder: Path):
    """A page of make_synthetic_samples.py, written again to know where each value stands."""
    name, profile, e = SAMPLES[n]
    schema = json.loads((ROOT / "schemas" / f"{profile}.json").read_text())["output_schema"]["properties"]
    rnd, font, w, h = random.Random(n), ImageFont.truetype(FONTS[n % 3], 42), 1700, 2200
    img = Image.new("RGB", (w, h), (250, 248, 240))
    d = ImageDraw.Draw(img)
    angle = [2.0, -1.5, 2.5][n]
    turned = img.rotate(angle, expand=True)
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))

    def box(x1, y1, x2, y2):
        spots = [((x - w / 2) * cos + (y - h / 2) * sin + turned.width / 2,
                  -(x - w / 2) * sin + (y - h / 2) * cos + turned.height / 2)
                 for x, y in ((x1, y1), (x2, y1), (x1, y2), (x2, y2))]
        xs, ys = zip(*spots)
        return min(xs) / turned.width, min(ys) / turned.height, max(xs) / turned.width, max(ys) / turned.height

    wanted = [Target(f"h.{k}", k, _text(v, schema["header_context"]["properties"][k]))
              for k, v in e["header_context"].items()]
    columns = schema["extracted_records"]["items"]["properties"]
    wanted += [Target(f"r{i}.{k}", k, _text(v, columns[k]), i)
               for i, r in enumerate(e["extracted_records"]) for k, v in r.items() if k != "field_flags"]
    asked, truth, from_line = [], {}, 0
    lines, y = page_lines(profile, e), 180
    tops = []
    for line in lines:
        x, top = 170 + rnd.randint(-6, 6), y + rnd.randint(-4, 4)
        tops.append((x, top))
        d.text((x, top), line, font=font, fill=(25, 35, 110))
        y += 74
    for t in wanted:
        shown = t.text
        if len(shown) == 10 and shown[4] == "-":
            shown = id_date(shown)
        elif t.field == "berat_badan_kg":
            shown = f"{float(shown):g}".replace(".", ",")
        at = next((i for i in range(from_line if t.row is not None else 0, len(lines)) if shown and shown in lines[i]), None)
        if at is None:
            continue
        if t.row is not None:
            from_line = at
        (x, top), before = tops[at], lines[at][:lines[at].index(shown)]
        left = x + font.getlength(before)
        up, down = d.textbbox((x, top), shown, font=font)[1::2]
        asked.append(t)
        truth[t.path] = box(left, up, left + font.getlength(shown), down)
    path = folder / f"{name}.jpg"
    img.rotate(angle, expand=True, fillcolor=(90, 90, 90)).save(path, quality=88)
    return f"buku {n}", path, asked, truth


def overlap(a, b) -> float:
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


class Score:
    def __init__(self):
        self.total = self.boxes = self.right = self.centred = 0

    def add(self, got: dict, truth: dict) -> str:
        before = self.right
        for path, box in truth.items():
            self.total += 1
            if b := got.get(path):
                self.boxes += 1
                shares = {p: overlap(b, other) for p, other in truth.items()}
                self.right += shares[path] > 0 and shares[path] == max(shares.values())
                x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                self.centred += box[0] <= x <= box[2] and box[1] <= y <= box[3]
        return f"{self.right - before}/{len(truth)}"

    def __str__(self):
        n = max(1, self.total)
        return (f"menunjuk benar {self.right / n:.0%} dari {self.total} isian; salah tunjuk {(self.boxes - self.right) / n:.0%}; "
                f"tanpa kotak {(n - self.boxes) / n:.0%}; titik tengah di dalam tulisan {self.centred / n:.0%}")


def draw(show: Path, name: str, image: Path, got: dict, truth: dict) -> None:
    img = ImageOps.exif_transpose(Image.open(image)).convert("RGB")
    d = ImageDraw.Draw(img)
    for colour, found in (("green", truth), ("red", got)):
        for b in found.values():
            d.rectangle([b[0] * img.width, b[1] * img.height, b[2] * img.width, b[3] * img.height],
                        outline=colour, width=max(3, img.width // 400))
    img.thumbnail((1200, 1200))
    img.save(show / f"{name}.png")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", type=Path)
    ap.add_argument("--tables", type=int, default=5)
    ap.add_argument("--answers", type=Path, help="folder with the model's answers: read when there, else written")
    a = ap.parse_args()
    for folder in (a.show, a.answers):
        if folder:
            folder.mkdir(parents=True, exist_ok=True)
    client, scores, seconds, guesses, absent = VLMClient(), {}, [], 0, 0

    with tempfile.TemporaryDirectory() as tmp:
        sets = {"foto": list(photo_pages()), "tabel": [table_page(n, Path(tmp)) for n in range(a.tables)],
                "buku": [book_page(n, Path(tmp)) for n in range(len(SAMPLES))]}
        for kind, group in sets.items():
            for n, (name, image, asked, truth) in enumerate(group):
                kept = a.answers / f"{kind}-{n}.txt" if a.answers else None
                if kept and kept.exists():
                    answer = kept.read_text()
                else:
                    r = client.find_writing(str(image))
                    answer = r.content
                    seconds.append(r.latency_s)
                    if r.error:
                        print(f"  {name}: {r.error}")
                    if kept:
                        kept.write_text(answer)
                found, rnd, line = pieces(answer), random.Random(n), []
                for how in ("benar", "salah baca"):
                    ask = asked if how == "benar" else [Target(t.path, t.field, misread(t.text, rnd), t.row) for t in asked]
                    extra = [Target("x1", "lokasi_atau_unit", "Gardu Induk Mataram"),
                             Target("x2", "paraf", "Budi Santoso", 2)] if kind == "tabel" else []
                    got = locate(ask + extra, found)
                    absent += len(extra)
                    guesses += sum(t.path in got for t in extra)
                    line.append(f"teks {how} {scores.setdefault((kind, how), Score()).add(got, truth)}")
                    if a.show:
                        draw(a.show, f"{name}-{how}".replace(" ", "_"), image, got, truth)
                print(f"{name:9} {len(found):3} tulisan ditemukan; {'; '.join(line)}", flush=True)
    print()
    for (kind, how), score in scores.items():
        print(f"{kind}, teks {how:10} {score}")
    print(f"teks yang tidak ada di foto: {guesses} dari {absent} diberi kotak")
    if seconds:
        print(f"waktu per halaman: median {statistics.median(seconds):.0f} s, paling lama {max(seconds):.0f} s")


if __name__ == "__main__":
    main()
