# Panduan dashboard

Dashboard ada di `/admin/`. Rancangan dan tahapannya ada di [PRD](prd-dashboard.md), dan isi tabelnya di [skema database](database.md).

## Akun

Dashboard dan UI review memakai akun yang sama. Akun dibuat admin server lewat terminal:

```bash
sudo ocr-admin users add kepala --role admin
sudo ocr-admin users add rina --projects catatan_kesehatan,logbook_operasional
```

| Menu | Validator | Admin |
| :-- | :-- | :-- |
| Ringkasan, Data, Unggah, Tinjau | Hanya jenis buku miliknya | Semua jenis buku |
| Kesehatan sistem, Proses, Model | Tidak | Ya |

Sesi berakhir setelah 12 jam (`REVIEW_SESSION_H`). Lima kali salah password mengunci akun selama 15 menit.

## Arti warna

| Warna | Arti | Tindakan |
| :-- | :-- | :-- |
| Hijau | Lolos semua aturan dan model yakin | Tidak perlu, kecuali terpilih sebagai sampel |
| Kuning | Ada isian yang diragukan | Cek isian yang ditandai |
| Merah | Ada aturan yang dilanggar, atau halaman gagal dibaca | Cek seluruh halaman |

## Menu

### Ringkasan

Menunjukkan halaman yang perlu dicek, yang sedang dibaca, dan jumlah per status. Angkanya berubah sendiri. Bila sambungan putus, muncul pemberitahuan beserta jam angka terakhir.

Admin juga melihat kesehatan sistem, dengan masalah di urutan teratas:

| Tertulis | Artinya | Yang dilakukan |
| :-- | :-- | :-- |
| Server model: Tidak menjawab | Halaman menunggu dan dicoba lagi otomatis, paling lama `RUNTIME_WAIT_H` jam | Jalankan ulang server model |
| Worker: Tidak ada yang berjalan | Foto tetap diterima, tetapi tidak dibaca | `sudo systemctl restart ocr-worker` |
| Pembacaan: Tidak bergerak | Ada halaman menunggu, tetapi tidak ada yang dibaca | Lihat menu Proses, lalu `journalctl -u ocr-worker` |
| Penyimpanan foto: Hampir penuh | Ruang kosong di bawah 10% | Periksa retensi: `sudo ocr-admin retention --dry-run` |
| Jam server: Belum tersinkron | Waktu di log bisa keliru | Periksa `chronyc tracking` |

### Pemberitahuan

- **Angka di menu Tinjau dan judul tab** selalu menunjukkan jumlah halaman yang perlu dicek.
- **Pesan di pojok kanan bawah** muncul saat ada halaman baru yang perlu dicek. Halaman yang berdekatan digabung menjadi satu pesan, dan halaman yang masuk saat sambungan putus ikut dihitung. Validator hanya diberi tahu tentang jenis bukunya.
- **Notifikasi browser** muncul saat Anda sedang membuka tab atau aplikasi lain. Tekan **Nyalakan notifikasi** di Ringkasan; pengaturan ini berlaku per browser. Isinya hanya jumlah dan jenis buku, paling sering sekali per menit. Tab dashboard harus tetap terbuka, dan alamatnya harus HTTPS atau `127.0.0.1`. Chrome di Android tidak mendukungnya.
- **Peringatan admin** muncul di semua menu bila server model atau RabbitMQ tidak menjawab, tidak ada worker, antrean tidak bergerak, atau penyimpanan hampir penuh. Pemeriksaannya setiap 30 detik, dan masalah harus terlihat dua kali berturut-turut. "Tidak bergerak" berarti ada halaman menunggu tetapi tidak ada yang dibaca selama 15 menit di dalam jadwal proses.

UI review (`/review/`) hanya memperbarui daftar antrean dan angka di judul tab. Pesan dan notifikasi browser muncul dari dashboard, jadi biarkan dashboard terbuka di tab lain saat mengecek.

### Data

Semua halaman, termasuk yang hijau. Saringan tersimpan di alamat halaman, jadi tautannya bisa disimpan atau dibagikan ke pengguna lain yang punya akses.

Membuka satu halaman menampilkan:

- **Foto**, bisa diperbesar, digeser, dan diputar. Di keyboard: `+`, `-`, dan tombol panah. Bila foto sudah dihapus karena retensi, tanggalnya ditulis.
- **Hasil baca**, dengan alasan pada isian yang diragukan. Setelah dicek, hasil model dan hasil koreksi tampil berdampingan; "Hanya yang diubah" menyembunyikan sisanya.
- **Linimasa proses**: tahap, lama, dan percobaan ulang.
- **Riwayat pengguna**: siapa yang mengunggah, membuka, dan memutuskan. Membuka halaman ini juga dicatat.

Menu ini hanya untuk melihat. Untuk mengoreksi, tekan **Tinjau dan koreksi**.

### Unggah

1. Pilih jenis buku. Pilihan yang salah membuat halaman dibaca dengan isian yang salah.
2. Seret foto ke kotak, atau tekan **Pilih foto**. Foto langsung dikirim, tiga sekaligus.
3. Status tiap berkas berubah sendiri sampai selesai dibaca.

Format yang diterima: JPEG, PNG, HEIC, dan WebP, paling besar 25 MB (`MAX_UPLOAD_MB`). Berkas yang gagal karena jaringan bisa diulang. Berkas yang ditolak server, misalnya PDF, tidak bisa. Foto yang sama untuk jenis buku yang sama tidak diproses dua kali; tautannya membuka halaman lama.

