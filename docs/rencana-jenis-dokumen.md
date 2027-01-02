# Rencana: page Jenis dokumen

Status: disetujui, termasuk usulan J1 sampai J4. Tahap 1 sampai 5 selesai. Tahap 6 sudah diuji dengan model asli, termasuk tiga foto struk dan bon Indonesia (bagian 13). Invoice dari pemasok belum diuji.

Desain page yang bisa dicoba: `web/dashboard/design/jenis-dokumen.html` (buka langsung di browser).

## 1. Tujuan

Admin menambah jenis dokumen baru, misalnya invoice, dan memilih data yang diambil, dari dashboard. Tidak perlu menyunting file di server, mengubah kode, atau menambah tabel per jenis dokumen.

**Selesai bila:** admin membuat "Invoice" di dashboard, mengujinya dengan satu foto, menyimpannya, lalu foto invoice diunggah, dibaca, dicek validator, dan diekspor tanpa restart.

## 2. Keadaan sekarang

| Bagian | Sekarang | Perlu diubah? |
| :-- | :-- | :-- |
| Hasil baca (`pages.result`, `pages.reviewed`) | Sudah JSONB, bentuknya mengikuti jenis dokumen | Tidak |
| Formulir Tinjau, tabel Data, ekspor | Dibuat dari JSON Schema jenis dokumennya | Sedikit |
| Definisi jenis dokumen | File `schemas/*.json`, dimuat sekali saat API dan worker mulai | Ya, pindah ke database |
| Versi definisi | Tidak ada. Mengubah file ikut mengubah tampilan halaman lama | Ya |
| Uang dan cek hitungan | Belum ada | Ya |

## 3. Penyimpanan

Satu tabel baru untuk **semua** jenis dokumen. Hasil baca tetap di `pages`.

```sql
CREATE TABLE document_types (
    name        text        NOT NULL,            -- 'invoice'; sama dengan pages.profile
    version     integer     NOT NULL,
    definition  jsonb       NOT NULL,            -- isian, aturan, petunjuk
    active      boolean     NOT NULL DEFAULT true,
    created_by  text        NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (name, version)
);
ALTER TABLE pages ADD COLUMN profile_version integer;  -- versi yang dipakai saat dibaca
```

Setiap simpan menambah baris versi baru, sama seperti `model_config`. Versi terbaru yang berlaku.

Contoh `definition`:

```json
{
  "title": "Invoice",
  "writing": "cetak",
  "hint": "Halaman berisi invoice dari penjual.",
  "head": [
    {"key": "nomor_invoice", "label": "Nomor invoice", "type": "teks", "required": true},
    {"key": "total", "label": "Total", "type": "uang", "required": true}
  ],
  "rows": [
    {"key": "jumlah", "label": "Jumlah", "type": "angka", "required": true},
    {"key": "harga_satuan", "label": "Harga satuan", "type": "uang", "required": true},
    {"key": "total_baris", "label": "Total baris", "type": "uang", "required": true}
  ],
  "checks": [{"kind": "kali", "a": "jumlah", "b": "harga_satuan", "c": "total_baris"}]
}
```

**Isian disimpan sebagai array, bukan sebagai JSON Schema.** JSONB tidak menjaga urutan kunci objek, padahal urutan isian menentukan urutan kolom di formulir dan ekspor, dan urutan model membaca. JSON Schema dibuat dari array ini oleh kode.

## 4. Aturan

