# Laporan Pengujian OCR: Dataset Kaggle Appen Indonesia

**Tanggal:** 27 Desember 2026
**Run:** `runs/kaggle-20261227-160958/` (hasil mentah per halaman di `results.jsonl`)
**Skrip:** `scripts/eval_kaggle_ocr.py`
**Mesin:** MacBook Pro M1 Pro 32 GB, mlx-vlm 0.8.6, server lokal (offline), temperature 0, sisi gambar maks. 1600 px

## Ringkasan

- **Akurasi baca ketiga model setara.** Untuk tulisan tangan, akurasi karakter 94,7–95,4% dan word F1 93–95%. Selisih antarmodel lebih kecil dari noise data uji (n = 10 halaman tulisan tangan).
- **Kecepatan sangat berbeda.** GLM-OCR rata-rata **5 detik/halaman** untuk tulisan tangan dan 7,8 detik untuk semua dokumen. Qwen3-VL-4B 6,6 / 13,7 detik, Qwen2.5-VL-7B 12,3 / 19,7 detik.
- **Ada satu kegagalan yang sama di ketiga model.** Pada satu dokumen dagang yang padat, model mengulang kalimat terus sampai batas token (*repetition loop*). Ini perlu penjaga di pipeline (lihat Rekomendasi).
- **Implikasi untuk keputusan D1/D2:** hasil ini mendukung **Pola 2 (GLM-OCR → LLM teks)** sebagai jalur cepat dan jalur CPU. Pemilihan model akhir tetap menunggu uji ekstraksi skema dengan foto dummy proyek (`dataset/fase0/`).

## 1. Apa yang diuji (dan yang tidak)

Dataset ini hanya punya label teks per baris (format LabelMe), tanpa JSON skema. Jadi yang diukur adalah **tahap membaca teks**:

- **Yang diuji:** transkripsi seluruh halaman, dibandingkan dengan gabungan label baris. Ini tahap 1 Pola 2, dan juga kemampuan dasar yang menentukan mutu Pola 1.
- **Yang tidak diuji:** klasifikasi dokumen, pengisian field skema, validator, dan self-consistency. Semua itu menunggu foto dummy proyek.

Prompt per model:
- **GLM-OCR:** prompt resminya, `Text Recognition:`.
- **Qwen:** instruksi transkripsi apa adanya, baris per baris, dalam bahasa Indonesia.

## 2. Validasi dataset

| Pemeriksaan | Hasil |
| :-- | :-- |
| Jumlah halaman | 55 (11 kategori × 5) |
| Gambar hilang / label kosong | 0 |
| Label baris terbaca | 1.640, total ±41.600 karakter |
| Label `###` (tak terbaca) | 34, dikeluarkan dari referensi |
| Halaman tulisan tangan | 10 (NOTES 5, WHITEBOARD 5); 45 lainnya cetak |
| Ukuran gambar (sisi terpanjang) | 542–5.852 px, median 1.470 px |

Temuan kualitas label:
- **Ada huruf "kembar" Unicode.** Label memakai huruf Cyrillic/Yunani yang mirip huruf Latin, misalnya "Tujuaп" dengan п Cyrillic, serta tanda kutip miring dan angka superskrip. Model yang membaca benar ("Tujuan") tetap dihitung salah, sehingga skor sedikit lebih rendah dari kenyataan.
- **Label mengikuti ejaan baku, bukan bentuk huruf penulis.** Contoh: penulis menulis huruf *a* yang mirip *o*. Label tertulis "akan", sedangkan model membaca "okon". Untuk proyek kita, kebijakan ini perlu ditetapkan di panduan ground truth: tulis yang *dimaksud* atau yang *tertulis*.
- **Data dummy belum tentu aman.** Dataset ini berisi KTP dan polis asuransi yang tampak seperti data asli. Semua pemrosesan berjalan lokal dan hasil mentah berada di `runs/`, yang tidak di-commit. Laporan ini sengaja tidak mengutip isinya.

## 3. Metrik

Teks dinormalisasi dulu: huruf kecil, markup dan tanda baca dibuang, spasi dirapikan.

