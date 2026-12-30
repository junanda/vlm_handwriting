# Skema database

PostgreSQL 16. Tabel dibuat otomatis saat API atau worker pertama kali tersambung, dari SQL di [`app/adapters/db/connection.py`](../app/adapters/db/connection.py). `tests/test_database_doc.py` membandingkan daftar kolom di dokumen ini dengan database, jadi test gagal bila salah satunya tidak ikut diubah.

## Tidak ada ORM

Kode memakai asyncpg dengan SQL langsung, bukan SQLAlchemy atau ORM lain. Bentuk data ditentukan di empat tempat:

| Yang ditentukan | Tempat |
| :-- | :-- |
| Tabel, indeks, trigger | `SCHEMA` di `app/adapters/db/connection.py` |
| Query per tabel | `app/adapters/db/`: `pages.py`, `reviews.py`, `stats.py`, `events.py`, `users.py`, `model_config.py`, `document_types.py`, `audit.py` |
| Isi permintaan HTTP | Model Pydantic di `app/entrypoints/review_routes.py` dan `admin_routes.py` |
| Isian tiap jenis dokumen | Tabel `document_types`; `app/domain/document_type.py` membuat JSON Schema dan aturannya |

Alasannya: hanya ada sembilan tabel, isi halaman berbeda per jenis buku sehingga disimpan sebagai JSON, dan beberapa bagian memakai fitur khusus PostgreSQL (`LISTEN/NOTIFY`, trigger, `ON CONFLICT`, advisory lock). ORM layak dipertimbangkan lagi bila jumlah tabel dan relasinya bertambah banyak.

## Hubungan antartabel

```mermaid
erDiagram
  users ||--o{ sessions : "foreign key"
  users |o..o{ pages : "reviewed_by"
  users |o..o{ audit_log : "actor"
  pages |o..o{ page_events : "page_id"
  pages |o..o{ audit_log : "page_id"
  worker_status }o..o{ pages : "pages"
  model_config |o..o{ pages : "config_version"
  pages |o..o{ config_tests : "page_id"
  document_types |o..o{ pages : "profile, profile_version"
  pages {
    uuid page_id PK
    text profile
    text status
    text gate
    jsonb result
    jsonb reviewed
  }
  users {
    text username PK
    text role
    text_array projects
  }
  sessions {
    text token_hash PK
    text username FK
  }
  page_events {
    bigint id PK
    uuid page_id
    text stage
  }
  audit_log {
    bigint id PK
    text actor
    text action
    text hash
  }
  model_config {
    integer version PK
    jsonb settings
  }
  config_tests {
    uuid test_id PK
    uuid page_id
    jsonb settings
  }
  document_types {
    text name PK
    integer version PK
    jsonb definition
  }
  worker_status {
    text worker_id PK
    uuid_array pages
  }
```

Hanya `sessions.username` yang memakai foreign key. Garis putus-putus adalah hubungan tanpa foreign key, supaya audit log tetap utuh walaupun baris yang dirujuk tidak ada lagi. `profile` dan `profile_version` merujuk ke `document_types`.

## `pages`