1. **Halaman lama tidak berubah.** Setiap halaman ditampilkan, dicek, dan diekspor dengan versi yang dipakai saat dibaca. Halaman yang diantrekan ulang memakai versi terbaru.
2. **Kunci dan jenis isian dikunci setelah disimpan.** Labelnya boleh diganti. Untuk mengganti jenisnya, hapus isian lalu buat yang baru, supaya satu kolom tidak berisi angka dan teks sekaligus. Bila namanya sama, server memberi kunci baru, misalnya `harga_2`.
3. **Tidak ada hapus permanen.** Jenis yang tidak dipakai diarsipkan: hilang dari Unggah, tetapi halamannya tetap bisa dibuka. Foto yang telanjur menunggu di HP petugas tetap diterima.
4. **Hanya admin** yang bisa membuat dan mengubah. Setiap perubahan dicatat di Audit.
5. **Dua admin tidak saling menimpa.** Simpan ditolak bila versinya sudah berubah.
6. **Batas:** 30 isian kepala dan 15 kolom, supaya jawaban model tidak terpotong. Angka ini perlu diuji dengan model asli.

## 5. Jenis isian

| Jenis | Disimpan sebagai | Diperiksa |
| :-- | :-- | :-- |
| Teks | teks | wajib |
| Angka | angka | wajib, batas kecil dan besar |
| Uang (Rp) | angka | wajib, format rupiah |
| Tanggal | teks `YYYY-MM-DD` | tanggal yang benar |
| Jam | teks `HH:MM` | jam yang benar |
| Pilihan | teks | termasuk daftar; bisa hanya peringatan |
| Kode berpola | teks | pola seperti `REG-9999` |
| Ya atau tidak | boolean | tidak ada |
| Daftar nama | array teks | tidak ada |
| Tekanan darah | teks `120/80` | batas wajar, sudah ada |

**Uang:** model diminta menulis nominal persis seperti di dokumen, lalu kode mengubah `1.500.000` menjadi `1500000`. Bila model langsung menulis angka, nominal itu bisa menjadi `1.5`. Nominal yang tidak pasti, misalnya `1.5?0.000` atau `5 jt`, dikosongkan dan halamannya kuning; tulisan aslinya ada di pesannya.

**Pola** ditulis dengan `9` dan `A`, bukan regex, supaya mudah dipakai dan tidak bisa membuat server macet.

**Cek hitungan:** perkalian per baris, jumlah kolom, dan hitungan total. Selisih sampai Rp1 diterima. Yang tidak cocok ditandai sebagai pelanggaran aturan, jadi halamannya merah. Hitungan yang memakai nominal kosong dilewati; diskon dan pajak yang kosong dihitung 0.

## 6. Yang ditambah

| Bagian | File | Isi |
| :-- | :-- | :-- |
| Aturan definisi | `app/domain/document_type.py` | Periksa definisi; ubah menjadi JSON Schema dan aturan validasi |
| Database | `app/adapters/db/document_types.py` | Baca, simpan versi, arsipkan |
| Layanan | `app/services/document_types.py` | Simpan dengan cek versi, uji, hak validator |
| API | `app/entrypoints/admin_routes.py` | Endpoint di bawah |
| Page | `web/dashboard/src/routes/jenis-dokumen/` | Daftar dan penyunting |
| Tes | `tests/test_document_types.py`, Playwright | Lihat bagian 9 |

| Endpoint (khusus admin) | Fungsi |
| :-- | :-- |
| `GET /v1/admin/document-types` | Daftar, jumlah halaman, versi |
| `GET /v1/admin/document-types/{name}` | Definisi dan riwayat versi |
| `POST /v1/admin/document-types` | Buat baru |
| `POST /v1/admin/document-types/{name}/versions` | Simpan versi baru. Isian yang salah dijawab per isian: `{"path": "rows[2].mask", "message"}` |
| `POST /v1/admin/document-types/{name}/archive` | Arsipkan atau pakai lagi |
| `POST /v1/admin/document-types/{name}/reviewers` | Atur validator yang boleh mengecek |
| `GET /v1/admin/validators` | Nama validator aktif, untuk dipilih saat membuat jenis baru |
| `POST /v1/admin/document-types/test`, `GET .../test/{id}` | Uji satu foto dengan definisi yang belum disimpan |

