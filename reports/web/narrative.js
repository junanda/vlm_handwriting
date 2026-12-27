// Narrative for the report page. Numbers come from D (built from the run files); the judgments are
// written against the 27 Dec 2026 run and should be reread when the page is rebuilt with new data.
(function () {
  const g = byKey["glm-ocr"], q3 = byKey["qwen3vl-4b"], q7 = byKey["qwen25vl-7b"];
  const sg = (m, name) => m.conf.hw.signals.find((r) => r.signal === name);
  const hw = (m) => m.acc["tulisan tangan"];
  const speedup = (a, b) => dec(b.acc.semua.s_mean / a.acc.semua.s_mean, 1);

  $("findings").innerHTML = [
    [`${pct(Math.min(...M.map(hwAcc)), 0)}–${pct(Math.max(...M.map(hwAcc)), 0)}`, "Akurasi karakter tulisan tangan",
      "Ketiga model setara untuk halaman tulisan tangan tipikal (median per halaman). Selisihnya lebih kecil dari noise sampel 10 halaman."],
    [`${dec(hw(g).s_mean)} s`, "GLM-OCR per halaman tulisan tangan",
      `Tercepat: ${speedup(g, q3)}× lebih cepat dari Qwen3-VL-4B dan ${speedup(g, q7)}× dari Qwen2.5-VL-7B untuk semua dokumen.`],
    [`${dec(g.params_b, 1)} B · ${dec(g.peak_mem_gb, 1)} GB`, "Model terkecil",
      `GLM-OCR: parameter dan memori puncak terendah. Qwen2.5-VL-7B butuh ${dec(q7.peak_mem_gb, 1)} GB.`],
    [`${pct(sg(g, "conf < 0.9").error_recall, 0)} → ${pct(sg(g, "conf < 0.7 atau beda").error_recall, 0)}`, "Kesalahan tertangkap untuk HITL",
      "Confidence saja belum cukup. Ditambah pembanding dari model kedua, sebagian besar salah baca tertangkap dengan ±10% kata yang perlu dicek."],
  ].map(([big, h, p]) => `<div class="finding"><span class="eyebrow">${h}</span><span class="big">${big}</span><p>${p}</p></div>`).join("");

  $("conf-lede").innerHTML =
    `Hasilnya: kata yang benar hampir selalu punya confidence 1,0, sementara median kata yang salah ${M.map((m) => `${dec(m.conf.hw.median_p_wrong, 2)} (${m.name})`).join(", ")}. ` +
    `Jadi confidence memang memberi sinyal, tetapi <b>kasar</b>. Di mlx-vlm, logprob GLM-OCR hanya punya ${g.logprob_levels} nilai berbeda dan Qwen3-VL-4B ${q3.logprob_levels} nilai (kelipatan 0,125), sedangkan Qwen2.5-VL-7B ${q7.logprob_levels} nilai. ` +
    `Akibatnya semua token di atas ±0,88 terbaca 1,0, dan ambang 0,9 sampai 0,999 memberi hasil yang sama. ` +
    `Sebagian kata salah juga dibaca dengan yakin penuh karena memang begitu bentuk tulisannya (huruf <i>a</i> yang tertutup terbaca <i>o</i>): itu tidak bisa ditangkap confidence model mana pun.`;

  $("hitl-lede").innerHTML =
    `Gerbang memutuskan per halaman, tetapi reviewer hanya melihat kata yang disorot, bukan membaca ulang seluruh halaman. ` +
    `Aturan yang paling seimbang pada data ini: <b>conf &lt; 0,7 atau kata berbeda dengan model kedua</b>. ` +
    `Untuk GLM-OCR artinya ${pct(sg(g, "conf < 0.7 atau beda").flag_rate, 0)} kata dicek dan ${pct(sg(g, "conf < 0.7 atau beda").error_recall, 0)} kesalahan tertangkap; ` +
    `untuk Qwen3-VL-4B ${pct(sg(q3, "conf < 0.7 atau beda").flag_rate, 0)} kata dan ${pct(sg(q3, "conf < 0.7 atau beda").error_recall, 0)}. ` +
    `Pembacaan kedua menambah ±${dec(hw(q3).s_mean, 0)} detik per halaman, jadi wajib untuk profil berisiko tinggi (kesehatan) dan opsional untuk yang lain.`;

  $("bands").innerHTML = [
    ["var(--good)", "Hijau · diterima otomatis", "Tidak ada kata dengan conf &lt; 0,7, kedua model sepakat, dan semua aturan validator lolos. Langsung masuk PostgreSQL. Ambil sampel acak 5% untuk audit agar kesalahan yang lolos tetap terukur."],
    ["var(--warn)", "Kuning · review cepat", "Ada kata ragu atau berbeda antarmodel, tetapi struktur halaman utuh. Reviewer melihat foto dengan kata yang disorot dan hanya mengoreksi bagian itu. Koreksinya disimpan sebagai data latih."],
    ["var(--crit)", "Merah · review penuh atau foto ulang", "Validator gagal (field wajib kosong, tanggal atau dosis tidak valid), output terpotong atau berulang, atau lebih dari 20% kata ragu. Reviewer mengisi manual atau meminta petugas memotret ulang."],
  ].map(([c, t, p]) => `<div class="band"><span class="tag"><span class="dot" style="background:${c}"></span>${t}</span><p>${p}</p></div>`).join("");

  const cards = [
    [g, 0, "Pembaca utama Pola 2 · jalur CPU", [
      `Terkecil (${dec(g.params_b, 2)} B, ${dec(g.peak_mem_gb, 1)} GB) dan tercepat (${dec(g.acc.semua.s_mean)} s/hal)`,
      `Unggul jelas di formulir: word F1 ${pct(g.per_cat.FORMS.word_f, 0)} vs ${pct(q3.per_cat.FORMS.word_f, 0)}–${pct(q7.per_cat.FORMS.word_f, 0)}`,
      `Confidence paling informatif di antara model terkuantisasi: median kata salah ${dec(g.conf.hw.median_p_wrong, 2)}`,
      "Hanya membaca teks; pengisian skema butuh model kedua",
      "Bisa terjebak mengulang pada halaman sangat padat",
    ]],
    [q3, 1, "Pengisi skema · Pola 1 · pembanding HITL", [
      `Bisa membaca dan mengisi JSON schema sekaligus`,
      `CER median tulisan tangan ${pct(hw(q3).cer_median)}, setara 7B, dengan ${dec(q7.acc.semua.s_mean / q3.acc.semua.s_mean, 1)}× kecepatan 7B`,
      `Sebagai pembanding GLM-OCR, menaikkan tangkapan kesalahan ke ${pct(sg(g, "conf < 0.7 atau beda").error_recall, 0)}`,
      `Lebih lemah di formulir (${pct(q3.per_cat.FORMS.word_f, 0)}) dan confidence paling kasar (${q3.logprob_levels} nilai)`,
    ]],
    [q7, 2, "Pembanding · hanya bila GPU ≥ 16 GB", [
      `Akurasi karakter tulisan tangan tertinggi, tetapi selisihnya tipis`,
      `Logprob paling halus (${q7.logprob_levels} nilai), ambang lebih mudah disetel`,
      `${speedup(q3, q7)}× lebih lambat dari Qwen3-VL-4B dan butuh ${dec(q7.peak_mem_gb, 1)} GB memori`,
      `Paling lama terjebak di halaman berulang (${dec(q7.acc.semua.s_max, 0)} s)`,
    ]],
  ];
  $("model-cards").innerHTML = cards.map(([m, i, verdict, pts]) =>
    `<div class="model"><h3><span class="swatch" style="background:${COL[i]}"></span>${m.name}</h3><span class="verdict">${verdict}</span><ul>${pts.map((p) => `<li>${p}</li>`).join("")}</ul></div>`).join("");

  $("recs").innerHTML = [
    "<b>Pola 2 sebagai jalur utama</b>: GLM-OCR membaca, Qwen3-VL-4B mengisi skema. Qwen2.5-VL-7B tetap pembanding, bukan default.",
    "<b>Server Ubuntu dengan GPU 16 GB</b> untuk dua model (Qwen3-VL-4B versi FP8/AWQ). Kalau anggaran ketat, mulai dengan satu model di GPU 12 GB; GLM-OCR bisa ditambahkan belakangan lewat konfigurasi saja.",
    "<b>Gerbang HITL tiga warna</b> dengan aturan awal <code>conf &lt; 0,7 atau beda antarmodel</code>, ditambah validator per proyek. Reviewer hanya mengoreksi kata yang disorot.",
    "<b>Pembacaan kedua oleh Qwen3-VL-4B</b> wajib untuk profil kesehatan; untuk logbook dan notulensi cukup confidence + validator, agar waktu proses tetap rendah.",
    "<b>Ukur ulang presisi logprob di server produksi.</b> Di mlx-vlm nilainya hanya 16–150 tingkat; vLLM perlu dicek apakah lebih halus. Kalibrasi ulang ambang dengan foto dummy proyek memakai <code>scripts/eval_confidence.py</code>.",
    "<b>Penjaga repetition loop</b>: batasi <code>max_tokens</code> per halaman dan hentikan bila baris yang sama berulang; halaman itu langsung masuk jalur merah.",
    "<b>Kamus domain dan aturan label</b>: daftar obat, satuan, dan nama lokasi untuk koreksi; ground truth ditulis sesuai maksud penulis dan huruf kembar Unicode dinormalisasi.",
    "<b>Audit 5% halaman hijau</b> secara acak setiap minggu, supaya kesalahan yang lolos tanpa terdeteksi tetap terukur dan ambang bisa disetel.",
  ].map((r) => `<li>${r}</li>`).join("");
})();
