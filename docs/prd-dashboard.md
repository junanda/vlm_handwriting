# PRD: Dashboard OCR tulisan tangan

| | |
| :-- | :-- |
| Status | Disetujui pemilik proyek, 28 Desember 2026 |
| Tanggal | 28 Desember 2026 |
| Kemajuan | Fase 1 selesai. Notifikasi (N1 sampai N5) dan Fase 3 selesai. Kotak pada foto (T1 sampai T7) sudah dibuat; Fase 0 pada foto petugas belum dijalankan |
| Dokumen terkait | [Panduan dashboard](dashboard.md), [Skema database](database.md) |
| Teknologi | Svelte 5 dengan SvelteKit, di atas API FastAPI yang sudah ada |

## 1. Ringkasan

Satu aplikasi web untuk admin dan validator: mengunggah foto, memantau proses, mengecek hasil baca di samping fotonya, mendapat pemberitahuan saat ada halaman yang butuh pengecekan manusia (HITL), dan mengatur model. Bagian foto yang perlu dicek ditandai dengan kotak.

## 2. Keadaan sekarang

| Kebutuhan | Sudah ada? | Keterangan |
| :-- | :-- | :-- |
| Unggah foto manual | Sebagian | PWA petugas di `/app/` punya "Pilih dari galeri", tetapi dibuat untuk HP, memakai token perangkat, dan hanya menampilkan riwayat perangkat itu |
| Cek hasil di samping foto | Ya | `/review/`: zoom, putar, formulir dari skema, setujui, minta foto ulang, riwayat |
| Sorotan isian yang ragu | Sebagian | Hanya di formulir, belum di foto |
| Kotak pada foto | Tidak | Koordinat tidak diminta dari model dan tidak disimpan |
| Notifikasi HITL | Tidak | Jumlah antrean hanya diperbarui saat halaman dimuat, filter diganti, atau keputusan disimpan |
| Pantau pipeline | Sebagian | `GET /v1/queue` dan `/healthz` ada, tanpa tampilan. Tahap di dalam satu halaman tidak dicatat |
| Log | Sebagian | Audit log per halaman ada di UI review. Log proses hanya di journald server |
| Data semua halaman | Sebagian | UI review hanya memuat halaman yang butuh dicek; halaman hijau di luar sampel tidak bisa dilihat |
| Atur model | Tidak | Semua dari environment; perubahan butuh akses server dan restart |

## 3. Tujuan dan batasan

**Tujuan**

1. Admin bisa menjalankan operasi harian tanpa masuk ke terminal server.
2. Validator tahu ada halaman yang perlu dicek tanpa memuat ulang halaman.
3. Validator langsung melihat bagian foto yang diragukan.

**Di luar lingkup**

- Menggantikan PWA petugas. Unggah tanpa sinyal tetap di `/app/`.
- Melatih atau mengunduh model, dan menyalakan atau mematikan server model.
- ~~Mengubah skema proyek dari UI.~~ Sekarang termasuk; lihat [rencana jenis dokumen](rencana-jenis-dokumen.md).
- Layanan cloud. Foto dan data tidak boleh keluar dari server.

## 4. Pengguna

| Peran | Kebutuhan | Akses |
| :-- | :-- | :-- |
| `admin` | Unggah, pantau, atur model, lihat semua data | Semua menu, semua proyek |
| `reviewer` (validator) | Tahu ada yang perlu dicek, mengecek cepat | Tinjau, Data, dan Unggah, hanya proyeknya |

Kedua peran sudah ada di tabel `users`. Tidak ada peran baru.

## 5. Kebutuhan fungsional

Prioritas: **P0** wajib untuk rilis pertama, **P1** menyusul, **P2** bila terbukti perlu.

### 5.1 Unggah manual

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| U1 | Pilih jenis buku, lalu seret atau pilih banyak foto (JPEG, PNG, HEIC, WebP) | P0 |
| U2 | Kemajuan per file; file gagal bisa diulang tanpa mengulang yang lain | P0 |
| U3 | Foto yang sudah pernah dikirim ditandai dan ditautkan ke halaman lamanya | P0 |
| U4 | Status setelah unggah berubah sendiri: antre, dibaca, hijau/kuning/merah | P0 |
| U5 | Pengunggah dicatat di audit log | P0 |

**Diterima bila:** 20 foto diunggah sekaligus, satu di antaranya PDF; 19 masuk antrean dan PDF ditolak dengan alasan yang jelas.