Tindakan audit baru: `document_type_save`, `document_type_archive`, `document_type_test`, `document_type_reviewers`.

## 7. Yang diubah

| Bagian | Perubahan |
| :-- | :-- |
| `app/adapters/schema_registry.py` | File `schemas/*.json` menjadi isi awal. Yang belum ada di database dimasukkan sebagai versi 1 saat aplikasi mulai |
| Pemakai `load_profiles` dan `get_profile`: `api.py`, `tus.py`, `review_routes.py`, `admin_routes.py`, `users_cli.py`, `monitor.py`, `retention.py` | Membaca dari database |
| `worker.py`, `pipeline.py`, `locating.py` | Menerima definisi sebagai argumen; versinya dicatat saat halaman diambil |
| `domain/normalize.py`, `domain/validator.py` | Uang dan cek hitungan |
| `adapters/vlm.py` | Kalimat "tulisan tangan" di prompt mengikuti "Isi dokumen". Prompt tiga jenis lama tidak berubah |
| `services/review.py`, `services/export.py` | Memakai versi milik halaman. CSV memuat gabungan kolom semua versi |
| `config_tests` | Bisa memuat foto uji dan definisi, tanpa halaman |
| Dashboard | Menu "Jenis dokumen" di Sistem; label dari definisi; "Jenis buku" menjadi "Jenis dokumen"; format rupiah di Tinjau dan Data |
| Dokumentasi | `database.md`, `dashboard.md`, README, dan `prd-dashboard.md` yang sekarang menulis bahwa skema tidak diubah dari UI |

Tidak berubah: aplikasi HP petugas (daftarnya sudah dari `/v1/profiles`), RabbitMQ, dan cara halaman diantrekan.

## 8. Urutan kerja

Satu commit atau lebih per tahap. Setiap tahap lolos semua tes sebelum lanjut.

1. **Fondasi.** Tabel, isi awal dari file, versi per halaman, semua pemakai membaca dari database. Tampilan belum berubah.
2. **Uang dan cek hitungan.** Aturan murni dengan tes, belum terlihat di dashboard.
3. **API.** Buat, ubah, arsipkan, hak validator, audit.
4. **Page Jenis dokumen.** Daftar, penyunting, pratinjau, sesuai desain. Isian uang di Tinjau harus menerima `55.000` sebagai 55000; isian angka yang ada sekarang membacanya sebagai 55.
5. **Uji dengan foto.** Termasuk penghapusan foto uji setelah 7 hari.
6. **Percobaan invoice** dengan model asli, lalu dokumentasi.

## 9. Pengujian

- Tiga jenis yang ada menghasilkan JSON Schema, aturan, dan prompt yang sama persis sebelum dan sesudah dipindah.
- Halaman versi 1 tetap terbuka, bisa disetujui, dan diekspor setelah versi 2 disimpan.
- Dua admin menyimpan bersamaan: satu ditolak.
- Validator ditolak di semua endpoint baru, dan hanya melihat jenis dokumennya.
- Rupiah: `1.500.000`, `Rp 1.500.000,-`, `1.500.000,50`, kosong, dan karakter yang tidak terbaca.
- Playwright: buat jenis baru, unggah, tinjau, ekspor. Lebar 1440, 820, dan 375 px.

## 10. Risiko

| Risiko | Penanganan |
| :-- | :-- |
| Perpindahan mengubah hasil baca yang sudah baik | Tes kesamaan di atas; file lama tetap ada |
| Worker versi lama tidak mengenal jenis baru | API dan worker dijalankan ulang bersama saat pemasangan |
| Definisi yang kurang baik menurunkan mutu | Uji dulu; versi lama bisa dipakai lagi |
| Mutu baca foto invoice Indonesia belum diketahui | Tiga foto struk dan bon sudah diuji (bagian 13); invoice dari pemasok belum |

## 11. Tidak termasuk