Satu baris per foto. Ini sumber kebenaran status halaman; RabbitMQ hanya membawa `page_id`.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `page_id` | uuid | Kunci utama. Bisa dibuat di HP supaya pengiriman ulang tidak menjadi halaman baru |
| `profile` | text | Jenis dokumen, sama dengan `document_types.name` |
| `priority` | text | `high` atau `normal` |
| `sha256` | text | Hash foto. Unik bersama `profile`: foto yang sama tidak diproses dua kali |
| `path` | text | Lokasi foto di `UPLOAD_DIR` |
| `status` | text | `queued`, `processing`, `done`, atau `failed` |
| `gate` | text | `green`, `yellow`, `red`. Kosong sebelum selesai |
| `attempts` | integer | Berapa kali halaman diambil worker |
| `error_count` | integer | Berapa kali gagal karena halamannya sendiri; dibatasi `JOB_MAX_TRIES` |
| `error` | text | Alasan kegagalan terakhir |
| `review_reasons` | jsonb | Daftar teks `"path: pesan"`, isian yang perlu dicek |
| `latency_s` | double precision | Lama pemanggilan model |
| `result` | jsonb | Hasil baca model. Tidak pernah diubah setelah selesai |
| `created_at` | timestamp with time zone | Waktu diterima |
| `enqueued_at` | timestamp with time zone | Waktu masuk RabbitMQ. Kosong berarti belum; worker akan mengantrekannya |
| `started_at` | timestamp with time zone | Mulai diproses pada percobaan terakhir |
| `finished_at` | timestamp with time zone | Selesai atau gagal |
| `review_status` | text | Kosong, `approved`, atau `rephoto` |
| `reviewed` | jsonb | Data yang sudah dicek validator |
| `reviewed_by` | text | Nama pengguna validator |
| `reviewed_at` | timestamp with time zone | Waktu keputusan |
| `review_note` | text | Catatan, misalnya alasan foto ulang |
| `review_version` | integer | Naik setiap keputusan dan setiap diantrekan ulang; mencegah keputusan dari formulir lama |
| `config_version` | integer | Versi `model_config` saat terakhir dibaca; `0` berarti environment. Kosong bila belum dibaca |
| `profile_version` | integer | Versi `document_types` saat terakhir dibaca; halaman selalu ditampilkan, dicek, dan diekspor dengan versi ini. Kosong bila belum dibaca. Halaman yang dibaca sebelum kolom ini ada dianggap versi 1 |
| `ocr_confidence` | double precision | Rata-rata keyakinan kata dari model OCR, 0 sampai 1. Kosong pada Pola 1 dan halaman yang dibaca sebelum kolom ini ada |
| `locations` | jsonb | Letak isian di foto, diisi sesudah `result`: langsung untuk halaman kuning dan merah, saat antrean kosong untuk halaman hijau dan halaman lama. Isinya `model`, `asked` (jumlah isian yang dicari), dan `boxes` berisi `[x1, y1, x2, y2]` per isian, 0 sampai 1 pada foto yang sudah tegak. Kosong bila belum dicari atau pencarian gagal |
| `locate_tries` | integer | Berapa kali letak isian dicari; berhenti setelah 3 |
| `locate_at` | timestamp with time zone | Terakhir kali letak isian mulai dicari |
| `requeued_at` | timestamp with time zone | Terakhir kali diantrekan ulang dari dashboard. Batas tunggu server model dihitung dari sini |
| `photo_deleted_at` | timestamp with time zone | Waktu foto dihapus job retensi. Barisnya tetap ada |

```mermaid
stateDiagram-v2
  [*] --> queued: diterima
  queued --> processing: diambil worker
  processing --> queued: dicoba lagi
  processing --> done: selesai, atau melewati batas waktu (merah)
  processing --> failed: gagal terus
  failed --> queued: diantrekan ulang admin
  done --> queued: diantrekan ulang admin, hanya bila tanpa hasil
  done --> [*]
  failed --> [*]
```

### Isi `result` (envelope 2.0)

| Kunci | Isi |
| :-- | :-- |
| `envelope_version`, `project_id`, `schema_version` | Versi bentuk data dan skema |
| `model`, `pipeline`, `processed_at` | Model yang dipakai, `pola1` atau `pola2`, waktu selesai |
| `source_image_sha256` | Hash foto yang dibaca |
| `document_metadata` | Jenis dokumen, nomor halaman, gerbang, dan alasannya |
| `header_context` | Isian kepala halaman; bentuknya dari skema jenis buku |
| `extracted_records` | Baris catatan; bentuknya dari skema jenis buku |
| `ocr_text` | Teks mentah GLM-OCR, hanya pada `pola2` |
| `quality` | Keyakinan model, lama proses, jumlah token, dan peringatan |

`reviewed` berisi `document_type`, `page_number_detected`, `header_context`, dan `extracted_records` dengan bentuk yang sama.

## `page_events`

