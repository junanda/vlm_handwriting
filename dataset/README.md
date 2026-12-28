# Dataset

| Folder | Isi | Dipakai untuk |
| :-- | :-- | :-- |
| `smoke/` | 3 halaman sintetis (font gaya tulisan tangan), dibuat oleh `scripts/make_synthetic_samples.py` | Mengecek pipeline berjalan. **Bukan** ukuran akurasi. |
| `fase0/` | 30–45 foto tulisan tangan asli (dummy) + ground truth | Bake-off model Fase 0 |

## Cara membuat sampel Fase 0

1. **Tulis tangan** halaman dummy di kertas asli (buku tulis bergaris / formulir cetak), dengan **data karangan, bukan data orang sungguhan**.
   - ±10–15 halaman per jenis: `logbook_operasional`, `notulensi_rapat`, `catatan_kesehatan`.
   - Variasikan penulis (minta 2–4 orang menulis), tinta (biru/hitam/pensil), kerapian, singkatan, dan coretan.
   - Masukkan juga 2–3 halaman yang **bukan** ketiga jenis itu (misal daftar belanja) untuk menguji kategori `lainnya`.
2. **Foto** dengan iPad dan HP Android seperti petugas akan memotret: cahaya lampu ruangan, sedikit miring, bayangan tangan. HEIC dari iPad langsung didukung.
3. Simpan sebagai `dataset/fase0/<id>.<jpg|heic|png>`, contohnya `logbook_01.heic`.
4. Buat ground truth `dataset/fase0/<id>.json` dengan isi **persis seperti yang tertulis** di kertas, dinormalisasi ke format skema (tanggal `YYYY-MM-DD`, jam `HH:MM`, kolom kosong/`-` → `null`):

```json
{
  "profile": "logbook_operasional",
  "expected": {
    "document_type": "logbook_harian_teknisi",
    "page_number_detected": 14,
    "header_context": { "tanggal": "2026-12-23", "lokasi_atau_unit": "...", "petugas_piket": "..." },
    "extracted_records": [
      { "jam": "08:30", "aktivitas_atau_temuan": "...", "status": "Normal", "tindak_lanjut": null, "paraf": true, "field_flags": [] }
    ]
  }
}
```

Contoh lengkap untuk ketiga profil ada di `smoke/*.json`.

> **Tips:** Lebih cepat bila Anda **menulis ground truth dulu** (ketik JSON-nya), lalu menyalinnya dengan tangan ke kertas. Halaman `lainnya` cukup diberi `"document_type": "lainnya"` dengan `header_context` berisi `null` dan `extracted_records: []`.

## Draf label dari model

Untuk foto yang sudah ada, model bisa mengisi draf supaya Anda tinggal mengoreksi:

```bash
./scripts/run_mac_server.sh                                  # terminal 1
uv run python scripts/draft_labels.py                        # terminal 2: semua foto tanpa label
uv run python scripts/draft_labels.py --accept logbook_01    # setelah dicek: draf menjadi label
```

1. Beri nama foto sesuai jenis bukunya (`logbook_01`, `kesehatan_01`, `notulensi_01`). Untuk nama lain, pakai `--profile`.
2. Buka `<id>.draft.json` di samping fotonya dan betulkan `expected`. Daftar `check` menunjukkan bagian yang dibaca berbeda oleh Pola 1 dan Pola 2 atau diragukan model. `ocr_text` berisi salinan teks dari GLM-OCR (Pola 2) sebagai pembanding.
3. Hapus tiap baris `check` yang sudah dicek sampai menjadi `[]`, lalu jalankan `--accept`.

`--accept` menolak draf yang belum selesai dicek, tidak sesuai skema, atau melanggar aturan proyek. Kalau isian yang melanggar aturan memang begitu tertulis di kertas, tambahkan `--force`. `bench.py` tidak membaca draf, dan label atau draf yang sudah ada tidak pernah ditimpa.

> **Penting:** kedua pembacaan bisa salah dengan cara yang sama, jadi cocokkan **semua** isian dengan foto, bukan hanya yang ada di `check`. Label yang mengikuti kesalahan model membuat model itu terlihat lebih akurat dari sebenarnya. Kalau bisa, ketik label untuk sebagian halaman tanpa melihat draf sebagai pembanding.

## Menjalankan benchmark

```bash
./scripts/run_mac_server.sh                      # terminal 1
uv run python scripts/bench.py                   # terminal 2: semua model × ukuran
uv run python scripts/bench.py --dataset dataset/smoke --sizes 1600   # smoke test
```

Hasil: `runs/<timestamp>/summary.md` (tabel) dan `results.jsonl` (detail per halaman, termasuk teks mentah bila JSON gagal).