### 5.2 Tinjau (HITL) dengan kotak pada foto

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| T1 | Semua fungsi `/review/` sekarang tetap ada, termasuk penguncian versi dan konfirmasi pelanggaran aturan | P0 |
| T2 | Kotak pada foto untuk tiap isian yang perlu dicek: kuning untuk ragu, merah untuk melanggar aturan | P0 |
| T3 | Klik kotak memindahkan fokus ke isiannya. Fokus pada isian menggeser dan memperbesar foto ke kotaknya | P0 |
| T4 | Kotak tetap tepat saat foto di-zoom, digeser, dan diputar | P0 |
| T5 | Isian tanpa kotak diberi keterangan "letak tidak ditemukan"; tidak ada kotak tebakan | P0 |
| T6 | Tombol untuk menampilkan kotak semua isian, bukan hanya yang ragu | P1 |
| T7 | Pindah ke isian ragu berikutnya lewat keyboard | P1 |

Warna selalu disertai teks atau bentuk garis yang berbeda, supaya terbaca oleh pengguna buta warna.

**Diterima bila:** pada halaman kuning, validator bisa sampai ke setiap isian ragu dan kotaknya hanya dengan keyboard.

### 5.3 Notifikasi

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| N1 | Angka halaman yang perlu dicek di menu dan judul tab, diperbarui langsung | P0 |
| N2 | Pemberitahuan di aplikasi saat halaman baru masuk antrean cek. Beberapa halaman berdekatan digabung menjadi satu | P0 |
| N3 | Validator hanya diberi tahu tentang proyeknya | P0 |
| N4 | Notifikasi browser selama tab terbuka, bila diizinkan pengguna. Hanya berisi jumlah dan jenis buku, tanpa isi halaman | P1 |
| N5 | Peringatan untuk admin: server model mati, worker tidak merespons, antrean macet, disk hampir penuh | P1 |
| N6 | Notifikasi saat aplikasi tertutup | P2, lihat K3 |

**Diterima bila:** angka di menu berubah paling lama 5 detik setelah worker menyimpan hasil, dan pulih sendiri setelah koneksi putus.

### 5.4 Pantau proses

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| S1 | Jumlah halaman per status dan per gerbang, panjang antrean, jadwal proses | P0 |
| S2 | Daftar halaman yang sedang diproses dan lama berjalannya | P0 |
| S3 | Kesehatan: PostgreSQL, RabbitMQ, server model, worker, jam server, sisa disk | P0 |
| S4 | Linimasa satu halaman: diterima, antre, OCR, isi skema, validasi, letak teks, selesai, dengan durasi dan percobaan ulang | P0 |
| S5 | Grafik 7 dan 30 hari: jumlah halaman, porsi gerbang, waktu proses median dan P95 | P1 |
| S6 | Porsi isian yang diubah validator per kolom, sebagai petunjuk mutu model | P1 |
| S7 | Antrekan ulang halaman yang gagal | P1 |

### 5.5 Log

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| L1 | Kejadian proses dengan filter waktu, tingkat, tahap, dan halaman | P0 |
| L2 | Audit log dengan filter pengguna dan tindakan, serta tombol cek keutuhan rantai hash | P1 |
| L3 | Log tidak memuat isi halaman, password, atau token | P0 |

Log mentah tetap di journald. UI menampilkan kejadian terstruktur dari database.

### 5.6 Data hasil ekstraksi

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| D1 | Tabel semua halaman dengan filter proyek, tanggal, status, gerbang, dan status tinjauan | P0 |
| D2 | Detail: foto, data model, data yang sudah dikoreksi, dan perbedaannya | P0 |
| D3 | Keterangan jelas bila foto sudah dihapus karena retensi | P0 |
| D4 | Ekspor CSV dan JSON sesuai filter. Ekspor dicatat di audit log | P1 |
| D5 | Cari di isi data | P2 |

### 5.7 Atur model

| ID | Kebutuhan | Prioritas |
| :-- | :-- | :-- |
| M1 | Lihat konfigurasi yang sedang berlaku dan asalnya (environment atau UI) | P0 |
| M2 | Ubah Pola 1/Pola 2, model VLM, model OCR, ukuran gambar, dan batas confidence | P1 |
| M3 | Uji konfigurasi pada satu foto sebelum disimpan, tanpa mengubah data halaman | P1 |
| M4 | Riwayat versi: siapa, kapan, apa yang berubah, dan tombol kembali ke versi lama | P1 |
| M5 | Hasil tiap halaman mencatat versi konfigurasi yang dipakai | P1 |

