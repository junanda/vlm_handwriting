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
| Dashboard, Data, Unggah, Tinjau | Hanya jenis dokumen miliknya | Semua jenis dokumen |
| Kondisi sistem, Proses, Model, Jenis dokumen, Audit | Tidak | Ya |

Sesi berakhir setelah 12 jam (`REVIEW_SESSION_H`). Lima kali salah password mengunci akun selama 15 menit.

## Arti warna

| Warna | Arti | Tindakan |
| :-- | :-- | :-- |
| Hijau | Lolos semua aturan dan model yakin | Tidak perlu, kecuali terpilih sebagai sampel |
| Kuning | Ada isian yang diragukan | Cek isian yang ditandai |
| Merah | Ada aturan yang dilanggar, atau halaman gagal dibaca | Cek seluruh halaman |

## Menu

Di layar lebar menu ada di sisi kiri, di tablet menjadi deretan ikon, dan di HP pindah ke bawah layar. Di HP, Proses, Model, dan Keluar ada di tombol **Menu**.

### Dashboard

"Menunggu dicek" menghitung semua halaman yang menunggu, kapan pun masuknya. Kartu lain menghitung 7 hari terakhir. Angkanya berubah sendiri. Bila sambungan putus, muncul pemberitahuan beserta jam angka terakhir.

| Kartu | Isi |
| :-- | :-- |
| Dokumen diproses | Halaman yang selesai dibaca, dibanding 7 hari sebelumnya |
| Akurasi ekstraksi | Isian yang tidak diubah pengecek, dari halaman yang disetujui |
| Status alur kerja | Bagian halaman masuk yang sudah selesai |
| Keyakinan OCR | Rata-rata keyakinan model OCR pada tiap kata; hanya ada di Pola 2, dan bukan akurasi |
| Alur persetujuan | Jumlah halaman di tiap langkah. "Selesai" mencakup yang disetujui dan yang lolos otomatis |
| Perlu perhatian | Halaman yang perlu ditangani; tekan untuk membuka daftarnya |

Arahkan kursor ke warna di grafik untuk melihat artinya, ketuk di HP, atau pindah dengan `Tab`. Kartu yang belum punya data menulis "Belum ada data".

Admin juga melihat kondisi sistem, dengan masalah di urutan teratas. Rinciannya ada di menu Proses:

| Tertulis | Artinya | Yang dilakukan |
| :-- | :-- | :-- |
| Server model: Tidak menjawab | Halaman menunggu dan dicoba lagi otomatis, paling lama `RUNTIME_WAIT_H` jam | Jalankan ulang server model |
| Worker: Tidak ada yang berjalan | Foto tetap diterima, tetapi tidak dibaca | `sudo systemctl restart ocr-worker` |
| Pembacaan: Tidak bergerak | Ada halaman menunggu, tetapi tidak ada yang dibaca | Lihat menu Proses, lalu `journalctl -u ocr-worker` |
| Penyimpanan foto: Hampir penuh | Ruang kosong di bawah 10% | Periksa retensi: `sudo ocr-admin retention --dry-run` |
| Jam server: Belum tersinkron | Waktu di log bisa keliru | Periksa `chronyc tracking` |

### Pemberitahuan

- **Angka di menu Tinjau dan judul tab** selalu menunjukkan jumlah halaman yang perlu dicek.
- **Pesan di pojok kanan bawah** muncul saat ada halaman baru yang perlu dicek. Halaman yang berdekatan digabung menjadi satu pesan, dan halaman yang masuk saat sambungan putus ikut dihitung. Validator hanya diberi tahu tentang jenis dokumennya.
- **Notifikasi browser** muncul saat Anda sedang membuka tab atau aplikasi lain. Tekan lonceng di Dashboard, lalu **Nyalakan notifikasi**; pengaturan ini berlaku per browser. Isinya hanya jumlah dan jenis dokumen, paling sering sekali per menit. Tab dashboard harus tetap terbuka, dan alamatnya harus HTTPS atau `127.0.0.1`. Chrome di Android tidak mendukungnya.
- **Peringatan admin** muncul di semua menu bila server model atau RabbitMQ tidak menjawab, tidak ada worker, antrean tidak bergerak, atau penyimpanan hampir penuh. Pemeriksaannya setiap 30 detik, dan masalah harus terlihat dua kali berturut-turut. "Tidak bergerak" berarti ada halaman menunggu tetapi tidak ada yang dibaca selama 15 menit di dalam jadwal proses.

Selama menu Tinjau terbuka, pesan di pojok tidak muncul karena antreannya sudah memperbarui diri sendiri.

### Tinjau