- Unggah PDF. Invoice PDF perlu diubah menjadi gambar dulu.
- Menggabungkan beberapa halaman menjadi satu dokumen.
- Mengenali jenis dokumen otomatis. Pengunggah tetap memilihnya.
- Lebih dari satu tabel di satu halaman.

## 12. Yang perlu diputuskan

| ID | Pertanyaan | Usulan |
| :-- | :-- | :-- |
| J1 | Nama page | "Jenis dokumen", karena invoice bukan buku |
| J2 | Hak validator diatur di page ini? | Ya. Sekarang hanya bisa lewat perintah di server, jadi jenis baru tidak akan terlihat oleh validator |
| J3 | Hitungan tidak cocok berarti merah atau kuning? | Merah, karena nominalnya hampir pasti salah baca atau salah tulis |
| J4 | Unggah PDF ikut dikerjakan? | Tidak, di branch sendiri setelah ini |

## 13. Hasil percobaan dengan model asli

Diuji 30 Desember 2026 dengan Qwen3-VL-4B-Instruct-4bit di Mac, Pola 1, dan contoh "Invoice" dari dashboard. Cara mengulang: `uv run python scripts/eval_invoice.py`. Gambarnya tidak ada di repo karena lisensinya tidak jelas.

| Kelompok | Sebelum | Sesudah perbaikan |
| :-- | --: | --: |
| 3 invoice rupiah tiruan | 92 dari 92 isian | 94 dari 95 |
| 10 foto nota Malaysia, termasuk pajak | 106 dari 156 | 140 dari 156 |
| 14 struk belanja luar negeri | 54 dari 172 | 102 dari 172 |

Invoice tiruan digambar ulang dengan harga termasuk PPN dan baris DPP, jadi jumlah isiannya bertambah.

Di 10 foto itu, tanggal, penjual, dan total benar semua, nomor invoice dan pajak masing-masing 9 dari 10, dan total baris 22 dari 24. Struk panjang masih lemah: baris yang bukan barang ikut masuk tabel, atau jawabannya terpotong. Di uji pertama, 2 dari 4 halaman hijau punya satu isian yang salah. Setelah aturan PPN di bawah, di invoice tiruan dan foto tidak ada lagi halaman hijau yang salah; struk tidak diuji ulang, tetapi tidak ada yang hijau.

Yang diubah karena percobaan ini:

- Jawaban model yang terpotong tidak lagi dibuang semua. Bagian yang utuh dipakai, dan halamannya tetap merah. Mengubah suhu, penalti pengulangan, atau ukuran gambar tidak mencegahnya dengan andal.
- Halaman yang tabelnya tidak terbaca menjadi kuning kalau jenis dokumennya punya kolom wajib. Sebelumnya bisa hijau.
- Petunjuk di contoh "Invoice" menjelaskan apa yang masuk tabel dan arti jumlah, harga satuan, dan total baris.
- Pemilik proyek memastikan harga di invoice sudah termasuk PPN. Cek hitungan contoh "Invoice" sekarang subtotal − diskon = total dan DPP + PPN = total. Isian DPP ditambahkan karena tanpa itu model mengambil DPP sebagai PPN dan halamannya tetap hijau.
- PPN yang kosong atau 0 sementara DPP sama dengan total ditandai kuning, karena pajaknya mungkin terlewat. Validator tetap bisa menyetujuinya. Berlaku untuk rincian total yang juga dihitung oleh cek lain.
- Kode pajak di belakang nominal, seperti `15.00 SR`, dibuang. Hanya kode yang dikenal (SR, ZR, ZRL, ZRE, ES, TX); `5 jt` dan `23.99 E` tetap dikosongkan dan ditandai.

Batasnya:

