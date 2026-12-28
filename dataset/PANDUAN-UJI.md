# Panduan uji dengan halaman asli

Tujuan: mengukur akurasi Pola 1 dan Pola 2 pada tulisan tangan sungguhan. Penjelasan lengkap format label ada di [README.md](README.md).

Mulai dari 2–3 foto per jenis buku. Kalau alurnya sudah nyaman, lanjutkan sampai 10–15 per jenis.

## 1. Tulis dan foto

- [ ] Tulis halaman dengan **data karangan**, bukan data orang sungguhan.
- [ ] Minta 2–4 orang menulis; variasikan tinta, kerapian, singkatan, dan coretan.
- [ ] Untuk logbook, buat baris dengan paraf dan baris tanpa paraf.
- [ ] Sertakan kolom kosong dan kolom yang diisi "-".
- [ ] Foto seperti petugas di lapangan: cahaya ruangan, sedikit miring, ada bayangan.

## 2. Simpan foto

- [ ] Simpan di `dataset/fase0/`. Isi folder ini tidak ikut ke repo.
- [ ] Beri nama sesuai jenis buku:

| Jenis buku | Contoh nama |
| :-- | :-- |
| Logbook operasional | `logbook_01.heic` |
| Catatan kesehatan | `kesehatan_01.jpg` |
| Notulensi rapat | `notulensi_01.jpg` |

## 3. Buat draf label

Terminal 1:

```bash
./scripts/run_mac_server.sh
```

Terminal 2:

```bash
uv run python scripts/draft_labels.py
```

- [ ] Setiap foto punya `<id>.draft.json`. Di Mac, satu foto butuh sekitar 40 detik.

## 4. Cek setiap draf

- [ ] Buka foto dan `<id>.draft.json` berdampingan.
- [ ] Cocokkan **semua** isian di `expected` dengan foto, bukan hanya yang ada di `check`.
- [ ] Hapus tiap baris `check` yang sudah dicek sampai menjadi `"check": []`.
- [ ] Jadikan label:

```bash
uv run python scripts/draft_labels.py --accept logbook_01
```

Kalau ditolak karena melanggar aturan, padahal memang begitu tertulis di kertas, tambahkan `--force`.

## 5. Jalankan benchmark

Server model di terminal 1 harus masih berjalan.

```bash
uv run python scripts/bench.py --variants qwen3vl-4b glmocr+qwen3vl-4b
```

`qwen3vl-4b` adalah Pola 1, `glmocr+qwen3vl-4b` adalah Pola 2. Hasilnya ada di `runs/<waktu>/summary.md`.

## 6. Catat pengalaman

- [ ] Berapa menit untuk mengecek satu draf?
- [ ] Isian apa yang paling sering salah (paraf, jam, nama, angka)?
- [ ] Adakah kesalahan yang **tidak** muncul di `check`? Catat nama foto dan kolomnya.