1. Pilih halaman di antrean, atau tekan **Mulai dari yang teratas**. Halaman prioritas ada paling atas. Antrean bisa disaring menurut hasil dan jenis dokumen; **Sudah** berisi halaman yang sudah diputuskan.
2. Cocokkan isian dengan foto. Kuning berarti model ragu, merah berarti melanggar aturan; alasannya ada di bawah isian. Aturan dicek ulang setiap kali isian berubah. Baris bisa ditambah atau dihapus.
3. Tekan **Setujui** (Ctrl+Enter, atau Cmd+Enter di Mac). Halaman berikutnya langsung terbuka. Bila masih ada isian yang melanggar aturan, perbaiki, atau tekan **Sudah sesuai foto, setujui**.

**Kotak di foto** menunjukkan letak isian yang perlu dicek: garis kuning putus-putus untuk ragu, garis merah penuh untuk melanggar aturan.

- Tekan kotak untuk membuka isiannya. Sebaliknya, memilih isian menggeser dan memperbesar foto ke kotaknya.
- **F8** atau **Isian berikutnya yang perlu dicek** pindah ke isian berikutnya; Shift+F8 kembali ke yang sebelumnya.
- **Semua kotak** (ikon mata) menampilkan letak semua isian.
- Isian yang tidak ketemu diberi keterangan "Letak di foto tidak ditemukan", dan barisnya disorot bila diketahui. Ini selalu terjadi pada paraf, karena paraf tidak punya teks untuk dicari.
- Halaman tanpa isian yang perlu dicek (hijau, atau sudah diputuskan) langsung menampilkan semua kotak dengan garis abu-abu.
- Untuk halaman kuning dan merah, kotak muncul sekitar 20 sampai 40 detik setelah halaman selesai dibaca. Halaman hijau dan halaman lama dikerjakan saat antrean kosong, yang terbaru lebih dulu. Sebelum itu tertulis "Letak isian di foto belum ditandai".
- Tidak ada kotak untuk halaman yang fotonya sudah dihapus atau yang gagal dibaca, dan untuk baris yang ditambahkan validator.
- Kotak bisa salah tempat. Yang menentukan tetap tulisan di foto.

**Minta foto ulang** wajib disertai alasan, dan alasan itu tampil ke petugas. **Lewati** membuka halaman berikutnya tanpa keputusan.

Perubahan yang belum disimpan tidak hilang diam-diam: pindah halaman meminta konfirmasi, dan bila sesi berakhir perubahan kembali setelah orang yang sama masuk lagi di tab itu. Bila validator lain memutuskan lebih dulu, keputusan Anda ditolak dan halaman bisa dimuat ulang.

Setiap halaman punya alamat sendiri, `/admin/tinjau/<id>`. UI review lama di `/review/` masih bisa dibuka, dan akan dihapus setelah layar ini terbukti cukup.

### Data

Semua halaman, termasuk yang hijau. Saringan tersimpan di alamat halaman, jadi tautannya bisa disimpan atau dibagikan ke pengguna lain yang punya akses.

Membuka satu halaman menampilkan:

- **Foto**, bisa diperbesar, digeser, dan diputar. Di keyboard: `+`, `-`, dan tombol panah. Bila foto sudah dihapus karena retensi, tanggalnya ditulis.
- **Hasil baca**, dengan alasan pada isian yang diragukan. Setelah dicek, hasil model dan hasil koreksi tampil berdampingan; "Hanya yang diubah" menyembunyikan sisanya.
- **Linimasa proses**: tahap, lama, dan percobaan ulang.
- **Riwayat pengguna**: siapa yang mengunggah, membuka, dan memutuskan. Membuka halaman ini juga dicatat.

Fotonya juga memakai kotak: tekan nama isian untuk melihat letaknya di foto, atau tekan kotak untuk menemukan isiannya.

#### Ekspor

**Unduh CSV** dan **Unduh JSON** mengambil semua halaman yang cocok dengan saringan, bukan hanya yang terlihat di layar. Validator hanya mendapat data proyeknya sendiri.

- **CSV** untuk Excel berpengaturan Indonesia: pemisah titik koma, desimal koma, satu baris per baris di buku. Kolom tiap jenis dokumen berbeda, jadi pilih satu jenis dokumen dulu. Waktu memakai jam server.
- **JSON** untuk program lain: data seperti tersimpan di database, dan boleh memuat beberapa jenis dokumen.
- Halaman yang sudah disetujui berisi hasil koreksi, yang lain berisi bacaan model. Kolom **Sumber data** dan **Tinjauan** membedakannya. Untuk data yang sudah dicek saja, pilih Tinjauan "Disetujui".
- Halaman yang belum punya hasil baca tidak ikut; jumlahnya ditulis setelah unduhan.
- Isian yang bisa terbaca Excel sebagai rumus (misalnya diawali `=`) diberi tanda petik `'` di depannya.
- Excel menghapus nol di depan dan membulatkan angka panjang saat CSV dibuka langsung, misalnya nomor registrasi `00123`. Impor lewat **Data > Dari Teks/CSV** dan pilih tipe kolom Teks.
- Paling banyak 5.000 halaman per berkas. Lebih dari itu ditolak; persempit tanggalnya.
- Setiap ekspor dicatat di audit log: siapa, format, saringan, dan jumlah halaman, tanpa isi datanya.

