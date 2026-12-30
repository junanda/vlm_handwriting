# Desain OCR-VLM System

Acuan tampilan untuk semua layar di `web/dashboard`. Nilainya ada di `src/theme.css`, contohnya di `design/index.html` (buka langsung di browser). Bila dokumen ini berbeda dari `theme.css`, `theme.css` yang benar.

Referensi: gambar contoh dari pemilik proyek (dashboard OCR terang dengan menu samping).

**Design Read:** dashboard operasional untuk validator dan admin yang membaca buku tulisan tangan, gaya terang, bulat, dan ramah dengan satu biru.
**Dial:** ENERGY 2 / RHYTHM 2 / MOTION 2.

## Prinsip

1. **Satu titik utama per layar.** Di Dashboard itu kartu biru penuh "Menunggu dicek", karena satu-satunya angka yang menunggu tindakan orang.
2. **Biru** untuk tindakan, posisi saat ini, dan jumlah halaman.
3. **Ungu** hanya untuk ukuran mutu: akurasi ekstraksi dan keyakinan OCR.
4. **Hijau, kuning, merah** hanya untuk hasil baca dan masalah.
5. **Setiap angka berasal dari database** dan kartunya menyebut asalnya. Bila datanya belum ada, kartu menulis "Belum ada data", bukan 0%.

## Ciri khas

**Tanda halaman:** selembar kertas dengan sudut terlipat. Tanda di dalamnya menunjukkan hasil, jadi tetap terbaca tanpa warna.

## Kartu di Dashboard dan artinya

Kecuali disebut lain, datanya dari `GET /v1/admin/stats` (`app/services/stats.py`).

Semua untuk 7 hari terakhir, kecuali "Menunggu dicek" yang menghitung semua halaman yang masih menunggu.

| Kartu | Arti angkanya | Data |
| :-- | :-- | :-- |
| Menunggu dicek (Pending Reviews) | Halaman yang menunggu orang, termasuk yang gagal dibaca | `todo` di `/v1/admin/overview` |
| Dokumen diproses (Documents Processed) | Halaman yang ada hasil bacanya, dibanding rentang yang sama seminggu sebelumnya (sampai jam yang sama) | `processed` |
| Akurasi ekstraksi (Extraction Accuracy) | Isian yang tidak diubah pengecek, dibagi semua isian pada halaman yang disetujui | `accuracy`; membandingkan `result` dan `reviewed`. Beda huruf besar dan spasi tidak dihitung, begitu juga isian yang memang kosong |
| Status alur kerja (Workflow Status) | Halaman yang tuntas, dibagi halaman yang masuk | `workflow` |
| Keyakinan OCR (OCR Confidence) | Rata-rata keyakinan kata tiap halaman, lalu dirata-rata antarhalaman | `ocr_confidence`. Hanya ada pada Pola 2, dan hanya untuk halaman yang dibaca sejak kolomnya ada |
| Alur persetujuan (Approval Pipeline) | Jumlah halaman yang masuk 7 hari ini di tiap langkah. Satu halaman hanya di satu langkah | `pipeline` |
| Perlu perhatian (Exception Alerts) | Isian diragukan, melanggar aturan, gagal dibaca, foto ulang | `exceptions` |

Akurasi ekstraksi hanya menghitung halaman yang dicek orang, dan yang dicek terutama halaman yang diragukan. Angkanya karena itu cenderung lebih rendah daripada mutu semua halaman.

## Layar

| Layar | Titik utama | Yang khas |
| :-- | :-- | :-- |
| Masuk | Formulir | Gambar tulisan menjadi isian, dengan tanda halaman; tanpa pendaftaran karena akun dibuat admin |
| Dashboard | Menunggu dicek | Setiap warna di grafik menjelaskan artinya |
| Tinjau | Isian yang disorot | Antrean, foto, dan isian berdampingan; di HP foto tetap di atas isian. Kotak di foto: kuning putus-putus untuk ragu, merah penuh untuk melanggar aturan, abu-abu tipis untuk isian lain, garis luar biru untuk isian yang dipilih |
| Unggah | Kotak unggah | Jenis dokumen dipilih dulu; setiap foto punya status sendiri; yang sedang dibaca selalu tampil |
| Proses | Bagian yang bermasalah | Tahap halaman yang sedang dibaca, dan lama tiap tahap |
| Jenis dokumen | Isian yang diambil | Gambar lembar di daftar mengikuti jumlah isian dan kolomnya; pratinjau berubah saat diketik |
| Model | Cara membaca | Kedua pola digambar sebagai urutan; uji dulu, baru simpan |