| Metrik | Arti |
| :-- | :-- |
| Akurasi karakter (1 − CER) | Jarak Levenshtein terhadap referensi, dengan urutan baca dihitung. Ikut turun kalau urutan baris berbeda, misalnya pada tabel. |
| CER median | Kesalahan karakter halaman "tipikal", tidak terpengaruh satu halaman gagal |
| Word F1 / presisi / recall | Kecocokan kata tanpa memperhatikan urutan. Presisi rendah berarti model mengarang teks; recall rendah berarti teks terlewat. |
| Baris ditemukan | Persentase label baris yang muncul di output (kemiripan fuzzy ≥ 90) |
| Detik/hal | Latensi per halaman setelah model di-warmup. Halaman warmup tidak dihitung dalam rata-rata. |

## 4. Hasil

### 4.1 Keseluruhan

| Model | Subset | n | Akurasi karakter | CER median | Word F1 | Presisi | Recall | Baris ditemukan | Detik/hal (rata2 / median / maks) | Token/detik | Terpotong |
| :-- | :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| GLM-OCR (8bit) | tulisan tangan | 10 | 94,7% | 2,7% | **94,6%** | 95,5% | 93,7% | 92,9% | **5,1** / 4,3 / 13,4 | 18,4 | 0 |
| Qwen3-VL-4B (4bit) | tulisan tangan | 10 | 95,0% | **1,2%** | 93,4% | 94,0% | 93,0% | 94,2% | 6,6 / 5,9 / 14,3 | 12,6 | 0 |
| Qwen2.5-VL-7B (4bit) | tulisan tangan | 10 | **95,4%** | **1,2%** | 94,0% | 95,0% | 93,1% | **95,9%** | 12,3 / 11,5 / 23,3 | 6,3 | 0 |
| GLM-OCR (8bit) | cetak | 45 | 87,3% | 5,1% | 94,2% | 95,0% | 93,8% | 93,9% | **8,4** / 7,0 / 40,0 | 54,7 | 1 |
| Qwen3-VL-4B (4bit) | cetak | 45 | 86,9% | 4,6% | 93,4% | 94,9% | 92,9% | 92,7% | 15,3 / 14,0 / 82,6 | 27,3 | 1 |
| Qwen2.5-VL-7B (4bit) | cetak | 45 | 86,4% | 4,7% | 94,2% | 95,7% | 93,4% | 93,6% | 21,3 / 17,7 / 140,1 | 19,3 | 1 |
| GLM-OCR (8bit) | semua | 55 | 88,7% | 3,6% | 94,3% | 95,1% | 93,8% | 93,7% | **7,8** / 6,6 / 40,0 | 50,3 | 1 |
| Qwen3-VL-4B (4bit) | semua | 55 | 88,4% | 2,7% | 93,4% | 94,7% | 92,9% | 93,0% | 13,7 / 10,3 / 82,6 | 26,0 | 1 |
| Qwen2.5-VL-7B (4bit) | semua | 55 | 88,1% | 2,8% | 94,2% | 95,6% | 93,4% | 94,0% | 19,7 / 15,9 / 140,1 | 17,8 | 1 |

Cara membaca tabel ini:
- **Akurasi karakter turun karena satu halaman gagal.** Rata-rata untuk dokumen cetak terseret oleh satu halaman yang terpotong (CER > 400%). Tanpa halaman itu, CER rata-rata semua dokumen 11,3% (GLM-OCR), 11,6% (Qwen3-VL-4B), dan 11,9% (Qwen2.5-VL-7B).
- **Sisa CER sebagian besar soal urutan, bukan salah baca.** Pada tabel, nota, dan formulir, model membaca kolom dalam urutan yang berbeda dari label. Word F1 tetap di atas 90% di semua kategori. CER median 1–5% menggambarkan halaman tipikal.

### 4.2 Per kategori (Word F1 / CER / detik rata-rata)