Menu ini hanya untuk melihat. Untuk mengoreksi, tekan **Tinjau dan koreksi**.

### Unggah

1. Pilih jenis dokumen. Pilihan yang salah membuat halaman dibaca dengan isian yang salah.
2. Seret foto ke kotak, atau tekan **Pilih foto**. Foto langsung dikirim, tiga sekaligus.
3. Status tiap berkas berubah sendiri sampai selesai dibaca.

Format yang diterima: JPEG, PNG, HEIC, dan WebP, paling besar 25 MB (`MAX_UPLOAD_MB`). Berkas yang gagal karena jaringan bisa diulang. Berkas yang ditolak server, misalnya PDF, tidak bisa. Foto yang sama untuk jenis dokumen yang sama tidak diproses dua kali; tautannya membuka halaman lama.

Jangan tutup tab sebelum semua foto terkirim. Pindah menu tidak masalah.

### Proses (admin)

Kondisi sistem, halaman yang sedang dibaca beserta tahapnya, dan lama rata-rata tiap tahap.

**Gagal dibaca** muncul bila ada halaman yang berhenti tanpa hasil: server model mati lebih lama dari `RUNTIME_WAIT_H`, halaman melewati batas waktu, atau fotonya tidak bisa dibuka. Perbaiki penyebabnya dulu, lalu tekan **Antrekan ulang semua** (500 halaman sekali tekan). Untuk satu halaman saja, buka halamannya di Data dan tekan **Antrekan ulang**.

- Halaman dibaca dengan pengaturan model yang berlaku sekarang.
- Halaman yang sudah punya hasil baca, sudah diputuskan validator, atau fotonya sudah dihapus tidak bisa diantrekan ulang, jadi tidak ada data yang tertimpa.
- Halaman itu hilang dari Tinjau sampai selesai dibaca. Formulir yang terlanjur terbuka akan ditolak saat disimpan.
- Dicatat di Audit.

Di bawahnya ada log kejadian proses, terbaru di atas. Untuk mencari masalah, pilih Tingkat "Peringatan dan error". Log tidak pernah memuat isi halaman dan dihapus setelah 90 hari (`EVENTS_RETENTION_DAYS`). Log teknis lengkap tetap ada di server: `journalctl -u ocr-worker`.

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

### Jenis dokumen (admin)

Menentukan dokumen apa saja yang bisa dibaca, dan data yang diambil dari masing-masing.

1. **Tambah jenis dokumen**, lalu pilih mulai dari kosong, contoh Invoice atau Struk, atau salinan jenis yang ada.
2. Atur **Isian kepala** (muncul sekali di setiap halaman) dan **Kolom tabel** (berulang di setiap baris). Pratinjau menunjukkan bentuk lembar dan data yang disimpan.
3. Bila perlu, tambahkan **Cek hitungan**. Halaman yang hitungannya tidak cocok menjadi merah. Di **Hitungan total**, isi *pajak bila belum termasuk* kalau pajaknya kadang sudah ada di harga dan kadang ditambahkan; kedua cara diterima.
4. **Uji dengan satu foto** membaca foto dengan isian yang belum disimpan. Foto dan hasilnya tidak masuk ke Data, dan dihapus setelah 7 hari oleh job retensi. Uji ini memakai pengaturan model yang berlaku, dan hanya satu uji yang bisa berjalan, termasuk uji di menu Model. Bila baris total ikut masuk tabel atau kolomnya tertukar, perjelas **Petunjuk untuk model**; contoh Invoice menunjukkan caranya.
5. Centang validator yang boleh mengecek, lalu simpan. Jenis itu langsung bisa dipilih di Unggah.

Yang perlu diketahui:

- Setiap simpan membuat versi baru. Halaman yang sudah dibaca tetap ditampilkan dan dicek dengan versi saat dibaca.
- Nama isian boleh diganti kapan saja. Jenis isian yang sudah disimpan dikunci; untuk menggantinya, hapus isian itu lalu buat yang baru. Data lamanya tidak hilang, dan di CSV keduanya menjadi dua kolom.
- **Muat isinya** di Riwayat versi memuat versi lama ke formulir. Versi itu berlaku setelah disimpan.
- **Arsipkan** menyembunyikan jenis dari Unggah. Halaman dan datanya tetap ada.
- Paling banyak 30 isian kepala dan 15 kolom tabel.
- Bila admin lain lebih dulu menyimpan, simpanan Anda ditolak dan ketikan Anda tetap ada sampai formulir dimuat ulang.
- Isian uang di Tinjau menerima `55.000` atau `55000`. Isian angka memakai koma untuk desimal, dan titik juga dibaca sebagai desimal.

