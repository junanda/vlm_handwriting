# PROJECT BRIEF: SISTEM OCR & EKSTRAKSI DATA DOKUMEN TULIS TANGAN (HANDWRITTEN DOCUMENT PARSER)

> **Revisi 3 — 27 Desember 2026:** keputusan pemilik proyek sudah masuk; arsitektur final = **terpusat + capture offline** (lihat **[Lampiran D](#11-lampiran-d-keputusan-final--arsitektur-terpilih)**).
>
> **Revisi 2 — 23 Desember 2026.** Brief ini telah di-review. Temuan, hasil riset, opsi, dan rekomendasi ada di **[Lampiran C](#10-lampiran-c-hasil-review-riset--opsi-keputusan)**; keputusan yang perlu Anda pilih dirangkum di **[C.6 Checklist Keputusan](#c6-checklist-keputusan-diisi-pemilik-proyek)**. Bagian yang terdampak temuan diberi tanda ⚠️. Versi asli disimpan di `project-brief-ocr-tulisan-tangan.v1-original.md`.
>
> **Konteks tambahan revisi ini:** (1) mesin development = MacBook Pro M1 32 GB; (2) model harus bisa dipindah ke server Ubuntu tanpa mengubah kode; (3) sistem harus tetap bekerja penuh di **daerah terpencil dengan sinyal lemah atau tanpa internet**.

## 1. Ringkasan Eksekutif & Tujuan Proyek
* **Latar Belakang:** Banyak proses pencatatan operasional—mulai dari catatan kesehatan, logbook lapangan, formulir administrasi, hingga catatan rapat—masih dilakukan secara manual (tulisan tangan) di atas buku catatan atau formulir cetak. Proses digitalisasi dan rekapitulasi ke sistem database membutuhkan waktu lama dan rentan salah ketik.
* **Tujuan Utama:** Membangun mesin AI lokal (*on-premise*) yang **modular dan multi-domain** (*reusable across projects*), yang mampu menerima input foto/scan berbagai jenis dokumen atau buku catatan tulisan tangan, mengklasifikasikan kategori dokumennya secara otomatis, membaca tulisan tangan (termasuk istilah khusus, angka, dan tabel), serta mengekstraknya menjadi data terstruktur (**JSON**) sesuai skema proyek yang dipilih.
* **Kepatuhan & Privasi (Constraint Utama):** Karena dapat digunakan untuk memproses dokumen sensitif maupun rahasia perusahaan/instansi (termasuk data rekam medis maupun dokumen internal), seluruh pemrosesan **wajib berjalan 100% secara lokal (*self-hosted / air-gapped*)** tanpa mengirim data ke API *cloud* eksternal demi memenuhi aturan privasi data (seperti UU PDP).

---

## 2. Ruang Lingkup & Alur Kerja Sistem (*End-to-End Pipeline*)
Sistem dirancang menggunakan pendekatan **Schema-Driven Extraction** sehingga satu mesin inti dapat melayani berbagai jenis proyek buku catatan hanya dengan mengganti konfigurasi skema targetnya:

1. **Input Akuisisi & Pemilihan Proyek:** Petugas/sistem mengunggah foto (kamera ponsel/tablet) atau hasil *scan* halaman buku catatan/formulir beserta ID profil proyek (estimasi beban awal **~200 halaman/hari** atau ~6.000 halaman/bulan).
2. **Antrean Pemrosesan (*Async Queue*):** Foto masuk ke sistem antrean (*background worker*) agar pengguna tidak perlu menunggu proses AI selesai sebelum mengunggah halaman berikutnya.
3. **Klasifikasi & Ekstraksi AI (VLM):**
   * **Klasifikasi Otomatis:** Mengidentifikasi jenis halaman atau kategori catatan berdasarkan daftar kategori proyek (misal: `catatan_medis`, `logbook_operasional`, `formulir_survei`, `notulensi_rapat`, `catatan_keuangan`).
   * **Ekstraksi Dinamis:** Membaca teks cetak maupun tulisan tangan bebas/tabel dan memetakannya ke skema JSON baku yang ditentukan untuk kategori tersebut.
4. **Validasi (*Human-in-the-Loop*):** Antarmuka menampilkan foto asli berdampingan dengan hasil JSON/formulir digital. Kolom dengan keyakinan rendah (*low confidence*) atau anomali format (misal: format tanggal tidak valid atau angka di luar batas kewajaran) ditandai otomatis untuk diverifikasi petugas.
5. **Penyimpanan & Retensi:** Data tervalidasi disimpan ke *database* proyek terkait, sedangkan file gambar mentah dijadwalkan untuk dihapus/dianonimkan secara berkala untuk meminimalkan risiko kebocoran data.

---

## 3. Arsitektur Model & Strategi AI
* **Pendekatan:** *End-to-End Vision-Language Model (VLM)* berbasis model *open-source* yang mendukung *dynamic prompt/schema injection*, serta dapat di-*fine-tune* menggunakan adapter **LoRA** terpisah untuk setiap domain proyek tanpa mengganti *base model*.
* **Pola Integrasi Kode (*Portable Architecture*):** Menggunakan antarmuka **OpenAI-Compatible API** (`http://localhost:8000/v1/chat/completions`) sehingga kode aplikasi utama (*backend/frontend*) tidak perlu diubah saat berpindah dari lingkungan *development* (macOS) ke *production* (Ubuntu).

| Tahap | Model Utama | Engine / Runtime | Format Model |
| :--- | :--- | :--- | :--- |
| **Development (MacBook M1 32GB)** | `Qwen2.5-VL-7B-Instruct` | `mlx-vlm` (Metal GPU) | 4-bit MLX |
| **Production (Ubuntu + GPU)** | `Qwen2.5-VL-7B-Instruct` *(+ Multi-LoRA)* | `vLLM` atau `Ollama` | AWQ / GPTQ (4-bit) |
| **Production (Ubuntu CPU-Only)** | `Qwen2.5-VL-3B` / `GLM-OCR (0.9B)` *(atau RapidOCR)* | `llama.cpp` / `Ollama` *(atau ONNX Runtime)* | GGUF (`Q4_K_M`) / ONNX |

> ⚠️ **Catatan revisi:** Model di tabel ini belum final. Qwen2.5-VL sudah bukan generasi terbaru: kini ada Qwen3-VL (2B/4B/8B), Qwen3.5 small (0.8B–9B, multimodal), GLM-OCR 0.9B, dan PaddleOCR-VL. Nama model sebaiknya **tidak di-hardcode**, cukup diatur lewat konfigurasi (`VLM_MODEL`). Lihat **C.2-R1** (pilihan model) dan **C.2-R3** (runtime).

---

## 4. Spesifikasi Infrastruktur & Estimasi Biaya

### A. Lingkungan Development (Tersedia)
* **Perangkat:** MacBook Pro/Air Apple M1, Unified Memory 32 GB.
* **Peran:** Eksplorasi *prompt*, pembuatan dataset latih lintas proyek, *fine-tuning* LoRA lokal, dan pengujian kecepatan *inference* (~2–4 detik/halaman).
* ⚠️ **Catatan revisi:** Estimasi 2–4 detik/halaman untuk model 7B di M1 **tidak realistis**. Satu halaman foto menghasilkan ±1.500–3.000 token gambar (*prefill*) ditambah 300–1.500 token output JSON. Di M1 Pro/Max angka yang lebih wajar adalah **±20–60 detik/halaman** (perlu di-benchmark). Ini tidak masalah untuk development, tapi angka dari Mac jangan dipakai untuk memproyeksikan kecepatan produksi. Lihat **C.2-R9**.

### B. Lingkungan Production (Server Lokal Ubuntu)
Terdapat dua opsi spesifikasi server tergantung ketersediaan anggaran *hardware*:

| Komponen | Opsi 1: Ubuntu dengan GPU *(Direkomendasikan)* | Opsi 2: Ubuntu CPU-Only *(Anggaran Minimal)* |
| :--- | :--- | :--- |
| **Sistem Operasi** | Ubuntu Server 22.04 / 24.04 LTS | Ubuntu Server 22.04 / 24.04 LTS |
| **GPU** | NVIDIA RTX 3060 (12GB VRAM) atau RTX 4060 Ti (16GB VRAM) | Tanpa GPU (*Integrated*) |
| **CPU** | Minimal 6–8 Cores (Core i5 Gen 12+ / Ryzen 5 5600+) | Minimal 8–16 Cores modern dengan AVX2/AVX-512 (Ryzen 7 / Core i7) |
| **RAM** | 32 GB DDR4/DDR5 | 16 GB – 32 GB DDR4/DDR5 |
| **Storage** | 512 GB – 1 TB NVMe SSD (dengan enkripsi LUKS) | 512 GB NVMe SSD (dengan enkripsi LUKS) |
| **Kecepatan Proses** | **2–4 detik/halaman** (200 hal selesai dalam ~10 menit) | **15–40 detik/halaman** (200 hal selesai dalam ~1–2 jam via *queue*) |
| **Estimasi Biaya Rakit** | **Rp15.000.000 – Rp20.000.000** *(sekali beli)* | **Rp8.000.000 – Rp12.000.000** *(sekali beli)* |

> ⚠️ **Catatan revisi:**
> - **RTX 3060 12GB** masih bisa menjalankan model 7–8B 4-bit, tetapi ruang untuk konteks panjang (gambar resolusi tinggi + skema + output) dan *multi-LoRA* jadi sempit. **16 GB VRAM direkomendasikan** sebagai batas minimum "tanpa hambatan".
> - Estimasi **15–40 detik/halaman untuk CPU-only kemungkinan terlalu optimis** untuk VLM 3B, karena encoder gambar di CPU berat. Angka realistisnya ±30–120 detik/halaman, bergantung resolusi. Wajib di-benchmark sebelum membeli hardware.
> - Tabel ini belum memperhitungkan **listrik tidak stabil, panas/debu, dan tidak adanya teknisi di lokasi terpencil**. Spesifikasi per tier yang lebih lengkap ada di **C.2-R9**, dan topologi deployment untuk daerah terpencil di **C.2-R8**.

---

## 5. Keamanan & Tata Kelola Data
1. **Isolasi Jaringan:** Server Ubuntu berjalan di jaringan lokal (LAN/VPN internal) tanpa akses keluar ke internet untuk *inference* AI.
2. **Isolasi Data Antar-Proyek:** Setiap proyek memiliki *namespace*, skema validasi, dan kebijakan retensi dokumen masing-masing.
3. **Enkripsi Penyimpanan & Audit Log:** Mengaktifkan Full Disk Encryption (LUKS) pada Ubuntu Server serta pencatatan *audit log* setiap kali petugas melihat atau mengubah hasil ekstraksi dokumen.

> ⚠️ **Catatan revisi:** Di lokasi terpencil yang sering mati listrik, LUKS biasa akan **menahan server di layar input passphrase** setiap kali server menyala ulang, padahal belum tentu ada operator di lokasi. Perlu mekanisme *auto-unlock* (TPM2 via `systemd-cryptenroll`/Clevis, atau server Tang di LAN). Catatan medis juga termasuk **data pribadi spesifik** menurut UU PDP, sehingga perlu DPIA dan dasar pemrosesan yang jelas. Lihat **C.2-R11**.

---

## 6. Rencana Tahapan Pengerjaan (*Roadmap*)

> ⚠️ **Catatan revisi:** Direkomendasikan menambahkan **Fase 0 (Minggu 0–1): Spike & Benchmark** sebelum Fase 1, yaitu menguji 3–4 kandidat model pada 30–50 foto asli di Mac, supaya pilihan model dan hardware didasarkan pada data. Urutan kerja yang diusulkan ada di **C.5**.
* **Fase 1: Perancangan Core Engine & Skema Dinamis (Minggu 1–2)**
  * Membangun mekanisme *dynamic schema registry* sehingga sistem dapat menerima definisi kolom JSON yang berbeda untuk setiap proyek.
  * Mengumpulkan 200–300 foto sampel dokumen tulisan tangan untuk proyek percontohan (*pilot project*).
* **Fase 2: Prototyping & Multi-LoRA Fine-Tuning di MacBook M1 (Minggu 3–4)**
  * Menjalankan `Qwen2.5-VL-7B-Instruct` via `mlx-vlm` pada MacBook M1 32GB.
  * Melakukan pelabelan (*ground truth*) pada sampel data dan melatih adapter LoRA spesifik domain untuk meningkatkan akurasi pembacaan tulisan tangan yang sulit.
* **Fase 3: Pengembangan API Gateway & Antarmuka Validasi (Minggu 5–6)**
  * Membangun layanan *backend* (antrean tugas + klien API lokal + *rule-based validator*) dan antarmuka *web* (*side-by-side viewer*) bagi petugas untuk memverifikasi hasil OCR.
* **Fase 4: Deployment ke Server Ubuntu & UAT (Minggu 7–8)**
  * Menyiapkan server Ubuntu (instalasi CUDA/vLLM atau llama.cpp, konfigurasi Docker, dan enkripsi disk).
  * Melakukan User Acceptance Testing (UAT) dengan simulasi 200 halaman/hari lintas variasi tulisan tangan dan mengukur tingkat akurasi (*Field-Level Exact Match* & *Character Error Rate*).

---

## 7. Metrik Keberhasilan (*Success Metrics*)
> ⚠️ **Catatan revisi:** Agar angka ≥98% bermakna secara statistik, *test set* klasifikasi perlu minimal ±150–200 halaman per proyek. Dengan 50 halaman, satu kesalahan saja sudah membuat skor turun ke 98%. Test set juga harus **dipisah** dari data latih LoRA. "≥90% kecocokan karakter" setara dengan **CER ≤ 10%**.

* **Akurasi Klasifikasi Dokumen:** ≥ 98% tepat mengenali kategori halaman/dokumen dalam satu proyek.
* **Akurasi Ekstraksi Tulisan Tangan:** ≥ 90% kecocokan karakter pada teks bebas tulisan tangan dan ≥ 95% pada entitas terstruktur (tanggal, angka, kode, nominal) setelah *fine-tuning*.
* **Reusability (Kemudahan Adaptasi Proyek Baru):** Menambahkan proyek/jenis buku catatan baru cukup dengan mendaftarkan file skema JSON tanpa mengubah kode inti sistem.
* **Throughput & Privasi:** Mampu menyelesaikan antrean 200 halaman harian dalam waktu maksimal 15 menit (mode GPU) atau di bawah 2 jam (mode CPU), dengan **0% pengiriman data ke pihak ketiga/internet**.

---

## 8. Lampiran Teknis A: Skema Output JSON Dinamis (Multi-Proyek)

Sistem menggunakan satu struktur pembungkus (*envelope*) standar untuk semua proyek, sementara isi `extracted_data` menyesuaikan profil skema proyek yang dipilih.

> ⚠️ **Catatan revisi (inkonsistensi penamaan):** (a) Teks menyebut `extracted_data`, sedangkan contoh memakai `extracted_records`. (b) Nama profil `catatan_pemeriksaan` tidak cocok dengan nama file `schemas/catatan_kesehatan.json`. (c) Kategori di §2 (`catatan_medis`, dst.) tidak sama dengan `document_type` di contoh (`logbook_harian_teknisi`). (d) Field `confidence` per record adalah **angka yang dilaporkan model sendiri dan tidak terkalibrasi** (lihat C.2-R5). (e) Envelope belum punya `schema_version`, `model_version`, `processed_at`, dan `source_image_sha256` untuk keperluan audit dan reproduksibilitas. Ini perlu diseragamkan di Fase 1.

### A.1. Profil Proyek 1: Buku Catatan Operasional / Logbook Lapangan (`logbook_operasional`)
```json
{
  "project_id": "proj_logbook_lapangan",
  "document_metadata": {
    "document_type": "logbook_harian_teknisi",
    "page_number_detected": 14,
    "classification_confidence": 0.99,
    "needs_human_review": false,
    "review_reasons": []
  },
  "header_context": {
    "tanggal": "2026-12-23",
    "lokasi_atau_unit": "Gardu Induk Mataram - Sektor B",
    "petugas_piket": "Ahmad Fauzi"
  },
  "extracted_records": [
    {
      "jam": "08:30",
      "aktivitas_atau_temuan": "Pengecekan suhu trafo utama (62°C), kondisi normal",
      "status": "Normal",
      "tindak_lanjut": "-",
      "paraf": true,
      "confidence": 0.96,
      "field_flags": []
    },
    {
      "jam": "13:15",
      "aktivitas_atau_temuan": "Kabel sensor panel 3 kendur, dilakukan pengencangan ulang",
      "status": "Selesai",
      "tindak_lanjut": "Monitoring berkala shift sore",
      "paraf": true,
      "confidence": 0.93,
      "field_flags": []
    }
  ]
}
```

### A.2. Profil Proyek 2: Buku Catatan Kesehatan / Formulir Pemeriksaan (`catatan_pemeriksaan`)
```json
{
  "project_id": "proj_catatan_kesehatan",
  "document_metadata": {
    "document_type": "catatan_pemeriksaan_berkala",
    "page_number_detected": 12,
    "classification_confidence": 0.98,
    "needs_human_review": true,
    "review_reasons": [
      "Tulisan tangan pada kolom catatan tindakan kurang jelas"
    ]
  },
  "header_context": {
    "nama_subjek": "Siti Aminah",
    "nomor_registrasi": "REG-2026-0891"
  },
  "extracted_records": [
    {
      "tanggal_periksa": "2026-12-20",
      "keluhan": "Pusing ringan",
      "parameter_vital": {
        "tekanan_darah": "110/70",
        "berat_badan_kg": 58.5
      },
      "tindakan_dan_terapi": "Suplemen 1x1, istirahat ??",
      "pemeriksa": "Bd. Rina",
      "confidence": 0.71,
      "field_flags": ["tindakan_dan_terapi"]
    }
  ]
}
```

---

## 9. Lampiran Teknis B: Struktur Proyek & Kerangka Kode Modular (MacBook M1 & Ubuntu)

Struktur proyek dirancang berbasis **Schema Registry** agar dapat digunakan ulang untuk berbagai kasus OCR dokumen tulisan tangan tanpa mengubah kode *core* ekstraksi.

### B.1. Struktur Direktori Proyek
```text
handwritten-ocr-engine/
├── app/
│   ├── __init__.py
│   ├── config.py           # Konfigurasi endpoint VLM lokal & pengaturan umum
│   ├── schema_registry.py  # Pemuat profil skema & prompt dinamis per proyek
│   ├── extractor.py        # Klien OpenAI-compatible untuk memanggil VLM lokal
│   └── validator.py        # Mesin validasi aturan bisnis/format per proyek
├── schemas/                # Definisi skema JSON & aturan per proyek (mudah ditambah)
│   ├── logbook_operasional.json
│   ├── catatan_kesehatan.json
│   └── notulensi_rapat.json
├── dataset/                # Sampel foto & JSON ground-truth untuk fine-tuning LoRA
├── scripts/
│   └── run_mac_server.sh   # Skrip menjalankan server mlx-vlm di MacBook M1
├── docker-compose.yml      # Konfigurasi deployment produksi di server Ubuntu
├── Dockerfile              # Image layanan backend Python
└── requirements.txt        # Dependensi Python (openai, pydantic, pillow, fastapi)
```

### B.2. Klien Ekstraksi Dinamis & Portabel (`app/extractor.py`) — *direvisi*

> **Perubahan dari v1:** (1) endpoint, nama model, dan batas token dibaca dari *environment*, tidak di-hardcode; (2) gambar diperkecil dulu agar jumlah token gambar terkendali; (3) meminta *structured output* (`response_format` JSON Schema) bila runtime mendukung, dengan *fallback* ke parsing biasa; (4) validasi Pydantic dan retry; (5) MIME type mengikuti file asli; (6) `finish_reason == "length"` (output terpotong) dideteksi, tidak dibiarkan menjadi JSON rusak.

```python
import base64
import io
import json
import os

from openai import OpenAI
from PIL import Image, ImageOps

VLM_BASE_URL = os.getenv("VLM_BASE_URL", "http://localhost:8000/v1")
VLM_MODEL = os.getenv("VLM_MODEL", "ocr-vlm")              # alias, bukan nama model asli
VLM_MAX_TOKENS = int(os.getenv("VLM_MAX_TOKENS", "4096"))
IMG_MAX_SIDE = int(os.getenv("IMG_MAX_SIDE", "1600"))       # batasi token gambar
SUPPORTS_JSON_SCHEMA = os.getenv("VLM_JSON_SCHEMA", "1") == "1"

client = OpenAI(base_url=VLM_BASE_URL, api_key=os.getenv("VLM_API_KEY", "local"))


class ExtractionError(Exception):
    pass


def prepare_image(image_path: str) -> str:
    """Koreksi rotasi EXIF, perkecil sisi terpanjang, kirim sebagai JPEG."""
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    img.thumbnail((IMG_MAX_SIDE, IMG_MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def build_system_prompt(project_config: dict) -> str:
    categories = ", ".join(project_config["allowed_document_types"])
    return f"""Anda adalah mesin OCR dan ekstraksi dokumen tulisan tangan.
Konteks Proyek: {project_config['project_name']}
Instruksi Khusus Domain: {project_config.get('domain_instructions', '')}

Tugas:
1. Klasifikasikan halaman ke salah satu kategori: [{categories}].
2. Baca seluruh teks cetak dan tulisan tangan.
3. Isi JSON sesuai skema yang diberikan. Jangan mengarang nilai.

Aturan:
- Kolom kosong di dokumen -> null. Jangan menebak.
- Karakter yang ragu ganti dengan '?', lalu masukkan nama kolomnya ke field_flags.
- Output HANYA JSON."""


def _call(messages, schema: dict):
    kwargs = dict(model=VLM_MODEL, temperature=0.0, max_tokens=VLM_MAX_TOKENS, messages=messages)
    if SUPPORTS_JSON_SCHEMA:
        kwargs["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "extraction", "schema": schema},
        }
    return client.chat.completions.create(**kwargs)


def extract_handwritten_document(image_path: str, project_config: dict, retries: int = 2) -> dict:
    schema = project_config["output_schema"]          # JSON Schema penuh
    messages = [
        {"role": "system", "content": build_system_prompt(project_config)},
        {"role": "user", "content": [
            {"type": "text", "text": "Klasifikasikan dan ekstrak dokumen ini sesuai skema JSON:\n"
                                     + json.dumps(schema, ensure_ascii=False)},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{prepare_image(image_path)}"}},
        ]},
    ]
    last_err = None
    for _ in range(retries + 1):
        resp = _call(messages, schema)
        choice = resp.choices[0]
        if choice.finish_reason == "length":
            last_err = ExtractionError("Output terpotong: naikkan VLM_MAX_TOKENS / max-model-len")
            continue
        raw = choice.message.content.strip()
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            return json.loads(raw)      # validasi Pydantic/jsonschema dilakukan di validator.py
        except json.JSONDecodeError as e:
            last_err = e
    raise ExtractionError(f"Gagal ekstraksi setelah {retries + 1} percobaan: {last_err}")
```

### B.3. Skrip Menjalankan Server di MacBook M1 (`scripts/run_mac_server.sh`) — *direvisi*

> **Perubahan dari v1:** opsi dan path endpoint `mlx_vlm.server` berubah antar-versi (README resmi menyebut `/chat/completions`, beberapa dokumentasi menyebut `/v1/chat/completions`, dan port default-nya 8080). Jalankan `python -m mlx_vlm.server --help` dan uji dengan `curl` sebelum dipakai. Alternatif: `mlx-openai-server` atau LM Studio (lihat C.2-R2).

```bash
#!/usr/bin/env bash
set -euo pipefail
# Default: kandidat model ditentukan dari hasil Fase 0 (lihat C.2-R1)
MODEL="${VLM_MODEL_PATH:-mlx-community/Qwen2.5-VL-7B-Instruct-4bit}"

python -m mlx_vlm.server --model "$MODEL" --host 127.0.0.1 --port 8000

# Uji cepat (jalankan di terminal lain):
# curl -s http://127.0.0.1:8000/v1/models   # jika 404, coba path tanpa /v1
```

### B.4. Konfigurasi Production Server Ubuntu (`docker-compose.yml`) — *direvisi*

> **Perubahan dari v1:** (1) key `version` sudah usang di Docker Compose v2; (2) `runtime: nvidia` diganti `deploy.resources.reservations.devices`; (3) `--max-model-len` dinaikkan dari 4096 ke 16384 dan jumlah piksel gambar dibatasi; (4) mode offline Hugging Face (`HF_HUB_OFFLINE=1`) agar container tidak mencoba mengakses internet; (5) image di-*pin* ke versi tertentu, bukan `latest`, supaya bisa di-deploy ulang secara offline dengan hasil yang sama; (6) layanan antrean (Redis) dan database ditambahkan; (7) *healthcheck*.

```yaml
services:
  vlm-engine:
    image: vllm/vllm-openai:${VLLM_VERSION}        # pin versi; simpan image sebagai .tar untuk instalasi offline
    container_name: ocr-vlm-engine
    environment:
      - HF_HUB_OFFLINE=1
      - TRANSFORMERS_OFFLINE=1
    volumes:
      - ./models:/models:ro
      - ./adapters:/adapters:ro
    command: >
      --model /models/${VLM_MODEL_DIR}
      --served-model-name ocr-vlm
      --host 0.0.0.0 --port 8000
      --max-model-len 16384
      --gpu-memory-utilization 0.90
      --limit-mm-per-prompt '{"image":1}'
      --mm-processor-kwargs '{"max_pixels": 2073600}'
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
      interval: 30s
      retries: 5
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    command: ["redis-server", "--appendonly", "yes"]   # antrean tetap ada setelah listrik padam
    volumes: ["./data/redis:/data"]
    restart: unless-stopped

  db:
    image: postgres:17-alpine
    environment:
      - POSTGRES_PASSWORD_FILE=/run/secrets/db_password
    volumes: ["./data/pg:/var/lib/postgresql/data"]
    secrets: [db_password]
    restart: unless-stopped

  ocr-backend:
    build: .
    environment:
      - VLM_BASE_URL=http://vlm-engine:8000/v1
      - VLM_MODEL=ocr-vlm
      - REDIS_URL=redis://redis:6379/0
    volumes:
      - ./uploads:/app/uploads
      - ./schemas:/app/schemas:ro
    depends_on:
      vlm-engine: { condition: service_healthy }
      redis: { condition: service_started }
      db: { condition: service_started }
    ports:
      - "0.0.0.0:8080:8080"   # dibuka ke LAN lokal agar tablet petugas bisa mengakses; batasi dengan firewall
    restart: unless-stopped

secrets:
  db_password:
    file: ./secrets/db_password.txt
```

> Untuk tier CPU/iGPU, layanan `vlm-engine` diganti `llama.cpp` (`llama-server` dengan `--mmproj`) atau Ollama. Keduanya juga menyediakan endpoint OpenAI-compatible, jadi kode backend tidak berubah. Siapkan `docker-compose.cpu.yml` terpisah sebagai *override*.

---

## 10. Lampiran C: Hasil Review, Riset & Opsi Keputusan

Lampiran ini berisi (C.1) daftar temuan, (C.2) hasil riset per topik beserta opsi dan rekomendasi, (C.3) daftar perbaikan, (C.4) pertimbangan khusus daerah terpencil, (C.5) usulan urutan kerja, dan (C.6) checklist keputusan untuk Anda pilih.

> **Catatan metodologi:** Angka kecepatan dan akurasi di lampiran ini adalah **estimasi dari riset publik** (blog vendor, makalah arXiv, dokumentasi). Belum ada benchmark yang diuji khusus pada tulisan tangan berbahasa Indonesia. Semua angka harus dikonfirmasi lewat benchmark Fase 0 dengan foto dokumen asli proyek.

### C.1. Ringkasan Temuan

| ID | Temuan | Dampak | Prioritas |
| :-- | :-- | :-- | :-- |
| T1 | Pilihan model (Qwen2.5-VL) belum divalidasi. Sudah ada generasi lebih baru dan model OCR khusus. | Akurasi/kecepatan mungkin bukan yang terbaik | **Tinggi** |
| T2 | `--max-model-len 4096` terlalu kecil untuk gambar + skema + output | Request gagal/terpotong di produksi | **Tinggi** |
| T3 | `max_tokens=1500` bisa memotong JSON halaman tabel padat | JSON rusak → halaman gagal diproses | **Tinggi** |
| T4 | Parsing JSON lewat `replace()` rapuh, tanpa *structured output*, validasi, atau retry | Gagal parse secara acak | **Tinggi** |
| T5 | Nilai `confidence` dari model tidak terkalibrasi | *Flag review* tidak bisa diandalkan | **Tinggi** |
| T6 | Estimasi kecepatan M1 (2–4 dtk) dan CPU (15–40 dtk) terlalu optimis | Salah beli hardware / target throughput meleset | **Tinggi** |
| T7 | Brief belum memperhitungkan daerah terpencil: listrik padam, tanpa internet, tanpa teknisi, akses tablet ke server | Sistem tidak bisa dipakai di lapangan | **Tinggi** |
| T8 | LUKS tanpa *auto-unlock* → server tertahan saat boot setelah listrik padam | Layanan mati sampai ada orang datang ke lokasi | **Tinggi** |
| T9 | Endpoint `mlx_vlm.server` belum diverifikasi (path `/v1` dan port berbeda antar-versi) | Kode tidak portabel seperti klaim brief | Sedang |
| T10 | Multi-LoRA di atas model AWQ untuk VLM belum terbukti. Adapter yang menyentuh `embed_tokens` dilaporkan gagal di model GPTQ. | Strategi LoRA per domain bisa gagal di produksi | Sedang |
| T11 | Stack antrean, DB, frontend, dan alat pelabelan belum ditentukan | Fase 3 tidak bisa dimulai tanpa keputusan | Sedang |
| T12 | Inkonsistensi penamaan di skema contoh; envelope tanpa versi skema/model | Data sulit diaudit dan dimigrasi | Sedang |
| T13 | Ukuran test set terlalu kecil untuk target 98%; belum ada pemisahan train/test | Metrik keberhasilan tidak valid | Sedang |
| T14 | Docker Compose memakai sintaks usang, image `latest`, tanpa mode offline HF | Deploy offline gagal/tidak reproducible | Sedang |
| T15 | Belum ada *preprocessing* gambar (rotasi EXIF, perkecil, *deskew*) | Token boros, akurasi turun untuk foto miring | Sedang |
| T16 | Kewajiban UU PDP untuk data kesehatan (data pribadi spesifik) belum dijabarkan | Risiko kepatuhan | Sedang |
| T17 | Update sistem/model di lokasi tanpa internet belum direncanakan | Sistem tidak bisa dipelihara | Sedang |

---

### C.2. Hasil Riset, Opsi & Rekomendasi

Setiap topik berisi opsi yang bisa Anda pilih. **⭐ = rekomendasi saya**, tetapi keputusan akhir ada di Anda (lihat C.6).

#### R1 — Pilihan Model VLM/OCR

| Opsi | Ukuran | Kelebihan | Kekurangan | Cocok untuk tier |
| :-- | :-- | :-- | :-- | :-- |
| A. Qwen2.5-VL-7B (brief asli) | 7B | Ekosistem matang, banyak versi AWQ/GGUF/MLX | Generasi lama; Qwen3-VL-8B dilaporkan lebih unggul | GPU |
| B. **Qwen3-VL-8B / 4B** ⭐ | 4B / 8B | Di benchmark *OmniHandwritingOCR*, 8B mendapat skor agregat tertinggi di antara MLLM yang diuji, bahkan melampaui Qwen2.5-VL-72B. Bisa di-fine-tune di mlx-vlm. Versi 4B lebih ringan. | Hasil sangat bergantung prompt; dilaporkan kadang mengabaikan key skema (perlu *structured output*) | GPU (8B), GPU kecil/iGPU (4B) |
| C. Qwen3.5 small (2B/4B/9B) | 0.8–9B | Multimodal native, rilis 2026; 9B kira-kira setara Qwen3-VL-8B | Dukungan runtime (vLLM/mlx/llama.cpp) perlu dicek per versi | GPU / iGPU |
| D. GLM-OCR | 0.9B | Sangat ringan, lisensi MIT, didukung vLLM/SGLang/Ollama. Di satu uji blog: 94,6% kata pada catatan tulisan tangan, CER terendah pada uji resep dokter. | Model OCR murni: **tidak mengklasifikasi dan tidak mengisi skema** sendiri. Perlu tahap kedua (LLM teks) untuk memetakan ke JSON. | CPU/iGPU, edge |
| E. PaddleOCR-VL | 0.9B | Skor tinggi di OmniDocBench, Apache 2.0, ekosistem matang | Sama seperti D (OCR, bukan ekstraksi skema); handwriting dinilai "Good", bukan terbaik | CPU/iGPU |

**Dua pola arsitektur yang bisa dipilih:**
- **Pola 1 — End-to-end VLM** (sesuai brief): satu model langsung mengklasifikasi dan mengeluarkan JSON. Lebih sederhana, tetapi butuh model ≥4B.
- **Pola 2 — Dua tahap:** OCR ringan (GLM-OCR/PaddleOCR-VL) → teks/markdown → LLM teks kecil mengisi skema. Lebih ringan dan bisa jalan di CPU, tetapi konteks visual (posisi kolom tabel, centang paraf) bisa hilang.

**⭐ Rekomendasi:** Jangan putuskan model di atas kertas. Jalankan **bake-off di Fase 0** pada 30–50 foto asli: Qwen3-VL-8B, Qwen3-VL-4B, Qwen2.5-VL-7B (baseline), dan GLM-OCR (+LLM teks) untuk jalur CPU. Ukur CER, *field exact match*, kecepatan, dan tingkat JSON valid. Arsitektur dibuat agar model bisa diganti lewat konfigurasi (`VLM_MODEL`), sehingga Pola 1 dan Pola 2 bisa didukung dengan antarmuka yang sama.

#### R2 — Runtime Development di MacBook M1 32 GB

| Opsi | Catatan |
| :-- | :-- |
| A. `mlx_vlm.server` ⭐ (untuk inference + LoRA) | Satu paket untuk inference **dan** fine-tuning LoRA (Qwen2/2.5/3-VL didukung). Server FastAPI kompatibel OpenAI, tetapi **path endpoint dan port berbeda antar-versi** (README: `/chat/completions`; dokumentasi lain: `/v1/chat/completions`; port default 8080). Perlu verifikasi. |
| B. `mlx-openai-server` | Membungkus mlx-vlm, menyediakan `/v1/chat/completions` di port 8000 secara konsisten. Cocok bila opsi A bermasalah. |
| C. LM Studio (engine MLX) | GUI, API OpenAI-compatible, mudah untuk eksplorasi prompt. Kurang cocok untuk otomasi/CI. |
| D. Ollama di Mac | **Paling dekat dengan produksi** jika produksi juga memakai Ollama, dan mendukung `format` JSON Schema. Di Mac tidak memakai MLX, jadi lebih lambat. |

**⭐ Rekomendasi:** A untuk eksperimen dan LoRA; uji juga D jika di C.6 Anda memilih Ollama untuk produksi, supaya perilaku *structured output* sama di dev dan prod.

#### R3 — Runtime Produksi Ubuntu

| Runtime | Structured output | Multi-LoRA | Batching/konkurensi | Cocok untuk |
| :-- | :-- | :-- | :-- | :-- |
| **vLLM** ⭐ (GPU) | Ya (`response_format` json_schema / guided decoding) | Ya untuk AWQ/GPTQ (adapter dinamis). Belum terkonfirmasi untuk VLM AWQ; adapter yang mengubah `embed_tokens` bermasalah. | Sangat baik (*continuous batching*) | Tier GPU, beban ≥200 hal/hari |
| Ollama | Ya (`format` = JSON Schema) | Terbatas (adapter di-*bake* lewat Modelfile) | Cukup | Setup paling sederhana, tier GPU kecil/iGPU |
| llama.cpp `llama-server` | Ya (grammar / json_schema) | Ya (`--lora`), dukungan VLM tergantung versi | Cukup | Tier CPU/iGPU (Vulkan), edge. Catatan: ada laporan encoder gambar (mmproj) di llama-server **jauh lebih lambat** untuk gambar besar, jadi resolusi harus dibatasi. |

**⭐ Rekomendasi:** vLLM untuk tier GPU, llama.cpp/Ollama untuk tier CPU/iGPU. Backend hanya berbicara ke endpoint OpenAI-compatible dengan alias model `ocr-vlm`, sehingga runtime bisa diganti tanpa mengubah kode.

#### R4 — Keandalan Output JSON

- **Masalah:** Model bisa menyisipkan teks pengantar atau code fence, mengganti nama key, atau terpotong.
- **Opsi:** (A) prompt + parsing biasa (brief v1); (B) ⭐ **structured output / constrained decoding** (vLLM, Ollama, dan llama.cpp semuanya mendukung) + validasi Pydantic/JSON Schema + retry; (C) B ditambah "repair pass": kirim ulang error validasi ke model.
- **⭐ Rekomendasi:** B, dengan C sebagai cadangan. Di mlx-vlm, dukungan structured output perlu dicek. Jika tidak ada, gunakan parsing + validasi di dev saja.

#### R5 — Confidence & Penandaan *Human Review*

- **Masalah:** Angka `confidence: 0.96` yang ditulis model ke JSON tidak terkalibrasi, sehingga tidak bisa dijadikan dasar keputusan.
- **Opsi sinyal yang lebih andal (bisa dikombinasikan):**
  1. ⭐ **Validator berbasis aturan** per skema: format tanggal, rentang nilai (misal tekanan darah 60–250), regex kode registrasi, kolom wajib.
  2. ⭐ **Penanda `?`** yang diminta di prompt → masuk ke `field_flags`.
  3. **Logprob token** (vLLM/llama.cpp mendukung): rata-rata probabilitas token per field sebagai *confidence* yang lebih jujur.
  4. **Self-consistency:** jalankan 2× (misal dengan resolusi berbeda), lalu bandingkan. Field yang berbeda di-flag. Biaya: 2× waktu proses.
  5. **Pembacaan ganda lintas model** (OCR ringan vs VLM). Field yang tidak cocok di-flag.
- **⭐ Rekomendasi:** 1 + 2 + 3 sejak awal. Gunakan 4 hanya untuk proyek berisiko tinggi (medis). Ambang flag dikalibrasi dari data pilot.

#### R6 — Preprocessing Gambar & Anggaran Token

- Pada model Qwen-VL, satu token gambar mewakili blok ±28×28 piksel. Foto ponsel 12 MP tanpa dibatasi bisa menghasilkan >10.000 token, sehingga lambat dan melewati batas konteks.
- **⭐ Rekomendasi:** koreksi rotasi EXIF → *crop* halaman/*deskew* (opsional, OpenCV) → batasi sisi terpanjang ±1.600 px atau `max_pixels` ±2 MP (±2.000–2.700 token) → JPEG q90. Resolusi optimal ditentukan di Fase 0, karena tulisan kecil mungkin butuh resolusi lebih tinggi.
- Anggaran konteks per request: gambar (±2.500) + system prompt & skema (±1.000–2.000) + output (±500–3.000), sehingga **minimal 8K, aman 16K**.

#### R7 — Strategi Fine-Tuning LoRA

| Opsi | Kelebihan | Kekurangan |
| :-- | :-- | :-- |
| A. Multi-LoRA dinamis per domain (brief asli) | Satu base model untuk banyak proyek | Belum terbukti untuk VLM AWQ di vLLM; tidak semua runtime CPU mendukung |
| B. ⭐ **Mulai tanpa LoRA (prompt + few-shot), lalu LoRA hanya jika metrik belum tercapai** | Hemat waktu; data label dipakai dulu untuk evaluasi | Mungkin tidak mencapai target 95% tanpa fine-tune |
| C. LoRA di-*merge* ke base model per proyek, lalu dikuantisasi ulang | Paling kompatibel dengan semua runtime | Satu model per proyek → butuh lebih banyak disk/VRAM bila multi-proyek di satu server |

- **Training di M1 32 GB:** mlx-vlm mendukung LoRA/QLoRA untuk Qwen2.5-VL/Qwen3-VL. Model 4B layak; 7–8B mungkin bisa dengan batch 1 + *gradient checkpointing* + rank kecil, tetapi lambat. **Alternatif:** sewa GPU cloud hanya untuk *training*, menggunakan **data sintetis/anonim**, bukan data asli (harus dikonfirmasi apakah diizinkan kebijakan privasi).
- **Penting:** konfigurasi LoRA jangan menyertakan `embed_tokens`/`lm_head` agar kompatibel dengan model AWQ/GPTQ di vLLM.
- **⭐ Rekomendasi:** B, lalu A jika lolos uji kompatibilitas; C sebagai cadangan.

#### R8 — Topologi Deployment untuk Daerah Terpencil

Target "tanpa delay" di daerah sinyal lemah hanya tercapai bila **inferensi dilakukan di dekat petugas**, bukan di server pusat yang harus dijangkau lewat internet.

| Opsi | Cara kerja | Kelebihan | Kekurangan |
| :-- | :-- | :-- | :-- |
| A. **Server pusat saja** (brief asli) | Tablet mengunggah ke server pusat via internet/VPN | Hardware cuma satu, perawatan mudah | **Tidak berfungsi** saat sinyal hilang; unggah foto besar via sinyal lemah lambat |
| B. ⭐ **Edge node per lokasi + sinkronisasi *store-and-forward*** | Mini server di lokasi (puskesmas/kantor lapangan) memproses semuanya secara lokal. Tablet terhubung lewat Wi-Fi lokal (tanpa internet). **Hanya JSON tervalidasi** (kecil, beberapa KB) yang dikirim ke pusat saat ada sinyal. | Bekerja 100% offline; data mentah tidak meninggalkan lokasi (bagus untuk privasi); sinkronisasi hemat kuota | Butuh hardware per lokasi; perlu mekanisme update offline dan pemantauan jarak jauh |
| C. **Hybrid: capture offline di tablet, proses di pusat** | Aplikasi tablet menyimpan foto (antrean lokal), lalu mengunggah saat ada sinyal | Hardware lokasi cuma tablet | Hasil baru tersedia setelah sinyal ada (bisa berhari-hari); validasi petugas tertunda |
| D. **On-device di tablet/laptop** | Model kecil (≤2B) jalan langsung di perangkat | Tanpa server sama sekali | Akurasi rendah untuk tulisan tangan sulit; tablet Android kelas menengah terlalu lambat |

**⭐ Rekomendasi:** **B** untuk lokasi dengan volume ≥50 halaman/hari, **C** untuk lokasi kecil. Arsitektur aplikasi dibuat sama untuk keduanya: tablet selalu menyimpan dulu ke antrean lokal, lalu mengirim ke "server terdekat yang tersedia" (edge atau pusat).

#### R9 — Spesifikasi Hardware per Tier

Definisi "**berjalan optimal tanpa hambatan**" yang dipakai di sini: antrean harian 200 halaman selesai ≤15 menit, yaitu ≥13 halaman/menit atau ≤4,5 detik/halaman (efektif, dengan *batching*), tanpa *out-of-memory*, dan model 7–9B 4-bit bisa dijalankan dengan konteks 16K.

> Harga adalah perkiraan pasar Indonesia akhir 2026 (RTX 5060 Ti 16GB di marketplace ±Rp8–10 juta). Cek ulang sebelum membeli. Kecepatan adalah **estimasi** yang harus dikonfirmasi di Fase 0/benchmark hardware.

| Tier | Spesifikasi | Model yang realistis | Estimasi kecepatan | 200 hal/hari | Daya | Estimasi biaya |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| **Dev (tersedia)** | MacBook Pro M1 (Pro/Max) 32 GB | s.d. 8B 4-bit (MLX); LoRA 4B nyaman, 7–8B terbatas | ±20–60 dtk/hal | Tidak relevan | — | — |
| **Edge Minimal** (CPU/iGPU) | Mini PC Ryzen 7 8845HS / Ryzen AI 9 HX 370 (iGPU Radeon 780M/890M), **RAM 32 GB** (dual-channel), NVMe 1 TB | 2–4B Q4 (llama.cpp Vulkan) atau GLM-OCR + LLM teks kecil | ±30–120 dtk/hal | ±2–6 jam (diproses semalaman) | 35–65 W (cocok dengan UPS/surya) | ±Rp9–15 jt |
| **Edge GPU — minimum "tanpa hambatan"** ⭐ | CPU 6–8 core (Ryzen 5 7600 / Core i5-13400), RAM 32 GB, **GPU 16 GB VRAM** (RTX 5060 Ti 16GB / RTX 4060 Ti 16GB), NVMe 1 TB, PSU 650W 80+ Gold, **UPS ≥1500 VA** | 7–9B AWQ (vLLM), konteks 16K, LoRA | ±3–8 dtk/hal tunggal; lebih cepat efektif dengan batching | **±10–20 menit** | ±250–350 W saat beban | ±Rp18–24 jt (+UPS ±Rp2–4 jt) |
| **Edge GPU — hemat** | Sama, GPU RTX 3060 12GB | 7–8B AWQ, konteks 8K, multi-LoRA terbatas | ±4–10 dtk/hal | ±15–30 menit | ±250 W | ±Rp14–18 jt |
| **Pusat / multi-lokasi** | GPU 24–32 GB (RTX 4090/5090) atau 2× 16 GB, RAM 64 GB | 8B fp16/AWQ + multi-LoRA, atau model lebih besar | ±1–3 dtk/hal efektif | <10 menit; ribuan hal/hari | 450–700 W | ±Rp45–80 jt |
| **Ultra-low-power** (opsional) | NVIDIA Jetson Orin Nano Super 8 GB | ≤2B (memori 8 GB dipakai bersama CPU/GPU dan sangat sempit) | Belum ada data VLM yang terkonfirmasi | Perlu uji | 7–25 W | ±Rp5–8 jt |

**Catatan spesifikasi penting:**
- **RAM 32 GB adalah batas bawah** di semua tier (OS + Docker + Postgres + Redis + model di CPU/iGPU).
- **VRAM menentukan segalanya** di tier GPU: 16 GB memberi ruang untuk model 8B 4-bit (±6 GB) + KV-cache 16K + batching. Dengan 12 GB masih bisa, tetapi sempit.
- **Storage NVMe** (bukan HDD/SATA): untuk memuat model dengan cepat setelah listrik padam.
- **BIOS: "Restore on AC power loss = Power On"** agar server menyala sendiri setelah listrik kembali.
- **Lokasi panas/berdebu:** pilih casing dengan filter debu, atau mini PC industri/fanless untuk Edge Minimal.

**⭐ Rekomendasi:** Tier **Edge GPU 16 GB** sebagai standar "tanpa hambatan". Edge Minimal untuk lokasi kecil atau yang dayanya sangat terbatas. Sebelum membeli dalam jumlah banyak, **beli 1 unit untuk benchmark** dulu.

#### R10 — Stack Aplikasi (Backend, Antrean, DB, Frontend, Pelabelan)

| Komponen | Opsi | ⭐ Rekomendasi & alasan |
| :-- | :-- | :-- |
| Backend API | FastAPI / Django | **FastAPI**: sesuai brief, async, ringan |
| Antrean | Celery, RQ, arq, Dramatiq, atau tabel Postgres (`SKIP LOCKED`) | **arq/RQ + Redis (AOF aktif)** untuk kesederhanaan; **antrean di Postgres** jika ingin komponen paling sedikit di edge |
| Database | PostgreSQL / SQLite | **PostgreSQL** (JSONB untuk `extracted_data`, *schema per proyek* untuk isolasi). SQLite hanya untuk tablet/offline. |
| Frontend validasi | React/Vue SPA, HTMX + Jinja | **React/Vue SPA** untuk *side-by-side viewer* (zoom gambar, highlight field) |
| Aplikasi capture di tablet | PWA, Flutter, Capacitor | Lihat catatan di bawah ⬇️ |
| Alat pelabelan *ground truth* | Label Studio (self-hosted), atau UI validasi sendiri | **UI validasi sendiri** dengan mode "label": hasil koreksi petugas otomatis menjadi data latih. Label Studio untuk awal Fase 2. |

**Catatan aplikasi capture (penting untuk offline):**
- **PWA** mudah dibuat, tetapi **Service Worker dan akses kamera mensyaratkan HTTPS**. Di LAN tanpa internet tidak ada sertifikat publik, jadi harus memasang *local CA* di setiap tablet. Background Sync API **hanya ada di Chromium** (tidak di Safari/iOS), sehingga butuh *fallback* polling `online` event.
- **Flutter / Capacitor (aplikasi native Android)** tidak terkena batasan HTTPS/Service Worker, lebih andal untuk antrean offline dan kamera, dan bisa diinstal lewat APK tanpa Play Store.
- **⭐ Rekomendasi:** **Aplikasi native Android (Flutter atau Capacitor)** jika perangkat lapangan adalah tablet Android; PWA hanya jika perangkat beragam dan bisa dipasangi sertifikat lokal.

#### R11 — Keamanan, Privasi & Kepatuhan Tambahan

1. **LUKS auto-unlock:** ⭐ TPM2 (`systemd-cryptenroll --tpm2-device=auto`) untuk edge node tunggal, atau **Clevis + Tang** bila ada beberapa server di LAN. Simpan *recovery key* di tempat aman di luar lokasi.
2. **UU PDP:** data kesehatan termasuk **data pribadi spesifik**, sehingga perlu DPIA (*Data Protection Impact Assessment*), dasar hukum pemrosesan, kebijakan retensi tertulis, dan penunjukan PIC pelindungan data.
3. **Sinkronisasi ke pusat:** kirim hanya JSON tervalidasi, dienkripsi (WireGuard/Tailscale *self-hosted* via Headscale), dan foto mentah **tidak** ikut dikirim kecuali diminta.
4. **Waktu sistem tanpa internet:** tanpa NTP, jam server bisa *drift* sehingga timestamp audit log tidak valid. Opsi: modul GPS/RTC, atau sinkron NTP otomatis setiap ada koneksi.
5. **Audit log *append-only*** (hash berantai) agar tidak bisa diubah diam-diam.
6. **Retensi gambar:** *job* terjadwal menghapus gambar setelah divalidasi plus N hari, dengan log penghapusan.

#### R12 — Dataset & Evaluasi

- Kumpulkan **≥300 halaman per proyek pilot**, bagi **70% latih / 30% uji** (test set tidak pernah dipakai untuk prompt tuning atau LoRA).
- Variasikan: penulis berbeda, kualitas foto (cahaya, miring, buram), jenis kertas, tinta.
- Metrik: CER (teks bebas), *field exact match* (entitas terstruktur), akurasi klasifikasi, **tingkat JSON valid**, **% halaman yang di-flag review** (terlalu tinggi = beban petugas), dan waktu proses per halaman.
- Buat **skrip evaluasi otomatis** sejak Fase 0 supaya setiap perubahan model/prompt bisa dibandingkan secara objektif.

---

### C.3. Daftar Perbaikan (Checklist Teknis)

| # | Perbaikan | Status di dokumen ini |
| :-- | :-- | :-- |
| P1 | Nama model, endpoint, dan batas token lewat environment (`VLM_MODEL`, `VLM_BASE_URL`, `VLM_MAX_TOKENS`) | ✅ Diperbaiki di B.2 |
| P2 | Structured output + validasi + retry + deteksi output terpotong | ✅ Diperbaiki di B.2 |
| P3 | Preprocessing gambar (EXIF, resize) | ✅ Diperbaiki di B.2 |
| P4 | `max-model-len` 4096 → 16384, batasi `max_pixels` | ✅ Diperbaiki di B.4 |
| P5 | Docker Compose: hapus `version`, ganti `runtime: nvidia`, pin versi image, mode offline HF, healthcheck, Redis & Postgres | ✅ Diperbaiki di B.4 |
| P6 | Verifikasi endpoint `mlx_vlm.server` | ✅ **Terverifikasi 27 Des 2026** (mlx-vlm 0.8.6): `/v1/chat/completions` dan `/chat/completions` tersedia, `response_format` json_schema (llguidance) dan `logprobs` didukung, `--max-pixels` dan `--adapter-path` tersedia |
| P7 | Seragamkan penamaan skema (`extracted_data` vs `extracted_records`, nama profil vs nama file, kategori) | ⏳ Dikerjakan di Fase 1 |
| P8 | Tambah `schema_version`, `model_version`, `processed_at`, `source_image_sha256` ke envelope | ⏳ Fase 1 |
| P9 | Ganti `confidence` buatan model dengan skor gabungan (validator + logprob + flag `?`) | ⏳ Fase 1–3 |
| P10 | Koreksi estimasi kecepatan di §4 | ✅ Ditandai di §4, angka final setelah benchmark |
| P11 | LUKS auto-unlock + BIOS auto power-on + UPS | ⏳ Fase 4 |
| P12 | Paket instalasi/update offline (image Docker `.tar`, bobot model, wheel Python) | ⏳ Fase 4 |
| P13 | Tambah `docker-compose.cpu.yml` untuk tier CPU/iGPU | ⏳ Fase 4 |
| P14 | Ukuran test set & pemisahan train/test | ⏳ Fase 0–2 |
| P15 | DPIA & kebijakan retensi tertulis (UU PDP) | ⏳ Paralel, non-teknis |

---

### C.4. Pertimbangan Khusus Daerah Terpencil

| Tantangan | Solusi yang diusulkan |
| :-- | :-- |
| Tidak ada / sinyal lemah | Edge node + Wi-Fi lokal (router/AP tanpa internet). Tablet ↔ server via LAN. Sinkronisasi JSON ke pusat secara *opportunistic* (saat sinyal ada) dengan retry. |
| Listrik padam / tidak stabil | UPS (online/line-interactive) ≥1500 VA untuk tier GPU; tier Edge Minimal bisa dari panel surya + baterai. BIOS auto power-on. Redis AOF / antrean Postgres agar pekerjaan tidak hilang. *Graceful shutdown* saat baterai UPS hampir habis (NUT). |
| Server reboot tanpa operator | LUKS auto-unlock TPM2/Tang; semua layanan `restart: unless-stopped`; healthcheck. |
| Update software/model tanpa internet | Paket update dalam SSD/flashdisk terenkripsi: image Docker (`docker save`), bobot model, skema baru. Skrip `update.sh` dengan verifikasi checksum/tanda tangan. Bisa juga dikirim lewat sinkronisasi saat sinyal bagus (delta kecil). |
| Tidak ada teknisi di lokasi | Dashboard status sederhana di layar/LAN (antrean, disk, suhu GPU). Laporan *health* ikut dikirim saat sinkronisasi. Akses remote via WireGuard saat sinyal tersedia. |
| Panas & debu | Casing dengan filter debu, penempatan di ruangan berventilasi, pantau suhu GPU (`nvidia-smi`), *thermal throttling alert*. |
| Jam sistem tidak akurat | RTC + sinkron saat online; simpan juga waktu dari tablet; tandai *timestamp* yang belum tersinkron. |
| Perangkat capture beragam | Aplikasi Android native dengan antrean lokal; panduan foto (*overlay* bingkai halaman, deteksi buram sebelum kirim). |

---

### C.5. Usulan Urutan Kerja (Revisi Roadmap)

1. **Fase 0 — Spike & Benchmark (Minggu 0–1)** *(baru)*
   - Verifikasi runtime di Mac (mlx_vlm.server / mlx-openai-server / Ollama).
   - Kumpulkan 30–50 foto asli + label manual cepat.
   - Bake-off model (R1), ukur CER, field match, JSON valid, kecepatan, dan resolusi optimal (R6).
   - Output: laporan singkat + rekomendasi model & tier hardware berbasis data.
2. **Fase 1 — Core Engine & Schema Registry (Minggu 2–3):** format skema final (JSON Schema + aturan validasi), envelope v2 (P7–P8), extractor (B.2), validator, skrip evaluasi.
3. **Fase 2 — Dataset, Evaluasi & (opsional) LoRA (Minggu 3–5):** ≥300 halaman/proyek, train/test split, LoRA hanya jika target belum tercapai (R7).
4. **Fase 3 — Backend, Antrean, UI Validasi & Aplikasi Capture (Minggu 5–7):** stack sesuai R10, mode offline, sinkronisasi *store-and-forward*.
5. **Fase 4 — Hardware, Deployment Edge & UAT (Minggu 7–9):** beli 1 unit untuk benchmark → konfigurasi Ubuntu (LUKS auto-unlock, Docker, UPS/NUT), paket instalasi offline, UAT 200 hal/hari, **uji skenario listrik padam & tanpa internet**.

---

### C.6. Checklist Keputusan (Diisi Pemilik Proyek)

Centang pilihan Anda. Rekomendasi diberi tanda ⭐.

**D1. Model awal untuk diuji di Fase 0** (boleh lebih dari satu)
- [ ] ⭐ Qwen3-VL-8B
- [x] ⭐ Qwen3-VL-4B
- [x] ⭐ Qwen2.5-VL-7B (baseline brief)
- [ ] Qwen3.5 (4B/9B)
- [x] ⭐ GLM-OCR + LLM teks (jalur CPU)
- [ ] PaddleOCR-VL

**D2. Pola arsitektur ekstraksi**
- [x] ⭐ Pola 1 (end-to-end VLM) sebagai utama, Pola 2 sebagai jalur CPU
- [ ] Pola 1 saja
- [ ] Pola 2 saja

**D3. Runtime dev di Mac**
- [x] ⭐ mlx_vlm.server (+ Ollama untuk uji kesetaraan dengan produksi)
- [ ] mlx-openai-server
- [x] LM Studio
- [ ] Ollama saja

**D4. Runtime produksi**
- [x] ⭐ vLLM (GPU) + llama.cpp/Ollama (CPU)
- [ ] Ollama untuk semua tier
- [ ] llama.cpp untuk semua tier

**D5. Topologi deployment**
- [ ] ⭐ Edge node per lokasi + sinkronisasi ke pusat (B), dan capture-offline (C) untuk lokasi kecil
- [x] Server pusat saja (A)
- [x] Capture offline, proses di pusat (C)
- [ ] On-device (D)

**D6. Tier hardware edge standar**
- [x] ⭐ Edge GPU 16 GB (RTX 5060 Ti / 4060 Ti 16GB)
- [ ] Edge GPU hemat 12 GB (RTX 3060)
- [x] Edge Minimal (mini PC iGPU)
- [ ] Campuran sesuai volume lokasi

**D7. Strategi LoRA**
- [x] ⭐ Mulai tanpa LoRA, tambahkan jika target belum tercapai
- [x] Multi-LoRA dinamis sejak awal
- [ ] LoRA di-merge per proyek

**D8. Lokasi training LoRA**
- [x] ⭐ Di MacBook M1 (model ≤4B, atau 7–8B dengan batasan)
- [ ] GPU cloud dengan data sintetis/anonim (perlu persetujuan kebijakan privasi)
- [ ] Di server GPU produksi (di luar jam operasional)

**D9. Stack aplikasi**
- [x] ⭐ FastAPI + arq/RQ + Redis + PostgreSQL + React/Vue
- [ ] FastAPI + antrean Postgres (tanpa Redis) + PostgreSQL + React/Vue
- [ ] Lainnya: ________

**D10. Aplikasi capture di lapangan**
- [x] ⭐ Aplikasi Android native (Flutter/Capacitor)
- [x] PWA (dengan local CA)
- [ ] Unggah via browser biasa (tanpa mode offline)

**D11. Sinyal confidence / review**
- [x] ⭐ Validator aturan + flag `?` + logprob
- [x] Ditambah self-consistency (2× proses) untuk proyek medis
- [ ] Hanya confidence dari model (tidak direkomendasikan)

**D12. Proyek pilot pertama**
- [x] Logbook operasional
- [x] Catatan kesehatan
- [x] Notulensi rapat
- [ ] Lainnya: ________

**Pertanyaan terbuka — jawaban pemilik proyek (27 Des 2026):**
1. Jumlah lokasi & volume: **belum diketahui** (proyek pribadi / *fake client*). Asumsi kerja: 200 halaman/hari total.
2. Perangkat capture: **iPad dan HP Android**.
3. Kondisi sinyal & listrik lokasi: **belum ada gambaran**. Asumsi kerja: sinyal lemah/terputus-putus.
4. GPU cloud untuk training: **tidak**. Biaya tambahan bergantung klien.
5. Pemeliharaan: **arsitektur edge tidak dipakai** karena keterbatasan tenaga IT dan biaya, jadi **terpusat**.
6. Database pusat: **belum ada**. Sistem ini menjadi *system of record* pertama.

➡️ Keputusan final dan penyelesaian konflik pilihan ada di **[Lampiran D](#11-lampiran-d-keputusan-final--arsitektur-terpilih)**.

---

### C.7. Sumber Riset

- [OmniHandwritingOCR: benchmark MLLM untuk OCR tulisan tangan (arXiv 2608.18586)](https://arxiv.org/pdf/2608.18586)
- [WildHandBench: benchmark pemahaman tulisan tangan (arXiv 2608.22959)](https://arxiv.org/pdf/2608.22959)
- [Qwen3-VL Technical Report (arXiv 2511.21631)](https://arxiv.org/pdf/2511.21631)
- [Hugging Face — Supercharge your OCR Pipelines with Open Models](https://huggingface.co/blog/ocr-open-models)
- [NAKBA-OCR — fine-tune Qwen3-VL-4B untuk tulisan tangan Arab (ACL Anthology 2026)](https://aclanthology.org/2026.nakbanlp-1.42.pdf)
- [Qwen 3.5 vs Qwen3-VL — perbandingan benchmark vision](https://vibecoderjournal.com/comparisons/qwen-3-5-vs-qwen3-vl/)
- [Roboflow — Best Small Vision Language Models](https://roboflow.com/blog/best-small-vision-language-models)
- [GLM-OCR (GitHub zai-org)](https://github.com/zai-org/GLM-OCR) · [GLM-OCR Technical Report (arXiv 2603.10910)](https://arxiv.org/html/2603.10910)
- [How Well Can OCR Read Doctor Handwriting in 2026? (DEV)](https://dev.to/kaniel_outis/how-well-can-ocr-read-doctor-handwriting-in-2026-54hn)
- [Best Local OCR Models 2026 (vdf.ai)](https://vdf.ai/blog/best-local-ocr-models/) · [Best Open-Source OCR Models 2026 (ocrrouter)](https://ocrrouter.ai/blog/best-open-source-ocr) · [Unstract — Best Open Source OCR Tools 2026](https://unstract.com/blog/best-opensource-ocr-tools/)
- [mlx-vlm (GitHub Blaizzy)](https://github.com/Blaizzy/mlx-vlm) · [mlx-vlm server endpoints (mirror dokumentasi)](https://www.mintlify.com/yocxy2/mlx-vlm/api/server-endpoints) · [mlx-vlm LoRA (mirror dokumentasi)](https://www.mintlify.com/yocxy2/mlx-vlm/fine-tuning/lora)
- [mlx-openai-server](https://github.com/cubist38/mlx-openai-server)
- [vLLM forum — LoRA pada model 4-bit (AWQ/GPTQ)](https://discuss.vllm.ai/t/support-for-deploying-4-bit-fine-tuned-model-with-lora-on-vllm/1186) · [vLLM issue #29424 — dukungan LoRA per metode kuantisasi](https://github.com/vllm-project/vllm/issues/29424) · [vLLM blog — Multi-LoRA](https://vllm.ai/blog/2026-02-26-multi-lora) · [vLLM forum — Qwen2.5-VL AWQ](https://discuss.vllm.ai/t/speeding-up-vllm-inference-for-qwen2-5-vl/615/6)
- [Ollama — Structured Outputs](https://docs.ollama.com/capabilities/structured-outputs) · [qwen-vlmbench — Qwen VLM sebagai labeler image→JSON](https://huggingface.co/AbstractPhil/qwen-benchmark)
- [llama.cpp issue #22582 — encoding gambar lambat di llama-server](https://github.com/ggml-org/llama.cpp/issues/22582) · [Qwen3-VL GGUF (Hugging Face)](https://huggingface.co/Qwen/Qwen3-VL-30B-A3B-Instruct-GGUF)
- [NVIDIA forum — Qwen3-VL-2B di Jetson Orin Nano Super](https://forums.developer.nvidia.com/t/performance-inquiry-optimizing-qwen3-vl-2b-inference-for-2-qps-target-on-orin-nano-super/359639) · [TensorRT Edge-LLM benchmarks](https://nvidia.github.io/TensorRT-Edge-LLM/latest/user_guide/performance/performance-benchmarks.html) · [Energi inferensi VLM di edge (arXiv 2610.20136)](https://arxiv.org/pdf/2610.20136)
- [Harga RTX 5060 Ti 16GB — Tokopedia](https://www.tokopedia.com/find/rtx-5060-16gb) · [Daftar harga VGA 2026](https://www.romisaputra.com/2025/12/daftar-harga-vga-gaming-2026-lengkap.html)
- [Smashing Magazine — Offline-Friendly Image Upload System](https://smashingmagazine.com/2025/04/building-offline-friendly-image-upload-system) · [Transloadit — Resilient uploads with Background Sync](https://transloadit.com/devtips/resilient-file-uploads-using-background-sync/) · [Offline-first PWA architecture patterns](https://alamb-hex.github.io/blog/2026/01/21/building-true-offline-first-pwas)

---

## 11. Lampiran D: Keputusan Final & Arsitektur Terpilih

*Disusun 27 Desember 2026 dari checklist C.6 dan jawaban pemilik proyek. Lampiran ini menggantikan bagian brief sebelumnya bila ada perbedaan.*

### D.1. Ringkasan Keputusan

| Area | Keputusan |
| :-- | :-- |
| Model Fase 0 | **Qwen3-VL-4B**, **Qwen2.5-VL-7B** (baseline), **GLM-OCR 0.9B + LLM teks** (jalur CPU) |
| Pola ekstraksi | **Pola 1 (end-to-end VLM)** utama; **Pola 2 (OCR → LLM teks)** untuk jalur CPU |
| Runtime dev (Mac M1 Pro 32 GB) | **mlx_vlm.server** (benchmark & LoRA) + **LM Studio** (eksplorasi prompt) |
| Runtime produksi | **vLLM** (GPU) / **llama.cpp atau Ollama** (CPU) |
| Topologi | **Terpusat**: satu server pemroses; perangkat lapangan **capture offline-first**, unggah saat ada sinyal |
| Hardware server | Opsi 1 **GPU 16 GB** (direkomendasikan) / Opsi 2 **mini PC iGPU** (anggaran minimal) |
| LoRA | **Arsitektur siap multi-LoRA**, tetapi training hanya dilakukan jika target akurasi belum tercapai (lihat D.2) |
| Lokasi training | **MacBook M1 Pro** saja (tanpa GPU cloud) |
| Stack | **FastAPI + RabbitMQ + PostgreSQL + React/Vue** (antrean diganti dari arq/Redis ke RabbitMQ pada 27 Des 2026, lihat D.4a) |
| Aplikasi capture | **PWA dulu** (iPad + Android), dibungkus **Capacitor** bila perlu (lihat D.2) |
| Confidence/review | **Validator aturan + flag `?` + logprob**, ditambah **self-consistency 2×** untuk proyek kesehatan |
| Proyek pilot | **Logbook operasional → Notulensi rapat → Catatan kesehatan** (urutan pengerjaan), semuanya memakai **data dummy** |
| Database | PostgreSQL di server pusat menjadi *system of record* pertama; ekspor CSV/JSON + REST API untuk integrasi di masa depan |

### D.2. Penyelesaian Konflik Pilihan

| Pilihan yang dicentang | Konflik | Penyelesaian |
| :-- | :-- | :-- |
| D7: "Mulai tanpa LoRA" **dan** "Multi-LoRA sejak awal" | Keduanya bertentangan | **Siap multi-LoRA sejak awal secara arsitektur**: setiap profil skema punya field opsional `lora_adapter`, dan backend memanggil model dengan nama adapter bila ada. **Training dilakukan nanti**, hanya untuk proyek yang belum mencapai target. Multi-LoRA hanya aktif di tier GPU (vLLM). Tier CPU memakai base model atau adapter yang di-merge. |
| D6: Edge GPU 16 GB **dan** Edge Minimal | Tier "edge" tidak berlaku lagi karena arsitekturnya terpusat | Diartikan ulang sebagai **dua opsi server pusat**: Opsi 1 GPU 16 GB, Opsi 2 mini PC iGPU (lihat D.5). |
| D10: Android native **dan** PWA, sedangkan perangkat = **iPad + Android** | Aplikasi Android native tidak berjalan di iPad. Flutter versi iOS butuh Apple Developer Program (±USD 99/tahun) dan distribusi lewat TestFlight/App Store. | **PWA sebagai aplikasi utama** (satu kode untuk iPad dan Android). Karena server terpusat punya domain publik dan sertifikat TLS asli (Let's Encrypt), **tidak perlu local CA**, sehingga kendala PWA di C.2-R10 hilang. Jika keterbatasan PWA di iOS (lihat D.3) mengganggu, kode yang sama dibungkus **Capacitor** menjadi aplikasi native. Flutter tidak dipakai agar tidak menulis ulang kode. |
| D5: Server pusat (A) **dan** Capture offline (C) | Tidak bertentangan | Digabung: **pemrosesan di pusat, perangkat lapangan offline-first**. |
| D3: mlx_vlm.server **dan** LM Studio | Tidak bertentangan | mlx_vlm.server untuk benchmark otomatis dan LoRA; LM Studio untuk mencoba prompt secara interaktif. Uji kesetaraan dengan runtime produksi CPU (llama.cpp) dilakukan di Fase 4. |
| D12: tiga proyek pilot sekaligus | Beban kerja dataset ×3 | Ketiganya masuk benchmark Fase 0 (±10–15 foto per jenis). Pengembangan penuh dilakukan **berurutan**: logbook (paling tidak sensitif) → notulensi → kesehatan. |

### D.3. Konsekuensi Arsitektur Terpusat (Temuan Baru)

Dengan arsitektur terpusat, server harus **bisa dijangkau dari internet** dan foto dikirim **lewat jaringan seluler yang lemah**. Ini memunculkan kebutuhan baru:

**1. Penyesuaian prinsip privasi (§1).**
Prinsip "100% air-gapped" tidak lagi bisa dipenuhi secara harfiah karena foto berpindah lewat internet. Rumusan baru yang diusulkan: *"Inferensi AI dan penyimpanan data 100% di server milik sendiri; tidak ada API AI pihak ketiga; data dalam perjalanan terenkripsi end-to-end (TLS) sampai ke server sendiri."*

**2. Cara server dijangkau dari internet**

| Opsi | Catatan |
| :-- | :-- |
| A. IP publik + port forwarding di kantor klien | Paling sederhana; butuh IP publik statis dari ISP; server langsung terekspos |
| B. ⭐ **Relay VPS kecil + WireGuard** (VPS hanya meneruskan TCP, TLS diterminasi di server sendiri) | VPS murah (±Rp50–100 rb/bulan) tidak bisa membaca data karena hanya meneruskan trafik terenkripsi. Tidak butuh IP publik di kantor. |
| C. Cloudflare Tunnel / ngrok | Paling mudah, tetapi **TLS diterminasi di pihak ketiga**, sehingga pihak ketiga secara teknis bisa melihat data. Bertentangan dengan prinsip privasi. Hanya boleh untuk demo dengan data dummy. |
| D. Sewa GPU server di cloud | Bertentangan dengan prinsip *self-hosted*; tidak dipilih |

Untuk **demo fake client**, opsi C boleh dipakai sementara karena datanya dummy. Opsi B direkomendasikan untuk klien nyata.

**3. Unggah lewat sinyal lemah**
- **Kompresi di perangkat** sebelum dikirim: perkecil ke ±1.600–2.000 px, JPEG q85. Ukuran turun dari ±3–5 MB menjadi ±300–600 KB per halaman.
- **Resumable upload** (protokol **tus**: `tusd` di server, `tus-js-client` di PWA). Unggahan yang terputus dilanjutkan, tidak diulang dari awal.
- **ID unik per halaman (UUID) dibuat di perangkat**, agar unggahan yang terkirim ulang tidak menjadi duplikat (idempoten).
- Antrean lokal di **IndexedDB** dengan retry + *exponential backoff*, dan indikator "**N halaman belum terkirim**" di layar.

**4. Keterbatasan PWA di iPad/iPhone (Safari)**
- **Background Sync tidak tersedia**, sehingga unggahan hanya berjalan **saat aplikasi terbuka**. Mitigasi: unggah otomatis setiap aplikasi dibuka atau sinyal kembali (event `online`), plus pengingat di UI.
- Safari bisa menghapus data situs yang lama tidak dibuka. Mitigasi: wajibkan **"Add to Home Screen"** dan panggil `navigator.storage.persist()`.
- Jika kendala ini terbukti mengganggu di lapangan, bungkus dengan **Capacitor** (D.2).

**5. Keamanan tambahan karena server terekspos internet**
- Login petugas (sesi/JWT), hak akses per proyek (RBAC), *rate limiting*, reverse proxy (Caddy/Nginx) dengan TLS otomatis.
- Foto di perangkat **dihapus otomatis setelah server mengonfirmasi** penerimaan, untuk mengurangi risiko bila perangkat hilang.
- Audit log tetap seperti C.2-R11.

**6. Pembagian peran**
- **Petugas lapangan:** memotret dan mengunggah saja (offline-first).
- **Validator (admin/kantor):** memverifikasi hasil di UI *side-by-side* (online, di jaringan kantor).

### D.4. Diagram Arsitektur Final

```text
 LAPANGAN (sinyal lemah)                    SERVER PUSAT (milik sendiri, Ubuntu)
 ┌──────────────────────┐                  ┌──────────────────────────────────────────┐
 │ iPad / HP Android     │   HTTPS + tus    │ Caddy (TLS) ─► FastAPI ─► PostgreSQL      │
 │ PWA (offline-first)   │ ───────────────► │                  │          (data + audit)│
 │ • kamera + kompresi   │  (via relay VPS  │                  ▼                         │
 │ • antrean IndexedDB   │   / IP publik)   │            RabbitMQ ─► Worker              │
 │ • retry otomatis      │                  │                          │                 │
 └──────────────────────┘                  │                          ▼                 │
                                            │       VLM: vLLM (GPU) / llama.cpp (CPU)    │
 KANTOR                                     │       endpoint OpenAI-compatible           │
 ┌──────────────────────┐   HTTPS           │       + adapter LoRA per proyek (opsional) │
 │ Validator (browser)   │ ◄──────────────► │                                            │
 │ UI side-by-side       │                  │ Job retensi: hapus foto setelah validasi   │
 └──────────────────────┘                  └──────────────────────────────────────────┘
```

### D.4a. Alur pemrosesan: upload, antrean, worker (27 Des 2026)

**Prinsip:** satu foto = satu *job*, dan upload dipisah dari pemrosesan. Server yang menerima upload tidak langsung menjalankan model; foto masuk antrean dan worker mengambilnya sesuai kapasitas. Jadi jumlah dan kecepatan foto yang masuk tidak menentukan beban server, yang menentukan adalah batas worker yang kita atur. Status 27 Des 2026: API upload/status, antrean RabbitMQ, dan worker sudah ada di `main` (`app/api.py`, `app/broker.py`, `app/store.py`, `app/worker.py`) dan diuji end-to-end di Mac dengan RabbitMQ, PostgreSQL, dan mlx-vlm. Status 28 Des 2026: upload tus (`app/tus.py`, diimplementasikan langsung di FastAPI, bukan `tusd`) dan PWA lapangan (`web/capture/`, klien tus sendiri, bukan `tus-js-client`) dikodekan di branch `feature/pwa-upload` dan diuji di Chrome. Status 28 Des 2026 (lanjutan): UI review (`web/review/`, `app/review.py`) dengan akun validator per proyek, sampel 5% halaman hijau, dan audit log append-only berantai hash (C.2-R11 butir 5) dikodekan di branch `feature/review-ui` dan diuji di Chrome. UI dibuat tanpa React/Vue (ES module tanpa build step, sama seperti PWA) karena kebutuhannya cukup satu halaman. Job retensi foto (C.2-R11 butir 6, `app/retention.py` + systemd timer harian) dikodekan di branch `feature/photo-retention`: foto dihapus N hari (bawaan 30, bisa per proyek lewat `photo_retention_days`) setelah keputusan validator atau setelah halaman hijau diterima tanpa review, dengan entri audit log per foto. Sinkron waktu server (C.2-R11 butir 4) dikodekan di branch `feature/clock-sync`: konfigurasi chrony (`deploy/chrony/ocr.conf`, opsi GPS disiapkan), worker mencatat status jam ke audit log saat mulai dan saat berubah, entri audit yang waktunya mundur diberi `clock_warning`, dan status jam tampil di `/healthz` serta UI review. Pola 2 di pipeline dikodekan di branch `feature/pola2-pipeline` (`PIPELINE_MODE=pola2` atau `"pipeline"` per profil): GLM-OCR menyalin teks, Qwen3-VL-4B memetakan teks ke skema; kata OCR dengan confidence < 0,7 dan perbedaan dengan pembacaan langsung Qwen3-VL (profil `self_consistency`) menjadi sinyal kuning; OCR yang gagal jatuh ke Pola 1. Belum: uji di iPad/HP fisik dan di server Ubuntu, ikon aplikasi PWA (192 px dan 512 px, agar Chrome Android menawarkan pemasangan; menunggu logo dari pemilik proyek).

```text
HP/iPad                 Server: API            Antrean (RabbitMQ)  Worker → GPU
───────                 ───────────            ───────────────     ────────────
foto → kompres → simpan
lokal (IndexedDB)
   … menunggu sinyal …
upload potongan (tus) ──► terima potongan
   putus? lanjut nanti    (bisa berjam-jam)
                          file lengkap ──────► job {id, profil}
                          balas "diterima" ◄─┐  (hanya ID, foto
                          dalam milidetik    │   ada di disk)
                                             │                    ambil job saat
                                             │                    ada slot kosong
                                             │                    → OCR → skema
                                             │                    → gerbang HITL
HP cek status saat ◄──── status: selesai / perlu review ◄──────── simpan ke DB
ada sinyal
```

| Situasi | Yang terjadi |
| :-- | :-- |
| Koneksi lambat | Hanya upload yang lambat. Upload dipotong kecil dan bisa dilanjutkan (tus); putus di tengah tidak mengulang dari awal. Worker baru bekerja setelah file lengkap, jadi GPU tidak ikut menunggu. |
| Banyak foto sekaligus (mis. 100 foto saat petugas dapat sinyal) | Semua langsung "diterima" dan antrean memanjang. Worker tetap memproses sesuai batas (mis. 2–4 halaman paralel di GPU 16 GB). Yang bertambah hanya waktu tunggu, bukan beban server. |
| Satu foto | Langsung diproses kalau antrean kosong (beberapa detik di GPU). |
| Foto terkirim dua kali (retry) | ID unik (UUID dari HP) + hash sha256 file; job ganda diabaikan. |
| Halaman bermasalah (model mengulang teks) | Batas waktu per job + `max_tokens` + penjaga pengulangan. Job dihentikan, masuk jalur merah HITL, tidak menahan job lain. |
| Server mati/restart | Antrean RabbitMQ durable dan pesan persistent; status halaman di PostgreSQL. Job lanjut setelah server hidup. |

**Hitungan kasar: 200 foto datang bersamaan**

| Server | Detik/halaman | Antrean habis dalam |
| :-- | --: | :-- |
| GPU 16 GB, 2–4 job paralel (perkiraan) | ±4–8 | ±5–15 menit |
| Mac M1, 1 job (diukur) | ±14–20 | ±50–65 menit |
| Mini PC tanpa GPU, 1 job (perkiraan) | ±60–120 | ±3–7 jam (cocok untuk malam hari) |

**Pengaturan Fase 1:**
1. **Default: diproses saat datang**, dengan batas job paralel (`max_jobs`): GPU 2–4, CPU/Mac 1.
2. **Prioritas antrean:** profil kesehatan lebih dulu, logbook dan notulensi menyusul.
3. **Mode jadwal (opsional)** untuk server tanpa GPU: job diterima kapan saja, diproses pada jam tertentu (mis. 19.00–06.00).
4. **HP tidak menunggu hasil.** Status diambil saat aplikasi dibuka dan ada sinyal; koneksi tidak perlu terbuka terus.
5. **Kompresi di HP** (sisi terpanjang ±1600–2000 px, JPEG) mengurangi data upload dan kerja server sekaligus.

**Temuan saat implementasi (27 Des 2026):**
- **Server model mati tidak boleh menghabiskan jatah percobaan.** Dengan 3 percobaan biasa, server model yang mati ±3,5 menit sudah membuat semua halaman di antrean gagal. Sekarang error "server tidak bisa dihubungi" dicoba ulang terus (jeda 30 s, naik sampai maks. 10 menit) selama `RUNTIME_WAIT_H` (24 jam). Jatah 3 percobaan (`JOB_MAX_TRIES`) hanya untuk error dari halamannya sendiri.
- **Antrean dipindah dari Redis (arq) ke RabbitMQ, status halaman ke PostgreSQL.** Alasannya kontrol dan keandalan: prioritas bawaan (`x-max-priority`, kesehatan 9, biasa 1), ack per pesan (halaman yang worker-nya mati di tengah jalan dikirim ulang), antrean tunda untuk retry (queue TTL per langkah 30/60/120/300/600 s yang dikembalikan lewat dead-letter), dan management UI untuk memantau, menjeda, dan mengosongkan antrean. PostgreSQL sudah ada di arsitektur, jadi Redis tidak diperlukan lagi.
- **Konkurensi = prefetch RabbitMQ** (`WORKER_MAX_JOBS`). Halaman kesehatan yang datang di tengah antrean panjang langsung diproses setelah halaman yang sedang berjalan (ada tes khusus).
- **Halaman yang tercatat tapi gagal masuk antrean** (API crash atau RabbitMQ mati saat upload) dimasukkan ulang oleh worker dalam ±2 menit, berdasarkan kolom `enqueued_at`.
- **Uji restart:** RabbitMQ di-restart saat worker berjalan; worker dan API menyambung ulang sendiri dan halaman berikutnya diproses normal.
- **Layanan dev harus terpisah dari proyek lain.** Uji pertama dengan Redis sempat menulis ke Redis proyek lain di port 6379 (sudah dibersihkan). `docker-compose.yml` sekarang memakai port 5433 (PostgreSQL) dan 5673/15673 (RabbitMQ).
- **Gerbang HITL dihitung di pipeline** (`document_metadata.review_gate`): hijau = tanpa error; kuning = hanya kata/kolom ragu atau beda antar-pembacaan; merah = aturan proyek atau skema gagal, output terpotong/berulang, atau lewat batas waktu.

### D.5. Spesifikasi Server Pusat (Final)

| | Opsi 1 — GPU ⭐ | Opsi 2 — Mini PC iGPU (anggaran minimal) |
| :-- | :-- | :-- |
| CPU | 6–8 core (Ryzen 5 7600 / Core i5-13400) | Ryzen 7 8845HS / Ryzen AI 9 HX 370 |
| GPU | **16 GB VRAM** (RTX 5060 Ti 16GB / RTX 4060 Ti 16GB) | iGPU Radeon 780M/890M (Vulkan) |
| RAM | 32 GB | 32 GB dual-channel (64 GB lebih lega) |
| Storage | NVMe 1 TB, LUKS | NVMe 1 TB, LUKS |
| Daya | PSU 650 W 80+ Gold, UPS ≥1500 VA | 35–65 W, UPS kecil |
| Model | Qwen3-VL-4B / Qwen2.5-VL-7B (AWQ) via vLLM, multi-LoRA | Qwen3-VL-4B (GGUF) atau GLM-OCR + LLM teks via llama.cpp |
| Estimasi | ±3–8 dtk/hal; 200 hal ±10–20 menit | ±30–120 dtk/hal; 200 hal ±2–6 jam (diproses semalaman) |
| Estimasi biaya | ±Rp18–24 jt + UPS | ±Rp9–15 jt |

Semua angka masih estimasi dan akan dikoreksi setelah benchmark Fase 0. Hasil Mac hanya dipakai untuk membandingkan **akurasi** antar-model; kecepatan Mac tidak bisa diproyeksikan ke GPU NVIDIA.

#### D.5a. Konfigurasi 1 model vs 2 model (rekomendasi 27 Des 2026)

Dasar: uji Kaggle Appen (`reports/kaggle-ocr-eval-20261227.md`, halaman web `reports/web/ocr-eval.html`).

**Model yang tidak dipilih:**
- **GLM-OCR sendirian:** tidak bisa dipakai. Model ini hanya membaca teks; saat diminta langsung mengisi skema, 0% JSON-nya valid.
- **Qwen2.5-VL-7B:** hanya jadi pembanding. Akurasinya unggul tipis, tetapi 1,4–2× lebih lambat dan butuh memori 2×.

| | 1 model: Qwen3-VL-4B | 2 model: GLM-OCR + Qwen3-VL-4B ⭐ |
| :-- | :-- | :-- |
| Alur | Gambar → JSON skema dalam satu panggilan (Pola 1) | GLM-OCR membaca → Qwen3-VL-4B mengisi skema (Pola 2) |
| CER median tulisan tangan | 1,2% | 2,7% (setara) |
| Word F1 formulir | 85% | **98%** |
| Kesalahan tertangkap untuk HITL | ±59% (confidence saja) | **±85%** (confidence + pembanding model kedua) |
| Detik/halaman di M1 (diukur) | ±14–21 | ±14–20; +7 untuk pembacaan kedua di profil kesehatan |
| Memori di Mac (diukur) | 5,8 GB | 4,3 + 5,8 ≈ 10 GB |
| Operasional | Satu proses inferensi | Dua proses inferensi |
| Cocok untuk | Anggaran minimum, demo, dokumen sederhana | Formulir terstruktur dan data kesehatan |

**Kebutuhan memori GPU di produksi (vLLM).** vLLM memakai versi GPU dari model yang sama, bukan versi MLX.

| Model | BF16 (resmi) | FP8 / AWQ 4-bit |
| :-- | --: | --: |
| GLM-OCR | ±2,2 GB | tidak perlu |
| Qwen3-VL-4B | ±8,9 GB | ±3–5 GB |
| + cache gambar dan KV per model | ±2–4 GB | ±2–4 GB |

**Spesifikasi server Ubuntu:**

| Komponen | 1 model | 2 model ⭐ |
| :-- | :-- | :-- |
| GPU minimum | 12 GB (RTX 3060 12GB / RTX 4070), Qwen3 versi FP8/AWQ | **16 GB** (RTX 4060 Ti / 5060 Ti 16GB, RTX 4070 Ti Super, RTX A4000), Qwen3 versi FP8/AWQ |
| GPU nyaman | 16 GB, Qwen3 BF16 | 24 GB (RTX 3090 bekas / RTX 4090 / L4), keduanya BF16 |
| CPU | 6–8 core | 8–12 core |
| RAM | 32 GB | 32 GB minimum, 64 GB nyaman |
| Disk | NVMe 512 GB, LUKS | NVMe 1 TB, LUKS |
| Daya | UPS ≥1000 VA, BIOS auto power-on | UPS ≥1500 VA, BIOS auto power-on |
| Perkiraan biaya | ±Rp15–20 jt | ±Rp18–24 jt (16 GB); ±Rp25–35 jt (24 GB) |
| Perkiraan detik/halaman di GPU (belum diukur) | ±3–6 | ±4–8 |

**Catatan:**
- **Dua model di satu GPU** berarti dua proses vLLM dengan pembagian memori GPU (`--gpu-memory-utilization`), misalnya 0,30 untuk GLM-OCR dan 0,60 untuk Qwen3-VL-4B.
- **Volume 200 halaman/hari kecil.** Yang menentukan spesifikasi adalah memori GPU dan latensi per halaman, bukan kapasitas total.
- **Tanpa GPU (Opsi 2):**
  - Satu model Qwen3-VL-4B lewat llama.cpp diperkirakan ±1–2 menit/halaman, cukup untuk batch malam hari.
  - Untuk dua model, dukungan GLM-OCR di llama.cpp/Ollama perlu diverifikasi dulu.
- **Alternatif: Mac mini M4 Pro 48 GB sebagai server.**
  - Kedua model sudah terbukti jalan dengan kode yang sama (mlx-vlm, ±10 GB).
  - Dayanya ±30–60 W, cocok untuk listrik yang tidak stabil.
  - Kekurangannya, sistemnya bukan Ubuntu dan tidak bisa diupgrade.
- **Harga** adalah perkiraan rakitan per Desember 2026 dan perlu dicek ulang.

**Langkah:**
1. Mulai dengan **2 model di GPU 16 GB**.
2. Begitu server ada, uji Qwen3-VL-4B versi FP8/AWQ di vLLM dan kalibrasi ulang akurasi serta ambang HITL.
3. Kalau anggaran klien ketat, mulai dengan 1 model. GLM-OCR bisa ditambahkan belakangan lewat konfigurasi saja (`bench/models.yaml`, `VLM_*`), tanpa mengubah kode.

### D.6. Rencana Fase 0 (Spike & Benchmark)

**Tujuan:** memilih model dan resolusi gambar berdasarkan data, sebelum membangun sistem penuh.

| Langkah | Detail |
| :-- | :-- |
| 1. Siapkan lingkungan | Proyek Python (`uv`), `mlx-vlm`, skrip benchmark & evaluasi |
| 2. Dataset dummy | **30–45 foto** halaman tulisan tangan dummy: ±10–15 logbook, ±10–15 notulensi, ±10–15 catatan pemeriksaan. Ditulis tangan sendiri/teman di kertas asli, difoto dengan iPad dan HP Android, dengan variasi cahaya, sudut, dan penulis. **Jangan memakai data pasien asli.** |
| 3. Ground truth | Satu file JSON per foto (`dataset/fase0/<id>.json`) sesuai skema proyeknya |
| 4. Jalankan bake-off | Setiap model × 2 resolusi (±1.280 px dan ±1.800 px) |
| 5. Metrik | Akurasi klasifikasi, field exact match, CER teks bebas, % JSON valid, detik/halaman (Mac), jumlah token output |
| 6. Output | Laporan `reports/fase0.md` + rekomendasi model final |

### D.7. Status Fase 0 (27 Desember 2026)

**Selesai:**
- Repo dan kerangka kode Fase 0 (`app/`, `schemas/`, `scripts/`, `bench/`). Lihat `README.md`.
- Runtime Mac terverifikasi: **mlx-vlm 0.8.6** menyediakan `/v1/chat/completions`, structured output JSON Schema (llguidance, engine yang sama dengan salah satu backend vLLM), dan logprobs. Server dijalankan dengan `HF_HUB_OFFLINE=1`, karena tanpa itu server mengecek revisi model ke huggingface.co setiap kali menyala.
- Tiga model kandidat terunduh: Qwen3-VL-4B (4-bit), Qwen2.5-VL-7B (4-bit), dan GLM-OCR (8-bit).
- Skema tiga proyek pilot, validator aturan, normalisasi tanggal, self-consistency, envelope v2, dan skrip evaluasi (field EM, CER).
- **Smoke test pada 3 halaman sintetis** (font bergaya tulisan tangan, **bukan tulisan tangan asli**). Tabel lengkap ada di `reports/fase0-smoke-table.md`.

**Hasil smoke test (indikatif saja, n = 3 halaman sintetis):**

| Varian | Resolusi terbaik | Field EM | CER semua teks | Detik/hal (M1 Pro) | Catatan |
| :-- | :-- | --: | --: | --: | :-- |
| Qwen2.5-VL-7B | 1800 px | 100% | 0,1% | ±29 | Paling akurat di data sintetis; paling lambat |
| Qwen3-VL-4B | 1600–1800 px | ±92% | ±6% | ±20 | Selisih sebagian besar dari ambiguitas aturan (PIC ikut tertulis di `isi`) dan "paraf" sintetis; instruksi domain sudah diperbaiki |
| GLM-OCR → Qwen3-VL-4B (Pola 2) | 1280 px | ±95% | ±2% | ±14 | **Kandidat kuat untuk jalur CPU**: tahap OCR-nya sangat ringan (0,9B) |
| GLM-OCR mode IE | — | 50–66% | 16–26% | 6–12 | **Tidak layak**: tidak bisa klasifikasi, tidak patuh format, dan baris hilang. Dicoret dari kandidat. |

**Temuan dari smoke test:**
1. Model kadang **tidak mengikuti format tanggal** di prompt (menyalin `23/12/2026` apa adanya). Solusinya: normalisasi format dilakukan **di kode** (sudah diterapkan), dan validator menangkap sisanya.
2. **Rata-rata probabilitas token tetap ±0,996 meskipun ada kesalahan**, jadi logprob halaman saja tidak cukup untuk menandai review. Validator aturan dan self-consistency tetap menjadi sinyal utama. Ambang logprob per field perlu dikalibrasi pada data asli.
3. **Self-consistency menangkap ambiguitas nyata:** "3x1" terbaca "3xl" pada 1280 px tetapi benar pada 1600 px. Ini juga menunjukkan **resolusi rendah menurunkan akurasi** untuk singkatan medis. Usulan: tambahkan aturan normalisasi domain (pola dosis) di profil kesehatan.
4. Kecepatan di M1 Pro **±14–29 detik/halaman**, sesuai koreksi estimasi di §4 (bukan 2–4 detik).

**Langkah berikutnya (butuh pemilik proyek):** membuat **30–45 foto tulisan tangan asli (dummy)** beserta ground truth sesuai `dataset/README.md`, lalu menjalankan `uv run python scripts/bench.py`. Keputusan model final diambil dari hasil tersebut, bukan dari smoke test ini.

**Uji baca teks dengan dataset Kaggle Appen (27 Des 2026).** Ada 55 halaman, termasuk 10 tulisan tangan. Laporan lengkap: `reports/kaggle-ocr-eval-20261227.md`.
- **Akurasi:** akurasi karakter tulisan tangan setara untuk ketiga model, 94,7–95,4%.
- **Kecepatan per halaman (tulisan tangan / semua dokumen):** GLM-OCR 5,1 / 7,8 detik, Qwen3-VL-4B 6,6 / 13,7 detik, Qwen2.5-VL-7B 12,3 / 19,7 detik.
- **Formulir:** GLM-OCR unggul (word F1 98% berbanding 85–89%).
- **Repetition loop:** ketiga model terjebak mengulang teks pada 1 halaman padat. Perlu penjaga di pipeline (rekomendasi K4).
- Hasil ini mendukung GLM-OCR sebagai pembaca Pola 2. Pemilihan model akhir tetap menunggu uji ekstraksi skema di `dataset/fase0/`.
