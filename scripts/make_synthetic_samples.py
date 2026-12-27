"""Render fake 'handwritten' pages (handwriting-style fonts on lined paper) with ground truth.

ONLY for smoke-testing the pipeline end to end. Font-rendered text is far easier than real
handwriting, so accuracy numbers on these pages say nothing about real-world accuracy.

    uv run python scripts/make_synthetic_samples.py            # -> dataset/smoke/
"""

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dataset" / "smoke"
FONTS = ["/System/Library/Fonts/Supplemental/Bradley Hand Bold.ttf", "/System/Library/Fonts/Noteworthy.ttc",
         "/System/Library/Fonts/MarkerFelt.ttc"]

SAMPLES = [
    ("smoke_logbook_01", "logbook_operasional", {
        "document_type": "logbook_harian_teknisi", "page_number_detected": 14,
        "header_context": {"tanggal": "2026-12-23", "lokasi_atau_unit": "Gardu Induk Mataram - Sektor B", "petugas_piket": "Ahmad Fauzi"},
        "extracted_records": [
            {"jam": "08:30", "aktivitas_atau_temuan": "Pengecekan suhu trafo utama 62°C, kondisi normal", "status": "Normal", "tindak_lanjut": None, "paraf": True, "field_flags": []},
            {"jam": "13:15", "aktivitas_atau_temuan": "Kabel sensor panel 3 kendur, dikencangkan ulang", "status": "Selesai", "tindak_lanjut": "Monitoring shift sore", "paraf": True, "field_flags": []},
            {"jam": "16:40", "aktivitas_atau_temuan": "Lampu indikator PMT 2 mati", "status": "Proses", "tindak_lanjut": "Ganti lampu besok pagi", "paraf": False, "field_flags": []},
        ]}),
    ("smoke_kesehatan_01", "catatan_kesehatan", {
        "document_type": "catatan_pemeriksaan_berkala", "page_number_detected": 12,
        "header_context": {"nama_subjek": "Siti Aminah", "nomor_registrasi": "REG-2026-0891"},
        "extracted_records": [
            {"tanggal_periksa": "2026-12-06", "keluhan": "Batuk pilek", "tekanan_darah": "120/80", "berat_badan_kg": 58.0, "tindakan_dan_terapi": "Paracetamol 3x1, banyak minum air", "pemeriksa": "dr. Hasan", "field_flags": []},
            {"tanggal_periksa": "2026-12-20", "keluhan": "Pusing ringan", "tekanan_darah": "110/70", "berat_badan_kg": 58.5, "tindakan_dan_terapi": "Suplemen 1x1, istirahat cukup", "pemeriksa": "Bd. Rina", "field_flags": []},
        ]}),
    ("smoke_notulensi_01", "notulensi_rapat", {
        "document_type": "notulensi_rapat", "page_number_detected": 3,
        "header_context": {"judul_rapat": "Evaluasi Program Posyandu Desember", "tanggal": "2026-12-18", "tempat": "Balai Desa Sukamaju",
                           "pemimpin_rapat": "Pak Kades Suryadi", "notulis": "Dewi Lestari", "peserta": ["Bu Bidan Rina", "Kader Posyandu", "Perangkat Desa"]},
        "extracted_records": [
            {"jenis": "pembahasan", "isi": "Kehadiran balita turun 15% dibanding bulan lalu", "pic": None, "tenggat": None, "field_flags": []},
            {"jenis": "keputusan", "isi": "Jadwal posyandu dipindah ke hari Sabtu pagi", "pic": None, "tenggat": None, "field_flags": []},
            {"jenis": "tindak_lanjut", "isi": "Sosialisasi jadwal baru lewat grup WA RT", "pic": "Dewi Lestari", "tenggat": "2026-12-28", "field_flags": []},
        ]}),
]


def id_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)}/{int(m)}/{y}"


def page_lines(profile: str, e: dict) -> list[str]:
    h = e["header_context"]
    if profile == "logbook_operasional":
        lines = [f"LOGBOOK HARIAN TEKNISI            Hal. {e['page_number_detected']}",
                 f"Tanggal : {id_date(h['tanggal'])}", f"Lokasi  : {h['lokasi_atau_unit']}", f"Petugas : {h['petugas_piket']}", ""]
        for r in e["extracted_records"]:
            lines += [f"{r['jam']}  {r['aktivitas_atau_temuan']}",
                      f"        Status: {r['status']}   TL: {r['tindak_lanjut'] or '-'}   Paraf: {'~/~' if r['paraf'] else ''}"]
    elif profile == "catatan_kesehatan":
        lines = [f"CATATAN PEMERIKSAAN BERKALA        Hal. {e['page_number_detected']}",
                 f"Nama : {h['nama_subjek']}", f"No. Reg : {h['nomor_registrasi']}", ""]
        for r in e["extracted_records"]:
            bb = f"{r['berat_badan_kg']:g}".replace(".", ",")
            lines += [f"{id_date(r['tanggal_periksa'])}  Keluhan: {r['keluhan']}",
                      f"    TD {r['tekanan_darah']}  BB {bb} kg", f"    Th/: {r['tindakan_dan_terapi']}", f"    Pemeriksa: {r['pemeriksa']}"]
    else:
        lines = [f"NOTULEN RAPAT                       Hal. {e['page_number_detected']}",
                 f"Acara : {h['judul_rapat']}", f"Tgl : {id_date(h['tanggal'])}   Tempat: {h['tempat']}",
                 f"Pimpinan: {h['pemimpin_rapat']}   Notulis: {h['notulis']}", f"Hadir: {', '.join(h['peserta'])}", ""]
        label = {"pembahasan": "Bahasan", "keputusan": "Keputusan", "tindak_lanjut": "Tindak lanjut"}
        for r in e["extracted_records"]:
            extra = f" (PIC {r['pic']}, s/d {id_date(r['tenggat'])})" if r["pic"] else ""
            lines.append(f"- {label[r['jenis']]}: {r['isi']}{extra}")
    return lines


def render(lines: list[str], font_path: str, seed: int) -> Image.Image:
    rnd = random.Random(seed)
    W, H, lh = 1700, 2200, 74
    img = Image.new("RGB", (W, H), (250, 248, 240))
    d = ImageDraw.Draw(img)
    for y in range(180, H - 80, lh):
        d.line([(60, y + 52), (W - 60, y + 52)], fill=(170, 190, 220), width=2)
    d.line([(150, 0), (150, H)], fill=(220, 150, 150), width=2)
    font = ImageFont.truetype(font_path, 42)
    y = 180
    for line in lines:
        x = 170 + rnd.randint(-6, 6)
        d.text((x, y + rnd.randint(-4, 4)), line, font=font, fill=(25, 35, 110))
        y += lh
    img = img.rotate(rnd.uniform(-2.5, 2.5), expand=True, fillcolor=(90, 90, 90))
    return img.filter(ImageFilter.GaussianBlur(0.6))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for i, (sid, profile, expected) in enumerate(SAMPLES):
        render(page_lines(profile, expected), FONTS[i % len(FONTS)], seed=i).save(OUT / f"{sid}.jpg", quality=88)
        (OUT / f"{sid}.json").write_text(json.dumps({"profile": profile, "expected": expected}, ensure_ascii=False, indent=2), encoding="utf-8")
        print("wrote", OUT / f"{sid}.jpg")


if __name__ == "__main__":
    main()