**Pagar pengaman**

- Alamat server model hanya bisa dipilih dari daftar di environment. Tanpa batasan ini, satu akun admin yang bocor bisa mengirim foto kesehatan ke server luar.
- Password, token, `DATABASE_URL`, dan `AMQP_URL` tidak pernah tampil di UI.
- Konfigurasi baru berlaku untuk halaman berikutnya; halaman yang sedang diproses tidak berubah.
- Hanya `admin`, dan setiap perubahan masuk audit log.

## 6. Bounding box

### Hasil uji kelayakan (28 Desember 2026)

Qwen3-VL-4B diberi foto dan daftar teks, lalu diminta mengembalikan koordinat tiap teks. Hasilnya dibandingkan dengan kotak buatan manusia pada 10 halaman tulisan tangan dataset Kaggle Appen (101 teks; paling banyak 20 teks unik per halaman).

| Ukuran | Hasil |
| :-- | --: |
| Titik tengah kotak berada di dalam kotak manusia | 91% |
| IoU ≥ 0,5 | 88% |
| Median IoU | 0,82 |
| Waktu tambahan per halaman (median, Mac M1 Pro) | 15,6 detik |

Sembilan halaman menemukan semua teks. Satu halaman gagal karena output model berulang, memakan 96 detik, dan hanya menghasilkan 3 dari 12 kotak. Pada dua halaman contoh (logbook dan kesehatan), 28 dari 28 isian mendapat kotak; beberapa kotak ikut mencakup label atau teks di sebelahnya.

**Yang belum terbukti:** teks yang diberikan di uji ini adalah teks yang benar. Dalam pemakaian nyata, isian yang ragu justru mungkin salah baca, sehingga letaknya bisa lebih sulit ditemukan. Paraf dan isian kosong juga belum diuji. Keduanya diuji di uji kedua.

### Uji kedua (29 Desember 2026): cara bertanya diubah

Pada tabel dengan banyak nilai kembar, cara di atas gagal: model yang diberi tahu nama kolom dan nomor baris menebak pola kotak-kotak tabel, bukan mencari tulisannya. Karena itu model sekarang hanya diminta menyebut semua tulisan yang terlihat beserta kotaknya, tanpa diberi tahu nilai yang dicari. Pencocokan ke isian dikerjakan oleh kode biasa (`app/domain/location.py`) menurut kemiripan teks dan urutan baris.

| Kumpulan halaman | Isian | Cara lama | Cara baru | Cara baru, teks salah baca | Tanpa kotak (salah baca) |
| :-- | --: | --: | --: | --: | --: |
| Foto tulisan tangan (Kaggle Appen) | 101 | 97% | 91% | 84% | 14% |
| Tabel buatan, nilai berulang | 165 | 40% | 98% | 98% | 0% |
| Halaman buatan tiga proyek, miring 1,5 sampai 2,5 derajat | 39 | tidak diuji | 100% | 95% | 5% |

- Teks salah baca berarti sekitar satu dari lima huruf diganti huruf yang mirip.
- Cara lama pada tabel dihitung dari 101 isian di 3 tabel dan memakai ukuran titik tengah; teks salah baca hanya 19%.
- Angka cara baru adalah kotak yang menutupi tulisan yang benar lebih banyak daripada tulisan lain. Dengan ukuran titik tengah di dalam tulisan, hasilnya 91% dan 84% (foto), 81% dan 81% (tabel), 85% dan 79% (halaman buatan), karena kotak model sering bergeser beberapa piksel dari tulisan yang tipis.
- Dari 20 isian yang teksnya tidak ada di foto, tidak ada yang diberi kotak. Cara lama memberi kotak pada 2 dari 6.
- Satu foto Kaggle hanya terbaca 4 dari 10 baris karena model berhenti terlalu cepat; sisanya tampil tanpa kotak.
- Paraf tidak punya teks, jadi tidak pernah mendapat kotak. Barisnya yang disorot.
- Waktu tambahan: median 18 detik, paling lama 40 detik per halaman di Mac M1 Pro.

Uji ini bisa diulang dengan `uv run python scripts/eval_boxes.py`. **Yang masih belum terbukti:** foto dari petugas sendiri. Target 85% di Fase 0 baru bisa dinyatakan tercapai setelah diuji di sana.

### Rancangan