Kejadian proses untuk linimasa dan log. Tidak pernah berisi isi halaman. Dihapus setelah `EVENTS_RETENTION_DAYS` hari.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `id` | bigint | Kunci utama, berurutan |
| `at` | timestamp with time zone | Waktu kejadian |
| `page_id` | uuid | Halaman |
| `profile` | text | Jenis buku |
| `stage` | text | `received`, `queued`, `started`, `ocr`, `map`, `read`, `compare`, `validate`, `retry`, `done`, `locate`, `failed` |
| `level` | text | `info`, `warning`, `error` |
| `message` | text | Keterangan singkat, misalnya jenis error |
| `duration_s` | double precision | Lama tahap |
| `attempt` | integer | Percobaan ke berapa |

## `worker_status`

Satu baris per worker yang berjalan, diperbarui setiap beberapa detik. Worker yang tidak terlihat 30 detik dianggap mati. Baris dihapus saat worker berhenti normal.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `worker_id` | text | Kunci utama: `nama-mesin:pid` |
| `started_at` | timestamp with time zone | Mulai berjalan |
| `seen_at` | timestamp with time zone | Terakhir terlihat |
| `pages` | ARRAY | `uuid[]`, halaman yang sedang dikerjakan |
| `config` | jsonb | Konfigurasi model yang dipakai worker, tanpa rahasia |

## `model_config`

Pengaturan model yang disimpan admin dari dashboard. Setiap perubahan adalah baris baru; trigger menolak UPDATE dan DELETE. Worker membaca versi terbaru sebelum setiap halaman. Tabel kosong berarti semua dari environment.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `version` | integer | Kunci utama, naik satu setiap perubahan |
| `created_at` | timestamp with time zone | Waktu disimpan |
| `created_by` | text | Admin yang menyimpan |
| `settings` | jsonb | Semua pengaturan yang bisa diubah, atau `{}` untuk mengikuti environment |
| `changes` | jsonb | `{"nama": [lama, baru]}`, dibanding yang berlaku saat itu |
| `restored_from` | integer | Versi yang dipakai lagi; `0` berarti environment. Kosong bila diisi lewat form |

## `document_types`

Isian dan aturan tiap jenis dokumen. Satu tabel untuk semua jenis; hasil bacanya tetap di `pages.result`. Setiap perubahan adalah baris baru dan versi terbaru yang berlaku; trigger menolak UPDATE dan DELETE.

Saat API, worker, atau perintah di server mulai, file `schemas/*.json` yang jenisnya belum ada dimasukkan sebagai versi 1. Setelah itu isi database yang dipakai. Mengubah filenya tidak berpengaruh dan hanya dicatat sebagai peringatan di log.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `name` | text | Kunci utama bersama `version`, sama dengan `pages.profile` |
| `version` | integer | Mulai dari 1, naik satu setiap perubahan |
| `definition` | jsonb | Judul, petunjuk untuk model, isian kepala (`head`), dan kolom tabel (`rows`). Isian disimpan sebagai array karena JSONB tidak menjaga urutan kunci objek |
| `active` | boolean | `false` berarti diarsipkan: tidak bisa dipilih untuk unggahan baru, tetapi halamannya tetap bisa dibuka |
| `created_by` | text | Admin yang menyimpan, atau `system` untuk isi awal |
| `created_at` | timestamp with time zone | Waktu disimpan |

## `config_tests`

Uji pengaturan model pada satu halaman yang sudah ada, atau uji jenis dokumen yang belum disimpan pada foto yang dikirim khusus untuk itu. Hanya satu uji yang boleh berjalan. Isinya memuat isi halaman, jadi job retensi menghapus baris ini dan foto ujinya setelah 7 hari.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `test_id` | uuid | Kunci utama |
| `page_id` | uuid | Halaman yang dibaca ulang. Baris `pages`-nya tidak berubah. Kosong pada uji jenis dokumen |
| `settings` | jsonb | Pengaturan yang diuji. `{}` pada uji jenis dokumen, yang memakai pengaturan yang berlaku |
| `type_name` | text | Uji jenis dokumen: namanya, atau nama yang akan dipakai |
| `definition` | jsonb | Uji jenis dokumen: definisinya, bentuknya sama dengan `document_types.definition` |
| `path` | text | Uji jenis dokumen: letak fotonya, di `.uji/` dalam `UPLOAD_DIR` |
| `status` | text | `queued`, `running`, `done`, `failed` |
| `result` | jsonb | Hasil baca, bentuknya sama dengan `pages.result` |
| `error` | text | Alasan gagal |
| `created_by` | text | Admin yang meminta |
| `created_at` | timestamp with time zone | Waktu diminta |
| `started_at` | timestamp with time zone | Waktu diambil worker |
| `finished_at` | timestamp with time zone | Waktu selesai |