Jangan tutup tab sebelum semua foto terkirim. Pindah menu tidak masalah.

### Proses (admin)

Log kejadian proses, terbaru di atas. Untuk mencari masalah, pilih Tingkat "Peringatan dan error". Log tidak pernah memuat isi halaman dan dihapus setelah 90 hari (`EVENTS_RETENTION_DAYS`). Log teknis lengkap tetap ada di server: `journalctl -u ocr-worker`.

### Model (admin)

Mengubah cara baca (Pola 1 atau Pola 2), model, ukuran gambar, dan batas keyakinan kata OCR.

1. Ubah isian di form. Nilai yang berlaku sekarang tampil di bawah isian yang berubah.
2. **Uji pengaturan ini** membaca ulang satu halaman yang sudah ada dengan pengaturan baru, tanpa mengubah datanya. Pilih halaman yang sudah dicek validator supaya hasilnya dibandingkan dengan isian yang benar. Uji berjalan juga di luar jadwal proses, dan bergantian dengan halaman lain. Satu halaman belum cukup untuk menilai sebuah model; ulangi pada beberapa halaman.
3. **Simpan dan pakai.** Berlaku mulai halaman berikutnya, tanpa menjalankan ulang apa pun. Halaman yang sedang dibaca tetap memakai pengaturan lama, dan yang sudah selesai tidak dibaca ulang.

**Riwayat** mencatat siapa mengubah apa. "Pakai lagi" mengembalikan versi lama atau pengaturan server; keduanya tersimpan sebagai versi baru. Versi yang dipakai membaca sebuah halaman tampil di detail halaman itu.

Yang perlu diketahui:

- Model hanya bisa dipilih dari yang ditawarkan server modelnya. Dashboard tidak mengunduh atau menyalakan model.
- Server hanya bisa dipilih dari `VLM_BASE_URL`, `OCR_BASE_URL`, dan `MODEL_SERVERS` di `/etc/ocr/ocr.env`, supaya akun admin yang bocor tidak bisa mengirim foto ke server lain. Isinya harus sama untuk API dan worker. Bila server yang dipakai dicabut dari daftar, halaman dibaca dengan pengaturan server dan peringatan muncul di menu ini.
- Setelah ada versi yang disimpan, mengubah `PIPELINE_MODE` atau `VLM_MODEL` di `ocr.env` tidak berpengaruh sampai pengaturan server dipakai lagi.
- `OCR_PROMPT` hanya diatur di server dan bawaannya ditulis untuk GLM-OCR. Ganti juga bila memakai model OCR lain.
- Cara baca yang ditulis di skema sebuah buku tetap menang atas pengaturan ini.

## Untuk pengembang

Butuh Node.js 24, hanya di komputer pengembang.

```bash
cd web/dashboard
npm ci
npm run dev      # http://localhost:5173/admin/, API tetap di port 8100
npm run check    # cek tipe
npm run build    # hasilnya di build/; jalankan ulang API sesudah build pertama
npm test         # build, lalu Playwright di Chrome
```

`npm test` menjalankan `tests/e2e_server.py`: API, PostgreSQL, dan RabbitMQ sungguhan dengan model tiruan. Skema database, antrean, dan folder fotonya dibuat baru dan dihapus lagi. Layanan `docker compose -p ocr up -d` harus berjalan.

Hasil build tidak disimpan di git. Cara memasangnya di server ada di README, bagian Server Ubuntu.

| Berkas di `web/dashboard/src/` | Isi |
| :-- | :-- |
| `routes/` | Satu folder per menu |
| `lib/api.ts` | Panggilan API; sesi yang berakhir memunculkan form masuk |
| `lib/session.svelte.ts` | Pengguna yang sedang masuk |
| `lib/live.svelte.ts` | Pembaruan langsung dan angka ringkasan |
| `lib/notify.svelte.ts` | Pesan halaman baru dan notifikasi browser |
| `lib/ModelForm.svelte`, `lib/ConfigTest.svelte` | Form pengaturan model dan ujinya |
| `lib/system.svelte.ts` | Kesehatan sistem dan peringatan admin |
| `lib/uploads.svelte.ts` | Antrean unggah; tetap berjalan saat pindah menu |
| `lib/diff.ts` | Membandingkan hasil model dengan koreksi |
| `lib/types.ts` | Bentuk jawaban API. Ditulis tangan: ubah bersama endpoint-nya |
| `lib/text.ts` | Istilah, tanggal, dan format angka |

**Pembaruan langsung.** Trigger `pages_notify` mengirim perubahan lewat `NOTIFY`, API meneruskannya ke browser lewat `GET /v1/admin/stream`. Isinya hanya ID, jenis buku, dan status; browser lalu mengambil data terbaru lewat API biasa. Setelah sambungan pulih, semua angka diambil ulang karena perubahan selama putus tidak dikirim lagi.

**Menambah menu.** Buat `routes/nama/+page.svelte`, lalu tambahkan tautannya di `routes/+layout.svelte`. Izin wajib diperiksa di endpoint (`app/entrypoints/admin_routes.py`); menyembunyikan menu saja tidak cukup.

**Keamanan.** Halaman memakai Content Security Policy yang menolak skrip, gambar, dan sambungan ke luar server. Jangan menambahkan font atau skrip dari CDN.