| Kategori | GLM-OCR | Qwen3-VL-4B | Qwen2.5-VL-7B |
| :-- | --: | --: | --: |
| **NOTES** (tulisan tangan) | 97% / 2% / 7 | 97% / 5% / 9 | 98% / 4% / 16 |
| **WHITEBOARD** (tulisan tangan) | 92% / 8% / 3 | 90% / 5% / 4 | 90% / 5% / 9 |
| FORMS | 98% / 15% / 4 | 85% / 20% / 8 | 89% / 18% / 11 |
| BILLS | 93% / 24% / 8 | 93% / 25% / 18 | 94% / 27% / 21 |
| TRADE DOCUMENTS | 94% / 19% / 15 | 90% / 24% / 27 | 93% / 22% / 47 |
| IDENTITY CARDS | 90% / 16% / 6 | 90% / 16% / 10 | 92% / 20% / 14 |
| BADGES AND PASSES | 92% / 19% / 9 | 90% / 20% / 17 | 91% / 22% / 16 |
| NEWSPAPERS | 87% / 15% / 5 | 94% / 14% / 10 | 91% / 14% / 16 |
| CONTRACTS | 98% / 4% / 13 | 99% / 1% / 19 | 99% / 1% / 26 |
| PAPERS | 98% / 3% / 4 | 99% / 0% / 6 | 100% / 0% / 12 |
| BOOK CONTENTS OR COVERS | 98% / 2% / 12 | 99% / 0% / 23 | 98% / 1% / 28 |

**Kategori formulir paling relevan untuk logbook dan rekam medis.** Di sini GLM-OCR jelas unggul: word F1 98% berbanding 85–89%, dan 2–3× lebih cepat. Model ini memang dilatih untuk tata letak dokumen dan tabel.

### 4.3 Waktu total dan proyeksi

| Model | Total 55 halaman | p90 detik/hal | Proyeksi 200 hal/hari (M1, serial) |
| :-- | --: | --: | --: |
| GLM-OCR | 7,1 menit | 12,9 | ±26 menit |
| Qwen3-VL-4B | 12,6 menit | 22,4 | ±46 menit |
| Qwen2.5-VL-7B | 18,0 menit | 27,9 | ±66 menit |

- **Angka ini hanya untuk tahap membaca.** Pola 2 masih menambah tahap pemetaan ke skema oleh LLM teks, sekitar 5–10 detik/halaman menurut smoke test. Pola 1 juga lebih lambat karena outputnya JSON terstruktur.
- **Semua model mampu menangani 200 halaman/hari di M1, bahkan di Mac dev.** Di server GPU 16 GB (Lampiran D.5) dengan vLLM dan batching, waktunya akan jauh lebih singkat.

## 5. Analisis kesalahan

**Tulisan tangan.** Sebagian besar kesalahan berasal dari bentuk huruf yang ambigu, bukan dari model yang mengarang teks:
- *a* terbaca *o*: "akan" → "okon", "yang" → "yong", "mengutarakan" → "mengutorakan". Huruf *a* penulis memang bulat tertutup.
- *h* terbaca *n*: "kehidupan" → "kenidupan".
- Beda format, bukan salah baca: "Rp 8000" ditulis "8 000", "milk shake" ditulis "milkshake".
- Karena label noise (huruf Cyrillic dalam "Tujuaп"), setiap model kehilangan satu kata meskipun membacanya benar.

Pelajaran untuk proyek: kesalahan *a*/*o* dan *h*/*n* sangat berbahaya untuk nama, obat, dan kode. Ini mendukung keputusan D11, yaitu self-consistency dan flag '?' untuk domain kesehatan, plus kamus domain (daftar obat dan nama lokasi) untuk koreksi.

**Repetition loop (1 halaman, ketiga model).** Pada satu ringkasan polis asuransi yang padat dan berlatar ramai, ketiga model mulai mengulang satu kalimat tanpa henti sampai batas 4.096 token:
- Latensi naik menjadi 40 detik (GLM-OCR), 83 detik (Qwen3-VL-4B), dan 140 detik (Qwen2.5-VL-7B).
- Outputnya tidak berguna.
- Pipeline sudah menandainya (`finish_reason=length`), jadi halaman tidak lolos diam-diam. Tetapi waktu tetap terbuang.

**Halaman lemah lainnya (word F1 < 80%).**
- Satu nota (ketiga model).
- Satu KTP (ketiga model).
- Dua sampai tiga formulir (Qwen).
- Satu papan tulis bergambar (Qwen).

## 6. Rekomendasi (untuk Anda putuskan)