- Angka rupiah berasal dari gambar buatan komputer yang bersih. Ketepatan pada foto sungguhan belum diketahui.
- Petunjuk dan perbaikan dipilih setelah melihat hasil gambar yang sama, dan jawabannya diketik dari gambar tanpa diperiksa orang kedua. Angka "sesudah" bisa sedikit terlalu bagus.
- Kalau DPP tidak tertulis, model bisa menyalin total ke DPP. PPN yang kosong atau 0 membuat halamannya kuning, jadi invoice tanpa pajak juga bisa kuning dan perlu dilihat sebentar. Kalau DPP kosong, PPN tidak bisa dicek dengan hitungan.
- Invoice yang pajaknya ditambahkan di atas subtotal, atau yang memakai DPP nilai lain (DPP + PPN tidak sama dengan total), menjadi merah walau terbaca benar. Untuk penjual seperti itu, ubah cek hitungannya di page Jenis dokumen.
- Jenis "Invoice" yang sudah disimpan tidak ikut berubah kalau contohnya berubah.

### Foto asli dari Indonesia

Diuji 2 Januari 2027 dengan tiga foto dari pemilik proyek (591 x 1280 piksel): struk minimarket, bon toko yang ditulis tangan, dan tagihan restoran. Tidak satu pun berupa invoice dari pemasok. Cara mengulang: `uv run python scripts/eval_invoice.py --only asli`. Foto dan jawabannya tidak ada di repo.

| Foto | Isian benar | Gerbang | Yang salah |
| :-- | --: | :-- | :-- |
| Struk minimarket | 14 dari 18 | Merah | DPP ikut masuk ke diskon, nomor pesanan menjadi nomor invoice, alamat ikut di penjual |
| Bon tulisan tangan | 13 dari 14 | Merah | Satu angka di kode barang. Tanggal dan total memang tidak lengkap di bonnya |
| Tagihan restoran | 13 dari 34 | Merah | Jumlah dan harga tertukar antarbarang, biaya layanan masuk ke diskon, subtotal dan pajak ikut menjadi baris |
| Semua | 40 dari 66 | | |

Tanggal, subtotal, PPN, dan total benar atau kosong dengan benar di ketiga foto. Semua kesalahan ada di halaman merah. Pengujian kedua memberi jumlah yang sama.

Contoh "Invoice" kurang cocok untuk struk: nomor invoice wajib, tidak ada isian biaya layanan, dan pajak restoran ditambahkan di atas subtotal. Karena itu dibuat contoh kedua.

### Contoh "Struk"

Isinya tanggal, penjual, subtotal, diskon, biaya layanan, DPP, pajak, total, dan tabel barang. Hitungan total menerima pajak yang sudah termasuk di harga maupun yang ditambahkan, jadi struk minimarket dan tagihan restoran memakai jenis yang sama. Cara mengulang: tambahkan `--type struk` pada perintah di atas.

| Kelompok, pada isian yang sama | Jenis "Invoice" | Jenis "Struk" |
| :-- | --: | --: |
| 3 foto asli | 32 dari 57 | 46 dari 57 |
| 14 struk luar negeri | 102 dari 172 | 122 dari 172 |

Petunjuknya disusun sambil melihat tiga foto asli, jadi angka baris pertama bisa terlalu bagus. Empat belas struk luar negeri tidak dipakai untuk menyusunnya.

- Struk minimarket menjadi hijau dengan semua nominal benar; satu nama barang yang cetakannya kabur salah eja. Salah eja nama tidak bisa ditangkap hitungan.
- Di tagihan restoran, layanan, pajak, dan total benar, tetapi tiga dari enam barang masih salah di jumlah atau harganya. Halamannya merah.
- Struk panjang masih lemah, dan jawaban yang berulang atau terpotong masih terjadi. Tidak ada struk luar negeri yang hijau.
- Nomor struk tidak dimasukkan ke contoh: model mengisinya dengan nomor pesanan atau nama pelanggan, dan tidak ada aturan yang bisa menandainya.
- Kalau pajaknya sudah termasuk dan DPP tidak tertulis, pajak yang salah baca tidak tertangkap hitungan.
