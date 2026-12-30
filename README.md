# vlm_handwriting

Mesin OCR untuk halaman tulisan tangan berbahasa Indonesia (logbook, notulensi, catatan pemeriksaan kesehatan) yang berjalan sepenuhnya di server sendiri. Foto halaman dibaca oleh vision-language model (VLM) lokal, lalu hasilnya diisi ke JSON sesuai skema tiap proyek. Halaman yang meragukan dikirim ke reviewer manusia, bukan langsung masuk database.

Tidak ada API AI cloud yang dipanggil. Data tidak keluar dari server, karena sebagian dokumen berisi data kesehatan (UU PDP).

## Status

| Bagian | Keadaan |
| :-- | :-- |
| Pipeline per halaman: ekstraksi, normalisasi, validasi, gerbang HITL | Selesai (`app/services/pipeline.py`) |
| Bake-off model di dataset Kaggle | Selesai, laporan di `reports/` |
| Upload API, antrean RabbitMQ, worker, status di PostgreSQL | Selesai, diuji end-to-end di Mac |
| Upload resumable (tus) dan PWA lapangan | Selesai, diuji di Chrome desktop dan headless; belum dicoba di iPad atau HP fisik |
| UI review untuk validator, akun validator, audit log berantai | Selesai, diuji di Chrome desktop |
| Dashboard admin dan validator ([PRD](docs/prd-dashboard.md)) | Fase 1, notifikasi, pengaturan model, dan kotak penanda di foto selesai, diuji di Chrome ([panduan](docs/dashboard.md)). Ketepatan kotak belum diuji pada foto petugas |
| Pola 2 (GLM-OCR membaca, Qwen3-VL-4B mengisi skema) di pipeline | Selesai; pilih dengan `PIPELINE_MODE=pola2` atau per proyek. Bawaan tetap Pola 1 |

## Arsitektur

```mermaid
flowchart LR
  subgraph Lapangan
    PWA["PWA di HP/iPad<br/>simpan offline, kompres"]
  end
  subgraph Server["Server pusat (Ubuntu)"]
    API["FastAPI<br/>upload dan status"]
    PG[("PostgreSQL<br/>status, hasil, audit")]
    MQ[["RabbitMQ<br/>antrean ocr.pages"]]
    W["Worker<br/>satu halaman per job"]
    VLM["Server inferensi<br/>vLLM / llama.cpp / mlx-vlm"]
    RV["UI review HITL"]
  end
  PWA -- "unggah saat ada sinyal" --> API
  API -- "catat halaman" --> PG
  API -- "page_id" --> MQ
  MQ -- "maks. WORKER_MAX_JOBS sekaligus" --> W
  W -- "OpenAI-compatible API" --> VLM
  W -- "hasil + warna gerbang" --> PG
  PG -. "kuning / merah" .-> RV
  PWA -. "cek status" .-> API
```

Semua bagian di diagram sudah dikodekan dan diuji di Mac. Uji di perangkat lapangan dan server Ubuntu belum dilakukan.

### Alur satu foto

1. PWA mengecilkan foto (sisi terpanjang 2000 px, JPEG 85%), menyimpannya di IndexedDB, lalu mengunggahnya dengan tus saat ada sinyal. `page_id` (UUID) dibuat di HP dan sekaligus menjadi ID upload, jadi upload yang putus dilanjutkan dari byte terakhir, bukan dari awal. Foto dihapus dari HP setelah server mengonfirmasi.
2. API memeriksa file (ukuran, format gambar), menyimpannya di disk, mencatat halaman di PostgreSQL, menaruh `page_id` di RabbitMQ, lalu langsung membalas `202`. API tidak pernah menjalankan model, jadi balasannya datang dalam milidetik.
3. Worker mengambil halaman dari RabbitMQ sebanyak `WORKER_MAX_JOBS` sekaligus. Halaman lain menunggu di antrean, jadi banyaknya upload tidak menambah beban server inferensi.
4. Worker menjalankan pipeline, menyimpan hasil (envelope JSON) dan warna gerbang ke PostgreSQL, lalu mengirim ack ke RabbitMQ.
5. HP mengambil status saat aplikasi dibuka dan ada sinyal. Satu request bisa menanyakan sampai 200 halaman.

### Gerbang HITL

| Warna | Arti | Tindakan |
| :-- | :-- | :-- |
| Hijau | Tidak ada error validasi | Diterima otomatis; ambil sampel 5% untuk audit |
| Kuning | Hanya kata atau kolom yang ragu, atau dua pembacaan berbeda | Reviewer mengoreksi bagian yang disorot |
| Merah | Aturan proyek atau skema gagal, output terpotong atau berulang, lewat batas waktu | Review penuh atau foto ulang |