| # | Rekomendasi | Alasan |
| :-- | :-- | :-- |
| K1 | Jadikan **GLM-OCR** pembaca utama Pola 2 dan kandidat terkuat untuk server tanpa GPU | Akurasi setara, 1,7–2,5× lebih cepat, unggul jelas di formulir |
| K2 | Tetap uji **Qwen3-VL-4B** untuk Pola 1, keputusan setelah uji skema dengan foto dummy | CER median tulisan tangan terbaik (setara 7B) dan 1,4–1,9× lebih cepat dari 7B |
| K3 | **Qwen2.5-VL-7B** cukup sebagai pembanding, bukan default | Keunggulannya tipis (+0,4–0,7% akurasi karakter), biayanya 2× waktu |
| K4 | Tambahkan **penjaga repetition loop**: batasi `max_tokens` sesuai ukuran halaman, deteksi baris berulang di output, lalu hentikan dan tandai untuk review. Opsional: `repetition_penalty` ringan | Mencegah satu halaman menghabiskan 1–2 menit kerja server |
| K5 | Dalam panduan ground truth, tetapkan aturan bahwa **label = teks yang dimaksud penulis**, dan normalisasi huruf kembar Unicode saat scoring | Agar skor benchmark mencerminkan mutu sebenarnya |
| K6 | Siapkan **kamus domain** (nama obat, satuan dosis, lokasi) untuk koreksi pasca-OCR di profil kesehatan | Kesalahan *a/o*, *h/n*, dan *1/l* adalah pola utama |

## 7. Keterbatasan

- **Sampel kecil.** Hanya 10 halaman tulisan tangan. Beda di bawah ±3% antarmodel belum bermakna secara statistik.
- **Bukan dokumen proyek.** Tulisan tangannya rapi, dari catatan siswa dan papan menu, bukan formulir lapangan yang ditulis tergesa-gesa.
- **Hanya satu resolusi (1600 px) dan satu prompt per model.** Belum ada uji resolusi lain atau variasi prompt.
- **Tahap ekstraksi skema belum diuji.** Itu tujuan utama Fase 0 dan menunggu `dataset/fase0/`.
- **Waktu diukur di Mac dev, satu permintaan dalam satu waktu.** Belum ada uji di server Ubuntu.

## Cara mengulang

```bash
./scripts/run_mac_server.sh                         # terminal 1
uv run python scripts/download_handwriting_data.py  # sekali
uv run python scripts/eval_kaggle_ocr.py            # ±40 menit, 3 model
uv run python scripts/eval_kaggle_ocr.py --models glm-ocr --max-side 1280   # variasi
```

## 8. Lanjutan: confidence dan HITL (run `runs/conf-20261227/`)

Versi web dengan grafik dan diagram arsitektur ada di `reports/web/ocr-eval.html`, dibangun ulang dengan `scripts/build_report_page.py`.

**Memori puncak server:** GLM-OCR 4,3 GB, Qwen3-VL-4B 5,8 GB, Qwen2.5-VL-7B 8,3 GB.

**Confidence per kata (tulisan tangan):**
- Kata yang benar hampir selalu punya confidence 1,0. Median confidence kata yang salah: 0,69 (GLM-OCR), 0,78 (Qwen3-VL-4B), 0,75 (Qwen2.5-VL-7B).
- **Nilai logprob di mlx-vlm kasar.** GLM-OCR hanya punya 26 nilai berbeda, Qwen3-VL-4B 16, dan Qwen2.5-VL-7B 150. Akibatnya ambang 0,9 sampai 0,999 memberi hasil yang sama untuk dua model pertama. Ini perlu dicek ulang di vLLM.

**Kesalahan yang tertangkap vs persentase kata yang dicek (tulisan tangan):**

| Model utama | conf < 0,9 saja | conf < 0,7 atau beda dengan model kedua |
| :-- | --: | --: |
| GLM-OCR (+ Qwen3-VL-4B sebagai pembanding) | 69% tertangkap, 21% kata dicek | 85% tertangkap, 12% kata dicek |
| Qwen3-VL-4B (+ GLM-OCR sebagai pembanding) | 59% tertangkap, 12% kata dicek | 76% tertangkap, 9% kata dicek |

Kesalahan yang tetap lolos kebanyakan noise label ("tujuan" yang ditulis dengan huruf Cyrillic) atau huruf penulis yang memang ambigu, dan kedua model sama-sama membacanya begitu.

**Usulan gerbang HITL tiga warna:**
- **Hijau:** diterima otomatis, dengan audit sampel 5%.
- **Kuning:** review cepat, reviewer hanya mengoreksi kata yang disorot.
- **Merah:** validator gagal, output terpotong atau berulang, atau lebih dari 20% kata ragu. Halaman diisi manual atau difoto ulang.

Pembacaan kedua oleh Qwen3-VL-4B wajib untuk profil kesehatan.