## `users`

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `username` | text | Kunci utama |
| `password_hash` | text | scrypt |
| `role` | text | `admin` (semua jenis buku) atau `reviewer` |
| `projects` | ARRAY | `text[]`, jenis buku yang boleh dibuka `reviewer` |
| `active` | boolean | `false` berarti akun dimatikan |
| `created_at` | timestamp with time zone | Waktu dibuat |

## `sessions`

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `token_hash` | text | Kunci utama. Hanya hash; token aslinya ada di cookie browser |
| `username` | text | Foreign key ke `users`, ikut terhapus bila akun dihapus |
| `created_at` | timestamp with time zone | Waktu masuk |
| `expires_at` | timestamp with time zone | Batas sesi, dari `REVIEW_SESSION_H` |

## `audit_log`

Siapa melakukan apa. Trigger menolak UPDATE dan DELETE, dan tiap baris membawa hash baris sebelumnya. Tidak ikut dihapus job retensi. Isi yang diketik validator tidak dicatat, hanya nama isian yang berubah.

| Kolom | Tipe | Isi |
| :-- | :-- | :-- |
| `id` | bigint | Kunci utama, berurutan |
| `at` | timestamp with time zone | Waktu |
| `actor` | text | Nama pengguna, atau nama proses (`worker`, `cli`, `retention`) |
| `action` | text | Lihat daftar di bawah |
| `page_id` | uuid | Halaman, bila ada |
| `detail` | jsonb | Rincian sesuai tindakan |
| `prev_hash` | text | Hash baris sebelumnya |
| `hash` | text | SHA-256 dari `prev_hash` dan isi baris ini |

Tindakan: `login`, `login_failed`, `logout`, `view`, `upload`, `approve`, `rephoto`, `photo_delete`, `requeue`, `export`, `config_change`, `config_test`, `document_type_save`, `document_type_archive`, `document_type_reviewers`, `document_type_test`, `user_add`, `user_passwd`, `user_disable`, `clock_synced`, `clock_unsynced`, `clock_unknown`.

## Trigger

| Trigger | Tabel | Fungsi |
| :-- | :-- | :-- |
| `audit_log_append_only` | `audit_log` | Menolak perubahan dan penghapusan |
| `model_config_append_only` | `model_config` | Menolak perubahan dan penghapusan |
| `document_types_append_only` | `document_types` | Menolak perubahan dan penghapusan |
| `pages_notify` | `pages` | Mengirim `NOTIFY` saat halaman dibuat atau status, gerbang, atau tinjauannya berubah. Isinya hanya ID, jenis buku, dan status; dipakai untuk pembaruan langsung di dashboard |

## Mengubah skema

Tidak ada alat migrasi. `SCHEMA` dijalankan setiap kali API atau worker mulai, jadi setiap perintah di dalamnya harus aman diulang.

1. Tambahkan perintah di akhir bagian tabelnya, misalnya `ALTER TABLE pages ADD COLUMN IF NOT EXISTS ...`. Mengubah `CREATE TABLE IF NOT EXISTS` saja tidak berpengaruh pada database yang sudah ada.
2. Beri nilai bawaan atau izinkan kosong, supaya API dan worker versi lama tetap jalan selama pembaruan.
3. Perbarui dokumen ini, lalu jalankan `uv run pytest tests/test_database_doc.py`.

Menghapus kolom atau mengubah tipenya tidak bisa memakai cara ini dengan aman. Buat cadangan dengan `pg_dump`, lalu jalankan perubahannya secara manual saat layanan berhenti.