### Antrean dan kegagalan

RabbitMQ dipilih karena prioritas, ack per pesan, dan management UI-nya sudah tersedia tanpa kode tambahan.

| Kejadian | Perilaku |
| :-- | :-- |
| Banyak foto masuk sekaligus | Semua diterima; worker tetap memproses sesuai `WORKER_MAX_JOBS` |
| Halaman kesehatan | Prioritas 9 (biasa 1), diproses setelah halaman yang sedang berjalan |
| Foto terkirim dua kali | `page_id` sama mengembalikan halaman yang sama; file sama dengan id lain diarahkan ke halaman pertama |
| Server inferensi mati | Dicoba ulang lewat antrean tunda (30 s, 60 s, 120 s, 300 s, 600 s) sampai `RUNTIME_WAIT_H`, lalu `failed` |
| Error dari halaman (file rusak) | Dicoba `JOB_MAX_TRIES` kali, lalu `failed` dengan gerbang merah |
| Halaman terlalu lama (model mengulang teks) | Dihentikan di `PAGE_TIMEOUT_S`, gerbang merah, antrean jalan terus |
| Worker mati di tengah halaman | Pesan belum di-ack, RabbitMQ mengirimnya lagi ke worker berikutnya |
| RabbitMQ restart | Antrean durable; worker dan API menyambung ulang sendiri |
| API gagal menaruh pesan | Halaman sudah tercatat; worker menaruhnya ke antrean dalam ±2 menit |
| Server tanpa GPU | `SCHEDULE_WINDOW=19:00-06:00`: upload diterima kapan saja, diproses malam hari |

Antrean tunda adalah satu queue per langkah (`ocr.pages.retry.30s` dan seterusnya) dengan TTL tetap yang dikembalikan ke `ocr.pages` lewat dead-letter. Langkahnya tetap karena RabbitMQ hanya mengeluarkan pesan kedaluwarsa dari kepala antrean.

## Hasil uji model

Diuji di MacBook Pro M1 Pro 32 GB dengan mlx-vlm 0.8.6, gambar maks. 1600 px, temperature 0, pada 55 halaman dataset Kaggle Appen (10 halaman tulisan tangan). Laporan lengkap: `reports/kaggle-ocr-eval-20261227.md`.

| Model (MLX) | Parameter | Memori puncak | Akurasi karakter tulisan tangan | Word F1 formulir | Detik/halaman tulisan tangan |
| :-- | --: | --: | --: | --: | --: |
| GLM-OCR 8-bit | 1,1 B | 4,3 GB | 97,3% | 98% | 5,1 |
| Qwen3-VL-4B 4-bit | 4,4 B | 5,8 GB | 98,8% | 85% | 6,6 |
| Qwen2.5-VL-7B 4-bit | 8,3 B | 8,3 GB | 98,8% | 89% | 12,3 |

Akurasi karakter dihitung sebagai 1 dikurangi median CER per halaman. Dengan hanya 10 halaman tulisan tangan, selisih di bawah ±3% belum bermakna.

Confidence model saja menangkap 59–69% kata yang salah baca. Aturan `conf < 0,7 atau berbeda dengan model kedua` menangkap 85% kesalahan GLM-OCR dengan 12% kata yang perlu dicek. Karena itu profil kesehatan dibaca dua kali.

## Spesifikasi server

Rekomendasi: dua model (GLM-OCR membaca, Qwen3-VL-4B mengisi skema) di GPU 16 GB. Angka GPU adalah perkiraan; yang diukur baru Mac.

| Komponen | 1 model (Qwen3-VL-4B) | 2 model (GLM-OCR + Qwen3-VL-4B) |
| :-- | :-- | :-- |
| GPU | 12 GB, Qwen3 versi FP8/AWQ | 16 GB, Qwen3 versi FP8/AWQ (24 GB untuk BF16) |
| CPU | 6–8 core | 8–12 core |
| RAM | 32 GB | 32 GB minimum, 64 GB lebih lega |
| Disk | NVMe 512 GB, LUKS | NVMe 1 TB, LUKS |
| Daya | UPS ≥1000 VA | UPS ≥1500 VA |

Untuk pengembangan, dua model berjalan bersama di Mac M1 Pro 32 GB (±10 GB memori puncak). Mac 16 GB seharusnya cukup untuk satu model, tetapi belum diuji.

## Stack

| Lapisan | Pilihan |
| :-- | :-- |
| Model | GLM-OCR, Qwen3-VL-4B-Instruct (Qwen2.5-VL-7B sebagai pembanding) |
| Server inferensi | mlx-vlm (Mac), vLLM (GPU NVIDIA), llama.cpp (CPU); semua lewat API OpenAI-compatible |
| API | FastAPI, Uvicorn |
| Antrean | RabbitMQ 4 (aio-pika) |
| Database | PostgreSQL 16 (asyncpg) |
| Validasi | JSON Schema per proyek + aturan dari tabel `document_types` |
| Bahasa | Python 3.12+, dikelola dengan uv |