1. Setelah hasil baca tersimpan, bila gerbang kuning atau merah, worker meminta semua tulisan dan kotaknya dalam satu panggilan tambahan. Halaman hijau dan halaman lama dikerjakan saat antrean kosong, jadi foto baru menunggu paling lama satu halaman.
2. Tulisan dicocokkan ke isian menurut kemiripan teks. Baris catatan harus berurutan dari atas ke bawah, supaya nilai yang muncul dua kali (misalnya "Normal") tidak tertukar. Isian yang tidak ketemu dibiarkan tanpa kotak.
3. Output dibatasi panjangnya dan diberi batas waktu sendiri. Kegagalan tidak mengubah gerbang atau hasil baca; halaman hanya tampil tanpa kotak.
4. Kotak yang keluar dari gambar atau terbalik dibuang.
5. Disimpan di kolom `pages.locations`, terpisah dari `result` yang tidak pernah diubah. Koordinat 0 sampai 1 terhadap foto yang sudah diputar menurut EXIF, sama dengan yang dilihat model:

```json
{
  "model": "qwen3-vl-4b",
  "asked": 14,
  "boxes": { "extracted_records[1].jam": [0.112, 0.236, 0.171, 0.250] }
}
```

GLM-OCR (tahap 1 Pola 2) hanya menghasilkan teks di pipeline sekarang, jadi kotak untuk Pola 2 juga diminta dari Qwen3-VL. Akibatnya model VLM yang dipakai harus bisa membaca gambar dan memberi koordinat.

## 7. Rancangan teknis

### Frontend

- SvelteKit dengan `adapter-static`, menjadi berkas statis yang disajikan FastAPI di `/admin/`. Server tidak perlu Node.js; Node hanya dipakai saat build.
- Kode di `web/dashboard/`. Alamat API sama dengan UI, jadi cookie sesi HttpOnly dan SameSite=Strict yang ada tetap dipakai tanpa CORS.
- Tidak ada font, skrip, atau analitik dari luar, karena server bisa tanpa internet.
- Bahasa Indonesia. Desktop dan tablet untuk semua menu; layar HP cukup untuk melihat status dan mengunggah.

| Menu | Rute | Peran |
| :-- | :-- | :-- |
| Dashboard | `/admin/` | Semua, sesuai proyek |
| Unggah | `/admin/unggah` | Semua, sesuai proyek |
| Tinjau | `/admin/tinjau` | Semua, sesuai proyek |
| Data | `/admin/data` | Semua, sesuai proyek |
| Proses dan log | `/admin/proses` | Admin |
| Model | `/admin/model` | Admin |
| Audit | `/admin/audit` | Admin |

### Backend

Mengikuti lapisan yang ada (`entrypoints` → `services` → `adapters` → `domain`).

| Endpoint baru | Fungsi |
| :-- | :-- |
| `POST /v1/admin/pages` | Unggah dengan sesi login, memakai `intake.accept` yang sama dengan PWA |
| `GET /v1/admin/pages` | Daftar semua halaman dengan filter |
| `GET /v1/admin/pages/{id}/events` | Linimasa satu halaman |
| `GET /v1/admin/overview` | Angka ringkasan dan halaman yang sedang diproses |
| `GET /v1/admin/stats` | Angka 7 hari terakhir untuk kartu Dashboard |
| `GET /v1/admin/health` | Kesehatan sistem, khusus admin |
| `GET /v1/admin/logs` | Kejadian proses |
| `GET /v1/admin/unread`, `POST /v1/admin/pages/requeue` | Halaman tanpa hasil baca, dan mengantrekannya ulang; khusus admin |
| `GET /v1/admin/audit`, `/audit/actors`, `/audit/verify` | Audit log, nama untuk saringan, dan cek keutuhan rantai hash |
| `GET /v1/admin/stream` | Pembaruan langsung lewat Server-Sent Events |
| `GET`, `PUT /v1/admin/config`; `POST /v1/admin/config/test` | Konfigurasi model |
| `GET /v1/admin/export` | Ekspor CSV atau JSON dengan saringan yang sama; CSV untuk satu jenis buku, paling banyak 5.000 halaman |

Endpoint `/v1/review/...` tetap dipakai untuk login, detail, foto, dan keputusan. Izin per proyek diperiksa di server pada setiap endpoint, bukan hanya disembunyikan di menu.

| Tabel baru | Isi |
| :-- | :-- |
| `page_events` | Halaman, waktu, tahap, tingkat, durasi, pesan tanpa isi halaman |
| `worker_status` | Detak worker, halaman yang dikerjakan, versi konfigurasi |
| `model_config` | Versi konfigurasi, pembuat, waktu. Baris lama tidak diubah |