### Audit (admin)

Siapa melakukan apa dan kapan: login, membuka halaman, keputusan, ekspor, perubahan pengaturan model, jenis dokumen, dan akun, penghapusan foto, dan keadaan jam server. Terbaru di atas, 15 catatan per halaman, bisa disaring menurut pengguna, tindakan, tanggal, dan ID halaman. Saringan tersimpan di alamat halaman.

- Yang tercatat hanya nama isian yang diubah, bukan isinya.
- Untuk login yang gagal, nama yang diketik hanya tampil kalau akunnya ada. Orang kadang mengetik password di kolom nama.
- Catatan tidak bisa diubah atau dihapus dari dashboard, dan tidak ikut dihapus oleh retensi.

**Cek keutuhan** menghitung ulang rantai hash seluruh catatan, sama dengan `users verify-audit` di server. Bila ada catatan yang diubah atau dihapus di tengah, nomor pertama yang tidak cocok ditampilkan. Yang tidak bisa diketahui dari pemeriksaan ini: catatan paling akhir yang dihapus, dan rantai yang seluruhnya dihitung ulang oleh orang yang menguasai database. Untuk itu, bandingkan dengan salinan cadangan database.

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
| `theme.css` | Semua warna, ukuran, dan kelas tampilan; aturannya di `DESIGN.md` |
| `lib/Side.svelte` | Menu samping, juga dipakai laci Menu di HP |
| `lib/stats.svelte.ts` | Angka 7 hari terakhir (`/v1/admin/stats`) |
| `lib/tip.svelte.ts`, `lib/Tooltip.svelte` | Penjelasan grafik |
| `lib/Sprite.svelte` | Gambar semua ikon |
| `lib/system.svelte.ts` | Kondisi sistem dan peringatan admin |
| `lib/uploads.svelte.ts` | Antrean unggah; tetap berjalan saat pindah menu |
| `routes/tinjau/`, `lib/Check.svelte`, `lib/Field.svelte` | Layar Tinjau: antrean, satu halaman, satu isian |
| `lib/draft.svelte.ts` | Isian yang sedang dikoreksi, sorotannya, dan kotaknya |
| `lib/boxes.ts` | Letak isian dari API menjadi kotak |
| `routes/jenis-dokumen/`, `lib/TypeEditor.svelte`, `lib/TypePreview.svelte`, `lib/TypeTrial.svelte` | Daftar, formulir, pratinjau, dan uji jenis dokumen |
| `lib/doctype.ts` | Formulir jenis dokumen menjadi definisi untuk API, contoh Invoice dan Struk, dan isi pratinjau |
| `lib/money.ts` | Rupiah; aturan bacanya sama dengan `app/domain/money.py` |
| `lib/Photo.svelte` | Foto dengan zoom, geser, putar, dan kotak |
| `lib/diff.ts` | Membandingkan hasil model dengan koreksi |
| `lib/types.ts` | Bentuk jawaban API. Ditulis tangan: ubah bersama endpoint-nya |
| `lib/text.ts` | Istilah, tanggal, dan format angka |

**Kotak di foto.** Setelah hasil baca tersimpan, worker meminta model menyebut semua tulisan di foto beserta letaknya (`app/services/locating.py`), lalu mencocokkannya ke isian (`app/domain/location.py`). Halaman kuning dan merah dikerjakan langsung; sisanya oleh `Worker.catch_up` saat antrean kosong dan masih dalam `SCHEDULE_WINDOW`, satu halaman setiap kali. Satu halaman dicoba paling banyak tiga kali; server model yang mati tidak dihitung. Kegagalan hanya tercatat sebagai peringatan di log. Ketepatannya diukur dengan `scripts/eval_boxes.py`; hasilnya ada di [PRD bagian 6](prd-dashboard.md#6-bounding-box).

**Pembaruan langsung.** Trigger `pages_notify` mengirim perubahan lewat `NOTIFY`, API meneruskannya ke browser lewat `GET /v1/admin/stream`. Isinya hanya ID, jenis dokumen, dan status; browser lalu mengambil data terbaru lewat API biasa. Setelah sambungan pulih, semua angka diambil ulang karena perubahan selama putus tidak dikirim lagi.

**Menambah menu.** Buat `routes/nama/+page.svelte`, lalu tambahkan tautannya di `lib/Side.svelte`. Izin wajib diperiksa di endpoint (`app/entrypoints/admin_routes.py`); menyembunyikan menu saja tidak cukup.

**Keamanan.** Halaman memakai Content Security Policy yang menolak skrip, gambar, dan sambungan ke luar server. Jangan menambahkan font atau skrip dari CDN.
