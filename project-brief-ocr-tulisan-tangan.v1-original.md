# PROJECT BRIEF: SISTEM OCR & EKSTRAKSI DATA DOKUMEN TULIS TANGAN (HANDWRITTEN DOCUMENT PARSER)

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

---

## 4. Spesifikasi Infrastruktur & Estimasi Biaya

### A. Lingkungan Development (Tersedia)
* **Perangkat:** MacBook Pro/Air Apple M1, Unified Memory 32 GB.
* **Peran:** Eksplorasi *prompt*, pembuatan dataset latih lintas proyek, *fine-tuning* LoRA lokal, dan pengujian kecepatan *inference* (~2–4 detik/halaman).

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

---

## 5. Keamanan & Tata Kelola Data
1. **Isolasi Jaringan:** Server Ubuntu berjalan di jaringan lokal (LAN/VPN internal) tanpa akses keluar ke internet untuk *inference* AI.
2. **Isolasi Data Antar-Proyek:** Setiap proyek memiliki *namespace*, skema validasi, dan kebijakan retensi dokumen masing-masing.
3. **Enkripsi Penyimpanan & Audit Log:** Mengaktifkan Full Disk Encryption (LUKS) pada Ubuntu Server serta pencatatan *audit log* setiap kali petugas melihat atau mengubah hasil ekstraksi dokumen.

---

## 6. Rencana Tahapan Pengerjaan (*Roadmap*)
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
* **Akurasi Klasifikasi Dokumen:** ≥ 98% tepat mengenali kategori halaman/dokumen dalam satu proyek.
* **Akurasi Ekstraksi Tulisan Tangan:** ≥ 90% kecocokan karakter pada teks bebas tulisan tangan dan ≥ 95% pada entitas terstruktur (tanggal, angka, kode, nominal) setelah *fine-tuning*.
* **Reusability (Kemudahan Adaptasi Proyek Baru):** Menambahkan proyek/jenis buku catatan baru cukup dengan mendaftarkan file skema JSON tanpa mengubah kode inti sistem.
* **Throughput & Privasi:** Mampu menyelesaikan antrean 200 halaman harian dalam waktu maksimal 15 menit (mode GPU) atau di bawah 2 jam (mode CPU), dengan **0% pengiriman data ke pihak ketiga/internet**.

---

## 8. Lampiran Teknis A: Skema Output JSON Dinamis (Multi-Proyek)

Sistem menggunakan satu struktur pembungkus (*envelope*) standar untuk semua proyek, sementara isi `extracted_data` menyesuaikan profil skema proyek yang dipilih.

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

### B.2. Klien Ekstraksi Dinamis & Portabel (`app/extractor.py`)
```python
import base64
import json
from openai import OpenAI

# Endpoint mengarah ke server lokal (mlx-vlm di Mac atau vLLM/Ollama di Ubuntu)
client = OpenAI(
    base_url="http://localhost:8000/v1",
    api_key="local-no-key-required"
)

def encode_image(image_path: str) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")

def build_system_prompt(project_config: dict) -> str:
    categories = ", ".join(project_config["allowed_document_types"])
    target_schema = json.dumps(project_config["output_schema"], indent=2)
    domain_notes = project_config.get("domain_instructions", "")

    return f"""
Anda adalah mesin OCR dan ekstraksi dokumen tulisan tangan presisi tinggi.
Konteks Proyek: {project_config['project_name']}
Instruksi Khusus Domain: {domain_notes}

Tugas Anda:
1. Klasifikasikan jenis halaman/dokumen ke dalam salah satu kategori berikut: [{categories}].
2. Baca seluruh teks cetak maupun tulisan tangan pada gambar secara teliti.
3. Ekstrak seluruh informasi ke dalam struktur JSON persis seperti skema berikut:
{target_schema}

Aturan Ketat:
- Kembalikan output HANYA dalam format JSON valid tanpa teks pengantar atau penutup.
- Jika ada tulisan tangan yang buram atau tidak terbaca pasti, isi karakter yang ragu dengan tanda tanya (contoh: '12?') dan set 'needs_human_review': true.
"""

def extract_handwritten_document(
    image_path: str,
    project_config: dict,
    model_name: str = "Qwen2.5-VL-7B-Instruct"
) -> dict:
    base64_img = encode_image(image_path)
    system_prompt = build_system_prompt(project_config)
    
    response = client.chat.completions.create(
        model=model_name,
        temperature=0.0,
        max_tokens=1500,
        messages=[
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Klasifikasikan dan ekstrak isi dokumen tulisan tangan ini sesuai skema JSON."},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{base64_img}"}
                    }
                ]
            }
        ]
    )
    
    raw_content = response.choices[0].message.content
    clean_json = raw_content.replace("```json", "").replace("```", "").strip()
    return json.loads(clean_json)
```

### B.3. Skrip Menjalankan Server di MacBook M1 (`scripts/run_mac_server.sh`)
```bash
#!/bin/bash
# Menjalankan server VLM kompatibel OpenAI API di Apple Silicon M1 32GB
python -m mlx_vlm.server   --model mlx-community/Qwen2.5-VL-7B-Instruct-4bit   --host 127.0.0.1   --port 8000
```

### B.4. Konfigurasi Production Server Ubuntu (`docker-compose.yml`)
```yaml
version: "3.8"

services:
  # Engine VLM Produksi dengan GPU NVIDIA (vLLM)
  vlm-engine:
    image: vllm/vllm-openai:latest
    container_name: ocr-vlm-engine
    runtime: nvidia
    environment:
      - NVIDIA_VISIBLE_DEVICES=all
    volumes:
      - ./models:/models
    command: >
      --model /models/Qwen2.5-VL-7B-Instruct-AWQ
      --served-model-name Qwen2.5-VL-7B-Instruct
      --host 0.0.0.0
      --port 8000
      --max-model-len 4096
      --gpu-memory-utilization 0.85
    ports:
      - "127.0.0.1:8000:8000"
    restart: unless-stopped

  # Aplikasi Backend, Schema Registry & Queue Worker
  ocr-backend:
    build: .
    container_name: ocr-backend
    environment:
      - VLM_BASE_URL=http://vlm-engine:8000/v1
    volumes:
      - ./uploads:/app/uploads
      - ./schemas:/app/schemas
    depends_on:
      - vlm-engine
    ports:
      - "127.0.0.1:8080:8080"
    restart: unless-stopped
```