**Keluar** ada di bawah menu samping, dan di HP di dalam "Menu".

**Penjelasan grafik** muncul saat diarahkan kursor, difokus dengan Tab, atau diketuk. Menunjuk satu warna meredupkan warna lain di semua grafik. Arti singkat tiap warna juga selalu tertulis di kartu "Hasil baca", jadi tidak bergantung pada kursor.

Tanda di foto menunggu letak tulisan dari model (Fase 2). "Lama tiap tahap" ada di `stages` dari `/v1/admin/stats`.

## Mengikuti ukuran layar

| Lebar | Menu | Kartu |
| :-- | :-- | :-- |
| Di bawah 768 px (HP) | Tab di bawah, dalam jangkauan jempol; sisanya di "Menu" | Satu kolom, dua angka kecil berdampingan; baris tabel menjadi kartu |
| 768 sampai 1179 px (tablet) | Rel ikon dengan nama | Dua kolom |
| Mulai 1180 px | Menu lengkap | Dua belas kolom |
| Layar lebar | Menu melebar sampai 280 px | Isi melebar sampai 1680 px; huruf dan jarak ikut membesar |

Susunan kartu mengikuti lebar wadahnya (container query), bukan lebar jendela.

## Keputusan dan alasannya

| Keputusan | Alasan |
| :-- | :-- |
| Biru `#2355e0`, ungu `#6d4bd0` | Dari gambar contoh; digelapkan sedikit supaya teks putih dan teks kecil terbaca |
| Plus Jakarta Sans | Bentuknya bulat dan ramah, dan angkanya sama lebar untuk tabel. Disimpan di `src/fonts` (27 KB, lisensi SIL OFL) supaya jalan tanpa internet |
| Sudut 20, 12, 8 px | Kartu, kontrol, angka kecil; lebih bulat atas permintaan pemilik agar tidak kaku |
| Bayangan tipis pada kartu | Dari gambar contoh, menggantikan garis tepi. Panel dan pesan memakai bayangan lebih kuat karena melayang |
| Tema terang saja | Dari gambar contoh, dan validator membandingkan data dengan foto kertas putih |
| Tanpa framework CSS | Grid dan container query sudah cukup; tidak menambah dependensi |
| Gauge untuk keyakinan OCR | Satu angka terhadap satu batas (70%), batasnya digambar |
| Batang tumbuh sekali saat dibuka | Menunjukkan urutan hari; mati bila perangkat meminta gerak dikurangi |

## Keputusan pemilik terhadap aturan antislop (29 Desember 2026)

- **Dipertahankan:** baris empat kartu angka dengan ikon berlatar warna (R-14). Satu kartu dibuat menonjol, dan setiap kartu punya gambar yang sesuai datanya.
- **Dipertahankan:** akurasi dan keyakinan OCR (R-17), dengan syarat dihitung dari data asli.
- **Tidak dibuat:** hiasan di sudut latar, Invoices, Automation Rules, dan pencarian global, karena tidak ada fungsinya di sistem ini.

## Wajib di setiap layar

- Tautan tebal tanpa garis bawah; garis muncul saat ditunjuk. Tautan ke halaman lengkap sebuah kartu ("Lihat semua") memakai `.more` dengan panah kecil, supaya beda dari tombol.
- Keadaan kosong, memuat, dan gagal, masing-masing menyebut sebab dan langkah berikutnya.
- Kontras teks minimal 4,5 dan bentuk minimal 3. `design/index.html` menghitungnya langsung dari `theme.css`.
- Sasaran sentuh minimal 44 px; bisa dipakai dengan keyboard; Esc menutup panel dan menu.
- Tanpa font, skrip, atau gambar dari luar server.