Ganti server inferensi cukup dengan mengubah `VLM_BASE_URL` dan `VLM_MODEL`; kode worker sama di Mac dan Ubuntu.

## Menjalankan

Kebutuhan: Python 3.12+, [uv](https://docs.astral.sh/uv/), Docker, dan Mac Apple Silicon untuk mlx-vlm (atau server vLLM/llama.cpp yang bisa dijangkau).

```bash
uv sync
uv run hf download mlx-community/Qwen3-VL-4B-Instruct-4bit   # sekali, butuh internet
docker compose -p ocr up -d                                   # PostgreSQL :5433, RabbitMQ :5673, UI :15673
```

Port dev sengaja digeser dari bawaan supaya tidak bentrok dengan PostgreSQL atau RabbitMQ lain di mesin yang sama.

Jalankan tiga proses di terminal terpisah:

```bash
./scripts/run_mac_server.sh                                   # server model, port 8000
uv run uvicorn app.entrypoints.api:app --host 127.0.0.1 --port 8100 --timeout-graceful-shutdown 5   # API
uv run python -m app.entrypoints.worker                                   # worker
```

Unggah satu halaman dan cek hasilnya:

```bash
PAGE=$(uuidgen | tr A-Z a-z)
curl -F file=@dataset/smoke/smoke_logbook_01.jpg -F profile=logbook_operasional \
     -F page_id=$PAGE 127.0.0.1:8100/v1/pages
curl 127.0.0.1:8100/v1/pages/$PAGE          # queued, processing, lalu done dengan gate
curl 127.0.0.1:8100/v1/pages/$PAGE/result   # envelope JSON
curl 127.0.0.1:8100/v1/queue                # isi antrean dan jumlah halaman per status
```

### Aplikasi lapangan (PWA)

Buka http://127.0.0.1:8100/app/ di browser. Pilih jenis buku, lalu **Ambil foto** (kamera) atau **Pilih dari galeri**. Angka di atas adalah jumlah halaman yang belum terkirim.

- Foto tetap bisa diambil tanpa sinyal. Aplikasi mengirimnya saat dibuka, saat sinyal kembali, dan setiap 15 detik selama terbuka. Gagal kirim dicoba lagi dengan jeda 15 detik yang naik sampai 10 menit.
- Status tiap halaman diambil setiap ±30 detik: menunggu giliran, sedang dibaca, selesai (hijau), perlu dicek validator (kuning), perlu dicek ulang (merah).
- File yang ditolak server (bukan gambar, profil tidak dikenal) ditandai dan tidak dicoba ulang.
- Token akses diisi di **Pengaturan perangkat** bila server memakai `API_TOKEN`.

Batasan yang perlu diketahui:

- Service worker (aplikasi bisa dibuka tanpa sinyal) dan penyimpanan permanen hanya jalan di HTTPS atau `localhost`. Untuk mencoba dari HP di LAN, pasang HTTPS dulu (lihat Server Ubuntu).
- Safari di iPad/iPhone tidak punya Background Sync, jadi upload hanya berjalan saat aplikasi terbuka. Aplikasi menampilkan petunjuk *Tambah ke Layar Utama* di Safari, karena Safari bisa menghapus data situs yang jarang dibuka.
- Manifest belum punya ikon (dijadwalkan, menunggu logo), jadi Chrome Android belum menawarkan pemasangan otomatis. *Tambah ke Layar Utama* dari menu tetap bisa.

### UI review (validator)

Buat akun dulu. Password ditanyakan di terminal (minimal 10 karakter). Di server, pakai `ocr-admin` (lihat Server Ubuntu):

```bash
uv run python -m app.entrypoints.users_cli add rina --projects catatan_kesehatan,logbook_operasional
uv run python -m app.entrypoints.users_cli add kepala --role admin     # admin melihat semua proyek
uv run python -m app.entrypoints.users_cli list
```

Buka http://127.0.0.1:8100/admin/tinjau dan masuk. UI review lama masih ada di `/review/`.

- **Antrean "Perlu dicek"** berisi halaman kuning, merah, gagal diproses, dan sampel 5% halaman hijau (`REVIEW_SAMPLE_PCT`). Halaman prioritas tampil paling atas. Validator hanya melihat proyek yang ditugaskan.
- **Foto di kiri, formulir di kanan.** Formulir dibuat dari skema proyek. Isian yang diragukan model disorot kuning dan isian yang melanggar aturan disorot merah, lengkap dengan alasannya. Sorotan dari model hilang setelah isiannya diubah. Aturan proyek dicek ulang setiap kali isian berubah.
- **Setujui hasil** (Ctrl+Enter) menyimpan versi yang sudah dicek, lalu membuka halaman berikutnya. Data yang tidak sesuai skema ditolak. Isian yang melanggar aturan (misalnya tekanan darah tidak wajar) butuh konfirmasi kedua, karena bisa saja memang begitu tertulis di kertas.
- **Minta foto ulang** wajib diberi alasan. Status dan alasan itu muncul di PWA petugas.
- Hasil model di kolom `result` tidak pernah diubah. Versi yang sudah dicek disimpan di kolom `reviewed` dan ikut dikembalikan `GET /v1/pages/{id}/result` sebagai `human_review`. Pasangan keduanya bisa dipakai sebagai data latih.
- Dua validator di halaman yang sama: yang kedua mendapat pesan bahwa halaman baru saja direview, bukan menimpa hasilnya.

Keamanan:

- Password disimpan dengan scrypt. Sesi disimpan di cookie HttpOnly dengan SameSite=Strict, dan atribut Secure dipakai otomatis di HTTPS. Database hanya menyimpan hash token sesi.
- Login dikunci 15 menit setelah 5 kali salah.
- Setiap login, buka halaman, persetujuan, permintaan foto ulang, dan ekspor data dicatat di tabel `audit_log`. Yang dicatat hanya nama field yang diubah, bukan isinya. Tiap baris membawa hash baris sebelumnya, dan trigger menolak UPDATE serta DELETE. Cek keutuhannya dengan `uv run python -m app.entrypoints.users_cli verify-audit`.

### Retensi foto

Foto dihapus dari server setelah tidak dibutuhkan lagi, sesuai brief §1 butir 5 dan R11 butir 6:

- `PHOTO_RETENTION_DAYS` hari (bawaan 30) setelah validator menyetujui atau meminta foto ulang;
- `PHOTO_RETENTION_DAYS` hari setelah halaman hijau selesai, kalau halaman itu tidak terpilih sebagai sampel.

Halaman yang masih menunggu review (kuning, merah, gagal, sampel hijau) tetap menyimpan fotonya. Baris halaman, data hasil baca, versi yang sudah dicek, dan sha256 foto tetap disimpan. Setiap penghapusan dicatat di audit log beserta alasannya. Job hanya menghapus file di dalam `UPLOAD_DIR`; path di luar folder itu ditolak dan job keluar dengan kode 1.

Tiap proyek bisa memakai aturan sendiri lewat `"photo_retention_days"` di file skemanya, misalnya `7` untuk catatan kesehatan. `null` berarti foto proyek itu disimpan terus (misalnya untuk data latih).

```bash
uv run python -m app.entrypoints.retention_cli --dry-run   # daftar foto yang akan dihapus
uv run python -m app.entrypoints.retention_cli             # hapus
```

Di server, job berjalan setiap hari pukul 02:30 lewat `deploy/systemd/ocr-retention.timer`. Kalau server sedang mati pada jam itu, job dijalankan saat server menyala lagi.

### Dashboard

Dashboard ada di `/admin/`, memakai akun yang sama dengan UI review. Menunya: Dashboard, Data, Unggah, dan Tinjau untuk semua akun, ditambah Proses dan Model untuk admin.

Cara pakai tiap menu, susunan kode, dan cara build ada di [docs/dashboard.md](docs/dashboard.md). Tanpa hasil build, API tetap berjalan dan `/admin/` hanya menampilkan pesan bahwa dashboard belum dipasang.

### API dashboard

Memakai login yang sama dengan UI review. Validator hanya melihat proyeknya sendiri.

| Endpoint | Isi | Akses |
| :-- | :-- | :-- |
| `POST /v1/admin/pages` | Unggah foto; wajib memakai header `X-Requested-With: dashboard` | Admin, validator |
| `GET /v1/admin/pages` | Semua halaman, dengan filter | Admin, validator |
| `GET /v1/admin/pages/{id}/events` | Linimasa satu halaman | Admin, validator |
| `GET /v1/admin/overview` | Jumlah per status dan warna, halaman yang sedang diproses beserta tahapnya, antrean | Admin, validator |
| `GET /v1/admin/stats` | Angka 7 hari terakhir untuk kartu Dashboard: dokumen diproses, akurasi, keyakinan OCR, alur kerja, lama tiap tahap | Admin, validator |
| `GET /v1/admin/stream` | Perubahan halaman secara langsung (Server-Sent Events) | Admin, validator |
| `GET /v1/admin/health` | PostgreSQL, RabbitMQ, server model, worker, disk, jam | Admin |
| `GET /v1/admin/logs` | Kejadian proses, dengan filter | Admin |
| `GET /v1/admin/config` | Konfigurasi model yang berlaku dan asalnya, tanpa rahasia | Admin |
| `PUT /v1/admin/config` | Simpan pengaturan model baru, atau pakai lagi versi lama | Admin |
| `GET /v1/admin/config/servers` | Server dan model yang bisa dipilih | Admin |
| `POST /v1/admin/config/test`, `GET /v1/admin/config/test/{id}` | Uji pengaturan pada satu halaman, dijalankan worker | Admin |

Isi tiap tabel dijelaskan di [docs/database.md](docs/database.md). Kejadian proses (`page_events`) hanya berisi tahap, durasi, dan jenis error, tidak pernah isi halaman. Job retensi menghapusnya setelah `EVENTS_RETENTION_DAYS` hari.

### Jam server

Timestamp di audit log hanya bisa dipercaya kalau jam server benar (brief R11 butir 4). Server yang sering mati listrik dan kadang tanpa internet bisa menyala dengan jam yang meleset.

- `deploy/chrony/ocr.conf` menyetel chrony agar memakai `id.pool.ntp.org`, langsung mengoreksi jam setiap kali meleset lebih dari 1 detik, dan menyalin waktu ke jam hardware (RTC) supaya jam tetap dekat setelah listrik padam. Untuk lokasi tanpa internet sama sekali tersedia konfigurasi GPS (dalam komentar).
- Worker memeriksa chrony (atau systemd-timesyncd) setiap `CLOCK_CHECK_S` detik dan mencatat ke audit log saat mulai dan setiap kali status berubah: `clock_synced`, `clock_unsynced`, atau `clock_unknown`. Dari catatan ini terlihat periode mana yang timestamp-nya meragukan.
- Kalau jam diputar mundur, entri audit log pertama sesudahnya membawa `clock_warning` berisi berapa detik jam mundur. Peringatan itu ikut di-hash, jadi tidak bisa dihapus diam-diam.
- `GET /healthz` menyertakan status jam, dan UI review menampilkan peringatan kalau jam belum tersinkron. Jam yang meleset tidak menghentikan layanan.

Di Mac tidak ada chrony, jadi statusnya "tidak diketahui". Itu normal untuk pengembangan.

Antrean bisa dipantau, dijeda, atau dikosongkan di management UI RabbitMQ: http://127.0.0.1:15673 (user `ocr`, password `ocr`, hanya untuk dev).

### Pola 1 dan Pola 2

- **Pola 1** (bawaan): Qwen3-VL-4B membaca foto dan langsung mengisi skema dalam satu panggilan. Profil `self_consistency` dibaca dua kali dengan resolusi berbeda, dan field yang berbeda disorot.
- **Pola 2**: GLM-OCR menyalin teks halaman (`OCR_MODEL`, sisi terpanjang `OCR_MAX_SIDE` = 1280 px), lalu Qwen3-VL-4B memetakan teks itu ke skema tanpa melihat gambar, seperti yang diukur di Fase 0. Sinyal review:
  - kata yang confidence OCR-nya di bawah `OCR_WORD_CONF` (0,7) menandai field yang memuat kata itu;
  - profil `self_consistency` juga dibaca langsung oleh Qwen3-VL-4B dari gambar, dan field yang berbeda dari hasil Pola 2 disorot. Pembanding dari model lain ini, ditambah confidence OCR, menangkap ±85% kesalahan di uji Fase 0.
  - Kalau tahap OCR gagal (output berulang atau kosong), halaman dibaca dengan Pola 1 dan peringatannya dicatat. Kalau server OCR mati, halaman dicoba ulang lewat antrean.
  - Teks OCR disimpan di envelope (`ocr_text`) dan tampil di UI review.

Pilih Pola 2 untuk semua proyek dengan `PIPELINE_MODE=pola2`, atau per proyek dengan `"pipeline": "pola2"` di file skemanya. Di Mac kedua model dilayani server mlx-vlm yang sama. Di server, jalankan dua proses vLLM dan arahkan `OCR_BASE_URL` ke proses GLM-OCR.

Uji cepat tiga halaman smoke di Mac (bukan ukuran akurasi, hanya memastikan jalur berjalan): field benar Pola 1 = 11/11, 9/12, 15/15; Pola 2 = 11/11, 11/12, 15/15; waktu per halaman 18–44 detik untuk keduanya.

Satu halaman tanpa antrean:

```python
from app.entrypoints.worker import read_page
envelope = read_page("dataset/smoke/smoke_logbook_01.jpg", "logbook_operasional")
```

### Tes

```bash
docker compose -p ocr up -d
uv run pytest
```

Tes logika murni jalan tanpa layanan apa pun. Tes worker dan API memakai PostgreSQL dan RabbitMQ dari compose (tiap tes memakai schema dan queue sendiri) dan dilewati kalau layanan belum jalan. Tes tidak memanggil model.

### Library

Library Python didaftar di `pyproject.toml`, dan versi pastinya dikunci di `uv.lock`.

| Kelompok | Isi | Dipasang oleh |
| :-- | :-- | :-- |
| `dependencies` | Yang dipakai `app/` | Semua |
| `dev` | pytest, httpx | `uv sync` |
| `tools` | mlx-vlm (hanya di Mac), kagglehub, pyyaml: server model Mac, benchmark, unduh dataset | `uv sync` |

`uv sync` memasang semuanya. Server cukup `uv sync --frozen --no-default-groups`. Tambah library aplikasi dengan `uv add NAMA`, dan library alat bantu dengan `uv add --group tools NAMA`.

### Dataset uji dan draf label

`scripts/draft_labels.py` mengisi draf label untuk foto di `dataset/fase0/` supaya Anda tinggal mengoreksi, lalu `scripts/bench.py` mengukur akurasi model terhadap label itu. Langkah lengkapnya ada di [dataset/README.md](dataset/README.md).

### Server Ubuntu

1. Pasang PostgreSQL dan RabbitMQ dari apt, buat user dan database `ocr`, dan biarkan keduanya hanya mendengar di 127.0.0.1.
2. Pasang aplikasinya di `/opt/ocr` dengan user `ocr`:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin sh
   sudo useradd --system --create-home --home-dir /var/lib/ocr ocr
   sudo install -d -o ocr -g ocr /opt/ocr /srv/ocr/pages
   sudo -u ocr -H git clone https://github.com/junanda/vlm_handwriting.git /opt/ocr
   cd /opt/ocr && sudo -u ocr -H uv sync --frozen --no-default-groups --python 3.13
   ```

   `--no-default-groups` melewati library yang hanya dipakai untuk pengembangan (lihat Library). Untuk memperbarui: `git pull`, ulangi `uv sync` yang sama, lalu `sudo systemctl restart ocr-api ocr-worker`.
3. Salin `deploy/ocr.env.example` ke `/etc/ocr/ocr.env` (chmod 600), lalu ganti semua nilai `CHANGE_ME`.
4. Pasang `deploy/systemd/ocr-api.service` dan `ocr-worker.service`.
5. Arahkan `VLM_BASE_URL` ke vLLM atau llama.cpp di server yang sama.
6. Pasang `ocr-admin`, lalu buat akun validator. Perintah ini memakai pengaturan di `/etc/ocr/ocr.env` dan user `ocr`, sama seperti service:

   ```bash
   sudo install -m 755 deploy/ocr-admin /usr/local/bin/ocr-admin
   sudo ocr-admin users add kepala --role admin
   sudo ocr-admin users add rina --projects catatan_kesehatan,logbook_operasional
   sudo ocr-admin users list
   ```

   Perintah lain: `users passwd NAMA`, `users disable NAMA`, dan `users verify-audit`. Jangan jalankan `python -m app.entrypoints.users_cli` langsung di server, karena perintah itu tidak membaca `ocr.env`.
7. Pasang chrony: `sudo apt install chrony`, salin `deploy/chrony/ocr.conf` ke `/etc/chrony/conf.d/`, beri komentar pada baris `makestep` bawaan di `/etc/chrony/chrony.conf`, lalu `sudo systemctl restart chrony`. Cek dengan `chronyc tracking`.
8. Pasang `deploy/systemd/ocr-retention.service` dan `ocr-retention.timer`, lalu `systemctl enable --now ocr-retention.timer`. Cek dulu dengan `sudo ocr-admin retention --dry-run`.
9. Pasang dashboard. Hasil build tidak disimpan di git, jadi build di komputer pengembang lalu salin ke server. Ulangi setiap kali `web/dashboard/` berubah:

   ```bash
   (cd web/dashboard && npm ci && npm run build)
   rsync -a --delete web/dashboard/build/ SERVER:/tmp/ocr-dashboard/
   ssh -t SERVER 'sudo rsync -a --delete --chown=ocr:ocr /tmp/ocr-dashboard/ /opt/ocr/web/dashboard/build/ && sudo systemctl restart ocr-api'
   ```
10. Pasang reverse proxy dengan TLS di depan API, misalnya Caddy: `ocr.example.id { reverse_proxy 127.0.0.1:8100 }`. Proxy harus meneruskan metode `PATCH`, `HEAD`, `DELETE`, dan `OPTIONS` (dipakai tus) dan header `Upload-*`, `Tus-*`, `X-Page-*`. Jalankan API dengan satu proses per server, atau pastikan semua proses berbagi `UPLOAD_DIR` yang sama.

## Konfigurasi

Semua pengaturan dibaca dari environment di `app/config.py`. Pola, server, model, ukuran gambar, dan batas keyakinan kata OCR juga bisa diubah admin di dashboard; nilai yang disimpan di sana menang atas environment.

| Variabel | Bawaan | Fungsi |
| :-- | :-- | :-- |
| `VLM_BASE_URL` | `http://127.0.0.1:8000/v1` | Server inferensi |
| `VLM_MODEL` | `mlx-community/Qwen3-VL-4B-Instruct-4bit` | Nama model yang disajikan |
| `IMG_MAX_SIDE` | `1600` | Sisi terpanjang gambar yang dikirim ke model |
| `PIPELINE_MODE` | `pola1` | `pola1` atau `pola2`; profil bisa memilih sendiri dengan `"pipeline"` |
| `OCR_BASE_URL` | sama dengan `VLM_BASE_URL` | Server model OCR untuk Pola 2 |
| `OCR_MODEL` | `mlx-community/GLM-OCR-8bit` | Model OCR untuk Pola 2 |
| `MODEL_SERVERS` | kosong | Server model lain yang boleh dipilih admin di dashboard, dipisah koma |
| `OCR_MAX_SIDE` | `1280` | Sisi terpanjang gambar untuk OCR |
| `OCR_WORD_CONF` | `0.7` | Kata OCR di bawah nilai ini menandai field-nya ragu |
| `DATABASE_URL` | `postgresql://ocr:ocr@127.0.0.1:5433/ocr` | PostgreSQL |
| `AMQP_URL` | `amqp://ocr:ocr@127.0.0.1:5673/` | RabbitMQ |
| `WORKER_MAX_JOBS` | `1` | Halaman diproses sekaligus; GPU 2–4, CPU atau Mac 1 |
| `PAGE_TIMEOUT_S` | `900` | Batas waktu satu halaman |
| `LOCATE_FIELDS` | `1` | Cari letak isian di foto: langsung untuk halaman kuning dan merah, saat antrean kosong untuk yang lain; `0` mematikannya |
| `LOCATE_TIMEOUT_S` | `180` | Batas waktu mencari letak isian satu halaman |
| `LOCATE_MAX_TOKENS` | `4096` | Batas panjang jawaban model saat mencari letak |
| `JOB_MAX_TRIES` | `3` | Percobaan untuk error dari halaman |
| `RUNTIME_WAIT_H` | `24` | Lama menunggu server inferensi yang mati |
| `RETRY_STEPS_S` | `30,60,120,300,600` | Langkah antrean tunda |
| `SCHEDULE_WINDOW` | kosong | Jam proses, misalnya `19:00-06:00` |
| `API_TOKEN` | kosong | Token bearer; wajib diisi di server |
| `MAX_UPLOAD_MB` | `25` | Batas ukuran foto |
| `UPLOAD_DIR` | `uploads/pages` | Lokasi foto; upload tus yang belum selesai ada di `.tus/` di dalamnya |
| `TUS_EXPIRE_H` | `72` | Upload tus yang tidak selesai dihapus setelah sekian jam |
| `REVIEW_SESSION_H` | `12` | Lama sesi login validator |
| `REVIEW_SAMPLE_PCT` | `5` | Persentase halaman hijau yang ikut dicek |
| `COOKIE_SECURE` | `auto` | Cookie Secure; `auto` mengikuti HTTPS atau `X-Forwarded-Proto` |
| `CLOCK_MAX_OFFSET_S` | `1.0` | Selisih jam (detik) yang dianggap belum tersinkron |
| `CLOCK_CHECK_S` | `600` | Seberapa sering worker memeriksa jam |
| `PHOTO_RETENTION_DAYS` | `30` | Hari sebelum foto yang sudah tidak dibutuhkan dihapus; `off` menyimpan semua |
| `EVENTS_RETENTION_DAYS` | `90` | Hari sebelum kejadian proses dihapus; `off` menyimpan semua |

## Menambah proyek baru

Satu jenis dokumen = satu file di `schemas/`, yang dimasukkan ke database saat API atau worker dijalankan ulang. Setelah masuk, isi database yang dipakai: mengubah file yang sama tidak berpengaruh lagi. Setelah itu jenis dokumen diubah dan ditambah di dashboard, menu [Jenis dokumen](docs/dashboard.md#jenis-dokumen-admin), tanpa file dan tanpa menjalankan ulang apa pun. Uji dengan satu foto sebelum menyimpan masih dikerjakan, lihat [rencananya](docs/rencana-jenis-dokumen.md). File itu berisi JSON Schema output, daftar jenis dokumen, aturan validasi (tanggal, regex, rentang, tekanan darah, wajib isi), dan instruksi domain untuk model. Tambahkan `"queue_priority": "high"` bila halamannya harus didahulukan, `"self_consistency": true` bila setiap halaman perlu dibaca dua kali, dan `"photo_retention_days"` bila fotonya perlu dihapus lebih cepat atau disimpan terus (`null`). Tidak perlu mengubah kode. File dengan aturan yang tidak dikenal `app/domain/document_type.py` ditolak saat mulai.

## Struktur

```
app/
  config.py             pengaturan dari environment
  domain/               aturan murni, tanpa I/O
    validator.py        aturan dan cek hitungan per jenis dokumen, flag '?', logprob, perbandingan dua pembacaan, gerbang HITL
    document_type.py    definisi jenis dokumen menjadi JSON Schema dan aturan validasi
    money.py            nominal seperti tertulis menjadi angka
    normalize.py        rapikan output model: kolom kosong, jenis dokumen, tanggal
    confidence.py       confidence per kata dari logprob token
    reading.py          hasil satu panggilan model dan antarmuka PageReader
    sampling.py         ambang sampel halaman hijau
    events.py           tahap dan tingkat kejadian proses
    jobs.py             prioritas, jendela jadwal, backoff
    evaluation.py       metrik akurasi untuk benchmark
  services/             alur kerja, tanpa HTTP
    pipeline.py         satu halaman: Pola 1 atau Pola 2, validasi, envelope v2
    intake.py           langkah akhir upload: cek gambar, catat, masukkan antrean
    review.py           hak akses, cek koreksi, syarat keputusan
    export.py           ekspor data ke CSV dan JSON
    document_types.py   tambah, ubah, dan arsipkan jenis dokumen; validator yang boleh mengecek
    requeue.py          antrekan ulang halaman yang gagal dibaca
    retention.py        penghapusan foto dan kejadian proses sesuai retensi
    monitor.py          ringkasan, kesehatan sistem, dan konfigurasi untuk dashboard
  adapters/             akses ke dunia luar
    vlm.py              klien VLM: mode vlm, ocr, text_map, glm_ie; deteksi output berulang
    broker.py           topologi RabbitMQ dan publish
    schema_registry.py  memuat schemas/*.json, isi awal jenis dokumen
    uploads.py          berkas upload tus yang belum selesai
    clock.py            status sinkron jam server (chrony, timesyncd)
    health.py           cek server model dan sisa disk
    db/                 PostgreSQL: connection, pages, reviews, users (akun, sesi), audit (berantai hash),
                        document_types (jenis dokumen per versi), events (kejadian proses, status worker), feed (LISTEN/NOTIFY)
  entrypoints/          pintu masuk
    api.py              API upload dan status
    tus.py              upload resumable (protokol tus 1.0.0)
    review_routes.py    API review
    admin_routes.py     API dashboard
    session.py          sesi login untuk API review dan dashboard
    upload.py           menerima satu foto multipart
    dashboard.py        menyajikan hasil build dashboard
    worker.py           worker antrean
    users_cli.py        CLI akun dan cek audit log
    retention_cli.py    CLI job retensi
web/capture/          PWA lapangan, tanpa build step (ES module)
web/review/           UI review validator yang lama, tanpa build step
docs/                 PRD dashboard, panduan dashboard, skema database
web/dashboard/        dashboard admin dan validator (SvelteKit), dengan uji Playwright
schemas/              isi awal jenis dokumen: logbook_operasional, catatan_kesehatan, notulensi_rapat
scripts/              server model, draf label, benchmark, evaluasi Kaggle, laporan
reports/              hasil uji Fase 0
docs/                 PRD dashboard
deploy/               unit systemd (API, worker, timer retensi), perintah ocr-admin, konfigurasi chrony, contoh env
tests/                pytest
dataset/              hanya contoh sintetis; lihat dataset/README.md
```

Arah import: `entrypoints` → `services` → `adapters` → `domain`. `domain` tidak mengimpor lapisan lain, dan `pipeline.py` menerima klien model lewat parameter `make_reader`. Aturan ini dijaga `tests/test_architecture.py`.

## Branch

- `main`: versi stabil.
- `development`: branch utama pengembangan. Fitur baru dibuat di `feature/<nama>` dari `development`, lalu digabung kembali ke `development` lewat pull request.

## Data

Repositori ini hanya berisi gambar contoh sintetis di `dataset/smoke/`. Foto asli, data latih Kaggle, hasil run, dan upload tidak di-commit (lihat `.gitignore`). Untuk pengujian pakai data dummy, jangan data pasien asli.

Dokumen perancangan lengkap ada di `project-brief-ocr-tulisan-tangan.md`, termasuk keputusan arsitektur di Lampiran D.