- **Pembaruan langsung:** worker mengirim `NOTIFY` PostgreSQL, API meneruskannya ke browser lewat SSE. Isinya hanya ID, proyek, dan status. RabbitMQ tetap khusus untuk pekerjaan. Bila SSE putus, UI menyambung lagi dan mengambil data terbaru.
- **Uji konfigurasi:** dijalankan worker, bukan API, karena API sengaja tidak pernah menjalankan model.
- **Tahap proses:** pipeline menerima fungsi pencatat sebagai parameter, seperti `make_reader`, supaya tetap bisa diuji tanpa database.
- **Retensi:** `page_events` dihapus setelah 90 hari (K5). Audit log tidak dihapus.

## 8. Kebutuhan nonfungsional

| Aspek | Target (usulan) |
| :-- | :-- |
| Kecepatan | Daftar 50 halaman tampil di bawah 1 detik dengan 100.000 halaman di database |
| Keamanan | Semua endpoint butuh sesi; pembatasan login dan `Content-Type` JSON yang ada tetap berlaku. Unggah multipart butuh perlindungan CSRF sendiri |
| Privasi | Membuka halaman dan mengekspor data dicatat. Tidak ada isi halaman di log atau notifikasi |
| Aksesibilitas | WCAG 2.1 AA: keyboard penuh, kontras, label |
| Ketahanan | Dashboard mati tidak mengganggu unggah PWA atau worker |
| Pengujian | pytest untuk API dan izin, Playwright untuk alur unggah dan tinjau |

## 9. Tahapan

| Fase | Isi | Selesai bila |
| :-- | :-- | :-- |
| 0. Uji kotak | Uji pada halaman asli di `dataset/fase0/`, termasuk isian yang salah baca, paraf, dan nilai kembar | Titik tengah tepat ≥ 85% pada isian yang ragu, atau rancangan bagian 6 diubah |
| 1. Fondasi | SvelteKit, login, Unggah, Data, Ringkasan, `page_events`, SSE | Semua P0 di 5.1, 5.4, 5.5, 5.6, dan M1 |
| 2. Tinjau | Layar tinjau dengan kotak, notifikasi di aplikasi | Semua P0 di 5.2 dan 5.3; `/review/` lama dihapus setelah semua fungsinya ada |
| 3. Model | Ubah, uji, dan riwayat konfigurasi | M2 sampai M5 |
| 4. Lanjutan | Grafik, ekspor, peringatan admin, notifikasi browser | P1 yang tersisa |

Fase 0 dan 1 bisa berjalan bersamaan. Fase 1 sudah berguna tanpa kotak.

## 10. Ukuran keberhasilan

- Waktu median validator per halaman kuning turun dibanding UI sekarang. Ukur dulu angka awalnya sebelum Fase 2.
- Admin tidak perlu masuk ke server untuk mengetahui kenapa satu halaman gagal.
- Porsi isian ragu yang kotaknya tepat, diperiksa dari sampel, minimal 85%.

## 11. Risiko

| Risiko | Penanganan |
| :-- | :-- |
| Kotak salah letak membuat validator mengecek bagian yang keliru | Fase 0; validator tetap melihat seluruh foto; tidak ada kotak tebakan |
| Waktu proses bertambah ±18 detik di Mac untuk halaman kuning dan merah | Halaman lain dikerjakan saat antrean kosong; ukur ulang di GPU server |
| Model mengulang output saat mencari letak | Batas output dan batas waktu sendiri |
| Konfigurasi salah menurunkan mutu semua halaman | Uji sebelum simpan, riwayat, kembali ke versi lama |
| Dua UI review dirawat bersamaan | `/review/` lama dihapus di akhir Fase 2 |

## 12. Keputusan

Disetujui pemilik proyek pada 28 Desember 2026.

| ID | Pertanyaan | Keputusan |
| :-- | :-- | :-- |
| K1 | Dashboard menggantikan `/review/`, atau berdampingan? | Menggantikan, setelah fungsinya setara |
| K2 | Bolehkah validator mengunggah foto? | Ya, untuk proyeknya sendiri |
| K3 | Perlukah notifikasi saat aplikasi tertutup? | Ditunda, karena Web Push melewati server Google, Apple, atau Mozilla. Mulai dari notifikasi saat tab terbuka |
| K4 | Bolehkah admin mengubah model dari UI di produksi? | Ya, dengan pagar di 5.7 |
| K5 | Berapa lama kejadian proses disimpan? | 90 hari |
