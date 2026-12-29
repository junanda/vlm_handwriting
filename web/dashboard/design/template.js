// Behaviour of the design template only. Every figure here is a sample; nothing is sent anywhere.
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const NAMES = { green: 'Hijau: selesai', yellow: 'Kuning: perlu dicek', red: 'Merah: melanggar aturan', wait: 'Menunggu giliran', run: 'Sedang dibaca' };
const GATE = { green: 'Hijau', yellow: 'Kuning', red: 'Merah' };
const MEANING = {
	green: 'Semua isian terbaca dan sesuai aturan. Selesai tanpa dicek; sebagian kecil diambil sebagai sampel.',
	yellow: 'Ada isian yang diragukan, misalnya katanya kurang jelas. Cocokkan isian yang disorot dengan foto.',
	red: 'Ada isian yang melanggar aturan, misalnya jam 25:10. Cek seluruh halaman.'
};
const mark = (g) => `<svg class="mark ${g}" aria-hidden="true"><use href="#m-${g}"/></svg>`;
const tag = (g, text = NAMES[g]) => `<span class="tag ${g}">${mark(g)}${text}</span>`;
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
const now = () => new Date().toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' });

let toastTimer;
function toast(title, text = '', stay = false) {
	$('#toast-place').innerHTML = `<div class="toast"><p><strong>${title}</strong>${text ? `<br><span class="muted">${text}</span>` : ''}</p></div>`;
	clearTimeout(toastTimer);
	if (!stay) toastTimer = setTimeout(() => ($('#toast-place').innerHTML = ''), 5000);
}

// Shell
const side = $('#side').content;
$('.shell').prepend(side.cloneNode(true));
$('#drawer').append(side.cloneNode(true));
const hour = new Date().getHours();
$('#hello').textContent = hour < 4 ? 'Selamat malam' : hour < 11 ? 'Selamat pagi' : hour < 15 ? 'Selamat siang' : hour < 18 ? 'Selamat sore' : 'Selamat malam';
$('#open-menu').onclick = () => $('#drawer').showModal();
$('#drawer').onclick = (e) => { if (e.target === $('#drawer') || e.target.closest('a')) $('#drawer').close(); };
$$('.logout').forEach((b) => (b.onclick = () => { $('#drawer').close(); loginState('out'); location.hash = 'masuk'; }));

function route() {
	const id = location.hash.slice(1) || 'dashboard';
	const login = id === 'masuk';
	$('.shell').hidden = login; $('.login').hidden = !login;
	hideTip();
	if (login) { if (innerWidth >= 768) $('#user').focus(); return; }
	const known = $(`[data-view="${id}"]`) ? id : 'dashboard';
	$$('[data-view]').forEach((v) => (v.hidden = v.dataset.view !== known));
	$$('.nav a, .tabs a').forEach((a) => (a.hash === '#' + known ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
	scrollTo(0, 0);
}
addEventListener('hashchange', route);

function bell(open) { $('#panel').hidden = !open; $('#bell').setAttribute('aria-expanded', open); }
$('#bell').onclick = () => bell($('#panel').hidden);
addEventListener('click', (e) => { if (!e.target.closest('.bell')) bell(false); });

// Login
function loginState(s) {
	$('#login-note').hidden = !['out', 'expired'].includes(s);
	$('#login-note').className = s === 'out' ? 'notice good' : 'notice';
	$('#login-note').textContent = s === 'out' ? 'Anda sudah keluar.' : 'Sesi Anda sudah berakhir. Masuk lagi untuk melanjutkan.';
	$('#login-error').textContent = s === 'wrong' ? 'Nama pengguna atau password salah.' : '';
	for (const f of ['#user', '#pass']) s === 'wrong' ? $(f).setAttribute('aria-invalid', 'true') : $(f).removeAttribute('aria-invalid');
	$$('#login-states button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.state === s));
}
$('#login-states').onclick = (e) => e.target.dataset.state && loginState(e.target.dataset.state);
$('#show-pass').onclick = () => {
	const show = $('#pass').type === 'password';
	$('#pass').type = show ? 'text' : 'password';
	$('#show-pass').textContent = show ? 'Sembunyikan' : 'Tampilkan';
};
$('.login form').onsubmit = (e) => {
	e.preventDefault();
	const b = $('#enter'); b.disabled = true; b.textContent = 'Memeriksa...';
	setTimeout(() => { b.disabled = false; b.textContent = 'Masuk'; $('#pass').value = ''; loginState('plain'); location.hash = 'dashboard'; }, 600);
};

// Charts. A part explains itself on hover, keyboard focus and tap.
const DAYS = [['Sel', 12, 5, 2], ['Rab', 15, 6, 1], ['Kam', 9, 3, 3], ['Jum', 18, 7, 2], ['Sab', 4, 1, 0], ['Min', 0, 0, 0], ['Sen', 33, 14, 5]];
const LONG = ['Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu', 'Senin'];
const total = (d) => d[1] + d[2] + d[3], most = Math.max(...DAYS.map(total));
const pct = (n, of) => `${Math.round((n / of) * 100)}%`;
$('#bars').innerHTML = DAYS.map((d, i) => {
	const bar = (n, g) => (n ? `<i class="fill-${g}" data-gate="${g}" style="height:${(n / most) * 100}%"></i>` : '');
	return `<li><button data-tip="day:${i}" aria-label="${LONG[i]}, ${total(d)} halaman: ${d[1]} hijau, ${d[2]} kuning, ${d[3]} merah"><b>${total(d)}</b><span class="stack">${bar(d[3], 'red')}${bar(d[2], 'yellow')}${bar(d[1], 'green')}</span><span>${d[0]}</span></button></li>`;
}).join('');
$('#spark').innerHTML = DAYS.map((d) => `<i style="height:${(total(d) / most) * 100}%"></i>`).join('');

const SUM = { green: 91, yellow: 36, red: 13 };
const TIPS = {
	day(i, hot) {
		const d = DAYS[i];
		if (!total(d)) return `<strong>${LONG[i]}</strong>Tidak ada halaman yang dibaca.`;
		return `<strong>${LONG[i]}: ${total(d)} halaman dibaca</strong><ul>${['green', 'yellow', 'red'].map((g, k) => `<li class="${hot && hot !== g ? 'dim' : ''}">${mark(g)}<b>${GATE[g]}</b><b>${d[k + 1]} (${pct(d[k + 1], total(d))})</b>${hot === g ? `<span>${MEANING[g]}</span>` : ''}</li>`).join('')}</ul>${hot ? '' : '<p style="margin-top:8px;color:#cdd5e6">Arahkan ke satu warna untuk melihat artinya.</p>'}`;
	},
	gate: (g) => `<strong>${GATE[g]}: ${SUM[g]} dari 140 halaman (${pct(SUM[g], 140)})</strong>${MEANING[g]}`,
	flow: (k) => ({
		done: '<strong>120 halaman selesai</strong>88 lolos otomatis dan 32 disetujui pengecek.',
		going: '<strong>31 halaman berjalan</strong>13 antre atau sedang dibaca, 18 menunggu dicek.',
		stuck: '<strong>5 halaman terkendala</strong>3 gagal dibaca setelah 3 kali dicoba, 2 menunggu foto ulang.'
	})[k],
	sure: (k) => (k === 'limit'
		? '<strong>Batas ragu: 70%</strong>Isian yang memuat kata di bawah batas ini ditandai kuning. Batasnya diatur di halaman Model.'
		: '<strong>Rata-rata keyakinan: 91%</strong>Seberapa yakin model OCR pada setiap kata yang dibacanya. Ini bukan akurasi: model bisa yakin tetapi salah.'),
	fields: () => '<strong>389 dari 412 isian benar</strong>23 isian diubah pengecek, dari 32 halaman yang disetujui.',
	stage: (k) => ({
		wait: '<strong>Menunggu giliran: 41 detik</strong>Halaman dibaca satu per satu. Waktu ini naik saat banyak foto masuk bersamaan.',
		ocr: '<strong>OCR: 9,2 detik</strong>Model OCR mengubah tulisan di foto menjadi teks.',
		map: '<strong>Isi skema: 14,6 detik</strong>Model VLM memindahkan teks ke isian yang sesuai jenis bukunya.',
		check: '<strong>Cek aturan: di bawah 0,1 detik</strong>Memeriksa format jam, tanggal, dan nilai yang diperbolehkan.'
	})[k]
};
const tip = $('#tip');
function hideTip() { tip.hidden = true; delete document.body.dataset.hot; }
function showTip(el, target) {
	const [kind, arg] = el.dataset.tip.split(':');
	const hot = (target.closest('[data-gate]') ?? el).dataset.gate;
	hot ? (document.body.dataset.hot = hot) : delete document.body.dataset.hot;
	tip.innerHTML = TIPS[kind](arg, hot);
	tip.hidden = false;
	const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
	if (kind === 'day' && innerWidth >= 768) { // beside the bar, so it hides neither the chart nor the legend
		tip.style.left = `${r.right + w + 20 < innerWidth ? r.right + 10 : r.left - w - 10}px`;
		tip.style.top = `${Math.max(10, Math.min(innerHeight - h - 10, r.top + r.height / 2 - h / 2))}px`;
		return;
	}
	tip.style.left = `${Math.max(10, Math.min(innerWidth - w - 10, r.left + r.width / 2 - w / 2))}px`;
	tip.style.top = `${r.top - h - 10 > 8 ? r.top - h - 10 : Math.min(innerHeight - h - 10, r.bottom + 10)}px`;
}
document.addEventListener('pointerover', (e) => { const el = e.target.closest?.('[data-tip]'); el ? showTip(el, e.target) : hideTip(); });
document.addEventListener('click', (e) => { const el = e.target.closest('button[data-tip], svg [data-tip], .meter [data-tip]'); if (el) showTip(el, e.target); });
document.addEventListener('focusin', (e) => { const el = e.target.closest('[data-tip]'); if (el?.matches(':focus-visible')) showTip(el, e.target); });
document.addEventListener('focusout', hideTip);
addEventListener('scroll', hideTip, { passive: true });
addEventListener('keydown', (e) => {
	if (e.key !== 'Escape') return;
	hideTip();
	if (!$('#panel').hidden) { bell(false); $('#bell').focus(); }
});

// Data
const BOOKS = ['Logbook Operasional', 'Catatan Kesehatan', 'Notulensi Rapat'];
const ALL = Array.from({ length: 14 }, (_, i) => {
	const gate = ['green', 'yellow', 'green', 'red', 'green'][i % 5];
	return { gate, book: BOOKS[[0, 0, 1, 0, 2][i % 5]], n: { green: 0, yellow: 2, red: 5 }[gate], at: `${String(9 - (i >> 1)).padStart(2, '0')}.${i % 2 ? '10' : '40'}` };
});
const row = (p) => `<tr role="row"><td role="cell">${tag(p.gate)}</td><td role="cell">${p.book}</td><td role="cell" class="num">${p.n ? `${p.n} isian` : ''}</td><td role="cell" class="num">${p.at}</td></tr>`;
$('#recent').innerHTML = ALL.slice(0, 4).map((p) => `<li><a href="#data">${mark(p.gate)}<span>${p.book}<span class="muted">${NAMES[p.gate]}</span></span><span class="muted num">${p.at}</span></a></li>`).join('');
const SIZE = 6; let from = 0;
function list() {
	const found = ALL.filter((p) => (!$('#f-buku').value || p.book === $('#f-buku').value) && (!$('#f-hasil').value || p.gate === $('#f-hasil').value));
	$('#found').textContent = `${found.length} halaman`;
	$('#rows').innerHTML = found.slice(from, from + SIZE).map(row).join('');
	$('#none').hidden = found.length > 0; $('#rows-box').hidden = $('#pager').hidden = !found.length;
	$('#where').textContent = `${from + 1} sampai ${Math.min(from + SIZE, found.length)} dari ${found.length}`;
	$('#prev').disabled = !from; $('#next').disabled = from + SIZE >= found.length;
}
for (const id of ['#f-buku', '#f-hasil']) $(id).onchange = () => { from = 0; list(); };
$('#prev').onclick = () => { from -= SIZE; list(); };
$('#next').onclick = () => { from += SIZE; list(); };
$('#clear').onclick = () => { $('#f-buku').value = $('#f-hasil').value = ''; from = 0; list(); };
$$('[data-filter]').forEach((a) => a.addEventListener('click', () => { $('#f-buku').value = ''; $('#f-hasil').value = a.dataset.filter; from = 0; list(); }));
list();

// Review. `paper` is what the drawn page says, `read` what the model made of it.
const base = (day) => ({ tanggal: `2026-12-${day}`, lokasi: 'Gardu Induk 2', petugas: 'Regu A' });
const R = (jam, temuan, status, lanjut, paraf = true) => ({ jam, temuan, status, lanjut, paraf });
const PAGES = [
	{ gate: 'red', at: '09.12', head: base(28), rows: [R('08:15', 'Suhu trafo 2 naik, 62 °C', 'Proses', 'Cek kipas'), R('10:30', 'Kipas trafo 2 diganti', 'Selesai', ''), R('13:05', 'Panel B normal', 'Normal', '')],
		read: { '0.jam': '8:l5', '0.lanjut': 'Cek kapas' }, why: { '0.jam': ['wrong', 'Jam harus ditulis JJ:MM, misalnya 08:15.'], '0.lanjut': ['doubt', 'Kata "kapas" dibaca dengan keyakinan 54%.'] } },
	{ gate: 'yellow', at: '08.40', head: base(28), rows: [R('07:00', 'Serah terima piket', 'Selesai', ''), R('09:20', 'Lampu ruang relay mati', 'Rusak', 'Ganti lampu')],
		read: { '1.temuan': 'Lampu ruang relai mati' }, why: { '1.temuan': ['doubt', 'Kata "relai" dibaca dengan keyakinan 61%.'] } },
	{ gate: 'yellow', at: '08.05', head: base(27), rows: [R('14:10', 'Tegangan bus 20,4 kV', 'Normal', ''), R('16:45', 'Oli PMT rembes', 'Perlu Tindak Lanjut', 'Lapor pengawas')],
		read: { petugas: 'Regu 4' }, why: { petugas: ['doubt', 'Dua kali dibaca, hasilnya berbeda: "Regu 4" dan "Regu A".'] } },
	{ gate: 'green', at: '07.30', head: base(27), rows: [R('06:50', 'Pemeriksaan pagi', 'Normal', '')], read: {}, why: {} }
].map((p, i) => ({ ...p, id: i }));
const LABEL = { tanggal: 'Tanggal', lokasi: 'Lokasi atau unit', petugas: 'Petugas piket', jam: 'Jam', temuan: 'Aktivitas atau temuan', status: 'Status', lanjut: 'Tindak lanjut' };
const STATUSES = ['Normal', 'Selesai', 'Proses', 'Rusak', 'Perlu Tindak Lanjut'];
let queue = 'todo', page, zoom = 1, turn = 0;

function paper(p) {
	const cols = [[34, 'Jam'], [104, 'Aktivitas / temuan'], [342, 'Status'], [446, 'Tindak lanjut'], [560, 'Paraf']];
	const hand = (x, y, s, w) => `<text class="hand" x="${x}" y="${y}"${w && s.length * 10.5 > w ? ` textLength="${w}" lengthAdjust="spacingAndGlyphs"` : ''}>${esc(s)}</text>`;
	const [y, m, d] = p.head.tanggal.split('-');
	return `<svg viewBox="0 0 620 760" role="img" aria-label="Contoh halaman logbook, digambar untuk template">
		<style>.print{font:600 13px sans-serif;letter-spacing:0;text-anchor:start;fill:#5b6170}.hand{font:21px "Bradley Hand","Segoe Print","Comic Sans MS",cursive;letter-spacing:0;text-anchor:start;fill:#1d3277}</style>
		<text class="print" x="34" y="44" style="font-size:17px">CATATAN HARIAN TEKNISI</text>
		${[['Tanggal', `${d}-${m}-${y}`], ['Lokasi', p.head.lokasi], ['Petugas', p.head.petugas]].map(([k, v], i) => `<text class="print" x="34" y="${84 + i * 34}">${k}</text>${hand(120, 86 + i * 34, v)}<path d="M116 ${93 + i * 34}h220" stroke="#b9c0cf"/>`).join('')}
		${Array.from({ length: 9 }, (_, i) => `<path d="M24 ${190 + i * 62}h572" stroke="#b9c0cf"/>`).join('')}
		${[24, 94, 332, 436, 550, 596].map((x) => `<path d="M${x} 190v496" stroke="#b9c0cf"/>`).join('')}
		${cols.map(([x, t]) => `<text class="print" x="${x}" y="226" style="font-size:12px">${t}</text>`).join('')}
		${p.rows.map((r, i) => { const t = 290 + i * 62; return hand(30, t, r.jam, 58) + hand(102, t, r.temuan, 222) + hand(338, t, r.status, 92) + hand(442, t, r.lanjut, 102) + (r.paraf ? `<path d="M558 ${t}c6-22 12-20 9-4s10-20 12-8-2 14 10 2" fill="none" stroke="#1d3277" stroke-width="2"/>` : ''); }).join('')}
		<rect class="spot" x="0" y="0" width="0" height="0" rx="6" hidden></rect></svg>`;
}
function spot(path) {
	const s = $('.spot'); if (!s) return;
	const [i, k] = path.split('.');
	const box = k ? [{ jam: 26, temuan: 96, status: 334, lanjut: 438, paraf: 552 }[k], 254 + i * 62, { jam: 66, temuan: 234, status: 100, lanjut: 110, paraf: 42 }[k], 58]
		: [114, 62 + ['tanggal', 'lokasi', 'petugas'].indexOf(path) * 34, 226, 33];
	['x', 'y', 'width', 'height'].forEach((a, n) => s.setAttribute(a, box[n]));
	s.removeAttribute('hidden');
	const stage = $('#stage'), k2 = $('svg', stage).getBoundingClientRect().height / 760;
	if (!turn) stage.scrollTo({ top: box[1] * k2 - stage.clientHeight / 2 + 20, left: box[0] * k2 - 30 });
}
function field(p, path, key, wide) {
	const [i, k] = path.split('.');
	const value = p.read[path] ?? (k ? p.rows[i][k] : p.head[path]);
	const why = p.why[path], id = `r-${path.replace('.', '-')}`;
	const control = key === 'status'
		? `<select id="${id}" data-path="${path}">${STATUSES.map((s) => `<option${s === value ? ' selected' : ''}>${s}</option>`).join('')}</select>`
		: `<input id="${id}" data-path="${path}" value="${esc(value)}"${why ? ` aria-describedby="${id}-why"` : ''}${why?.[0] === 'wrong' ? ' aria-invalid="true"' : ''}>`;
	return `<div class="field ${wide ? 'wide' : ''} ${why?.[0] ?? ''}"><label for="${id}">${LABEL[key]}</label>${control}${why ? `<p class="why" id="${id}-why">${mark(why[0] === 'wrong' ? 'red' : 'yellow')}<span>${why[1]}</span></p>` : ''}</div>`;
}
function drawQueue() {
	const g = $('#q-hasil').value;
	const items = PAGES.filter((p) => (queue === 'todo' ? !p.done : p.done) && (!g || p.gate === g));
	$('#queue').innerHTML = items.map((p) => `<li><button data-id="${p.id}"${p === page ? ' aria-current="true"' : ''}>${mark(p.gate)}<span>Logbook Operasional<span class="muted">${p.done ? `${p.done}, ${p.doneAt}` : `${{ red: 'Merah', yellow: 'Kuning', green: 'Sampel hijau' }[p.gate]}, masuk ${p.at}`}</span></span></button></li>`).join('');
	$('#q-none').hidden = items.length > 0;
	$('#q-none').textContent = queue === 'todo' ? (g ? 'Tidak ada halaman dengan hasil ini.' : 'Semua contoh sudah dicek. Muat ulang template untuk mengulang.') : 'Belum ada yang dicek. Halaman yang Anda setujui tampil di sini.';
	$$('#q-tabs button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.queue === queue));
	const left = 18 - PAGES.filter((p) => p.done).length;
	$$('.count.todo').forEach((c) => (c.firstChild.data = left));
	$('#todo-big').textContent = left; $('#q-count').textContent = `${left} halaman menunggu dicek`;
}
function openPage(p, show = true) {
	page = p; zoom = 1; turn = 0;
	$('.review').classList.toggle('open', show && !!p);
	$('#sheet').hidden = $('#check').hidden = !p;
	drawQueue();
	if (!p) return;
	$('#stage').innerHTML = paper(p); view();
	$('#p-tag').innerHTML = tag(p.gate, { red: 'Merah: cek seluruh halaman', yellow: 'Kuning: cek isian yang disorot', green: 'Hijau: sampel pemeriksaan' }[p.gate]);
	$('#p-meta').textContent = `Masuk ${p.at}, dibaca GLM-OCR lalu Qwen3-VL dalam 24 detik`;
	$('#p-fields').innerHTML = `<fieldset><legend>Kepala halaman</legend>${field(p, 'tanggal', 'tanggal')}${field(p, 'petugas', 'petugas')}${field(p, 'lokasi', 'lokasi', true)}</fieldset>`
		+ p.rows.map((r, i) => `<fieldset><legend>Baris ${i + 1}</legend>${field(p, `${i}.jam`, 'jam')}${field(p, `${i}.status`, 'status')}${field(p, `${i}.temuan`, 'temuan', true)}${field(p, `${i}.lanjut`, 'lanjut', true)}<label class="check"><input type="checkbox" data-path="${i}.paraf"${r.paraf ? ' checked' : ''}> Ada paraf</label></fieldset>`).join('');
	decision('buttons');
}
function view() { const s = $('#stage svg'); s.style.width = `${zoom * 100}%`; s.style.transform = turn ? `rotate(${turn}deg) scale(${turn % 180 ? .8 : 1})` : ''; }
function decision(what) {
	$('#d-buttons').hidden = what === 'photo'; $('#d-photo').hidden = what !== 'photo'; $('#d-warn').hidden = what !== 'warn'; $('#d-error').textContent = '';
	if (what === 'photo') $('#reason').focus();
}
function finish(text) {
	Object.assign(page, { done: text, doneAt: now() });
	toast(text, 'Contoh saja, tidak ada yang disimpan.');
	const next = PAGES.find((p) => !p.done);
	openPage(next, !!next);
	if (next) scrollTo(0, 0);
}
$('#queue').onclick = (e) => { const b = e.target.closest('button'); if (b) { openPage(PAGES[b.dataset.id]); scrollTo(0, 0); } };
$('#q-tabs').onclick = (e) => { if (e.target.dataset.queue) { queue = e.target.dataset.queue; drawQueue(); } };
$('#q-hasil').onchange = drawQueue;
$('#back').onclick = () => { $('.review').classList.remove('open'); scrollTo(0, 0); };
$('#z-in').onclick = () => { zoom = Math.min(4, zoom * 1.3); view(); };
$('#z-out').onclick = () => { zoom = Math.max(.5, zoom / 1.3); view(); };
$('#z-fit').onclick = () => { zoom = 1; view(); };
$('#z-turn').onclick = () => { turn = (turn + 90) % 360; view(); };
$('#p-fields').addEventListener('focusin', (e) => e.target.dataset.path && spot(e.target.dataset.path));
$('#p-fields').addEventListener('input', (e) => {
	const f = e.target.closest('.field'); if (!f) return;
	const bad = e.target.dataset.path.endsWith('.jam') && !/^([01]\d|2[0-3]):[0-5]\d$/.test(e.target.value);
	f.classList.remove('doubt'); f.classList.toggle('wrong', bad);
	$('.why', f)?.remove(); bad ? e.target.setAttribute('aria-invalid', 'true') : e.target.removeAttribute('aria-invalid');
	if (bad) f.insertAdjacentHTML('beforeend', `<p class="why">${mark('red')}<span>Jam harus ditulis JJ:MM, misalnya 08:15.</span></p>`);
	$('#d-warn').hidden = true;
});
const approve = () => ($('.wrong', $('#p-fields')) ? decision('warn') : finish('Halaman disetujui'));
$('#approve').onclick = approve;
$('#force').onclick = () => finish('Halaman disetujui');
$('#rephoto').onclick = () => decision('photo');
$('#cancel-photo').onclick = () => decision('buttons');
$('#send-photo').onclick = () => {
	if (!$('#reason').value.trim()) { $('#d-error').textContent = 'Tulis alasannya supaya petugas tahu apa yang harus diperbaiki.'; $('#reason').focus(); return; }
	$('#reason').value = ''; finish('Permintaan foto ulang dikirim');
};
$('#skip').onclick = () => { const open = PAGES.filter((p) => !p.done); openPage(open[(open.indexOf(page) + 1) % open.length]); scrollTo(0, 0); };
addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !$('[data-view=tinjau]').hidden && page && !page.done) { e.preventDefault(); approve(); } });
openPage(PAGES[0], false);

// Upload. The files you pick are listed, never read or sent.
const FILES = [
	{ name: 'logbook-28-des-05.jpg', size: '3,1 MB', step: 'sending', p: .64 }, { name: 'logbook-28-des-04.jpg', size: '2,8 MB', step: 'wait' }, { name: 'logbook-28-des-03.jpg', size: '3,4 MB', step: 'yellow' },
	{ name: 'logbook-28-des-02.jpg', size: '3,0 MB', step: 'green', old: true }, { name: 'logbook-28-des-01.heic', size: '1,9 MB', step: 'failed' }
];
function files() {
	$('#files').innerHTML = FILES.map((f, i) => `<li><span class="name">${esc(f.name)}<span class="muted num">${f.book ?? BOOKS[0]}, ${f.size}</span></span>${
		f.step === 'queued' ? '<span class="muted">Menunggu dikirim</span>'
		: f.step === 'sending' ? `<progress value="${f.p}" aria-label="Mengirim ${esc(f.name)}"></progress><span class="muted num">${Math.round(f.p * 100)}%</span>`
		: f.step === 'failed' ? `<span class="error">Jaringan terputus saat mengirim.</span><button class="btn" data-again="${i}">Ulangi<span class="visually-hidden"> ${esc(f.name)}</span></button>`
		: `${f.old ? '<span class="muted">Sudah pernah dikirim</span>' : ''}${tag(f.step)}${['green', 'yellow', 'red'].includes(f.step) ? `<a href="#data">${f.old ? 'Buka halaman lama' : 'Buka hasil'}</a>` : ''}`}</li>`).join('');
	const n = (...s) => FILES.filter((f) => s.includes(f.step)).length;
	$('#sent').textContent = [[n('queued', 'sending'), 'sedang dikirim'], [n('wait', 'run', 'green', 'yellow', 'red'), 'terkirim'], [n('failed'), 'gagal']].filter(([k]) => k).map(([k, t]) => `${k} ${t}`).join(', ');
}
function send(f) {
	f.step = 'sending'; f.p = 0;
	const timer = setInterval(() => { f.p = Math.min(1, f.p + .12); if (f.p === 1) { clearInterval(timer); f.step = 'wait'; } files(); }, 180);
	files();
}
function add(list) {
	if (!$('#u-buku').value) { $('#u-error').textContent = 'Pilih jenis buku dulu.'; $('#u-buku').setAttribute('aria-invalid', 'true'); $('#u-buku').focus(); return false; }
	for (const f of list ?? []) { const item = { name: f.name, size: `${(f.size / 1e6).toLocaleString('id-ID', { maximumFractionDigits: 1 })} MB`, book: $('#u-buku').value }; FILES.unshift(item); send(item); }
	return true;
}
$('#u-buku').onchange = () => { $('#u-error').textContent = ''; $('#u-buku').removeAttribute('aria-invalid'); };
$('#pick').onclick = () => add() && $('#u-file').click();
$('#u-file').onchange = (e) => { add(e.target.files); e.target.value = ''; };
$('#files').onclick = (e) => { const b = e.target.closest('[data-again]'); if (b) send(FILES[b.dataset.again]); };
const drop = $('#drop'); let depth = 0;
const over = (on) => { drop.classList.toggle('over', on); $('strong', drop).textContent = on ? 'Lepaskan untuk mengirim' : 'Seret foto ke sini'; };
drop.ondragenter = (e) => { e.preventDefault(); depth++; over(true); };
drop.ondragleave = () => { if (!--depth) over(false); };
drop.ondrop = (e) => { e.preventDefault(); depth = 0; over(false); add(e.dataTransfer.files); };
addEventListener('dragover', (e) => e.preventDefault());
addEventListener('drop', (e) => e.preventDefault());
files();

// Process
const LOG = [
	['09.14.32', '3f1c9a20', 'Mulai dibaca', '', 'info', ''], ['09.14.30', '3f1c9a20', 'Masuk antrean', '', 'info', ''], ['09.13.58', 'b27e4410', 'Selesai', '24,1 detik', 'info', 'Kuning, 2 isian perlu dicek'],
	['09.13.58', 'b27e4410', 'Cek aturan', '< 0,1 detik', 'info', ''], ['09.13.43', 'b27e4410', 'OCR', '9,2 detik', 'info', ''], ['09.02.11', '90ad7e35', 'Gagal', '', 'error', 'Berkas foto rusak, sudah dicoba 3 kali'],
	['09.01.05', '90ad7e35', 'Dicoba lagi', '', 'warning', 'Berkas tidak bisa dibuka, percobaan ke-2'], ['08.55.20', '5c0be811', 'Dicoba lagi', '', 'warning', 'Server model OCR tidak menjawab']
];
function log() {
	const lv = $('#l-level').value, st = $('#l-stage').value;
	const found = LOG.filter((l) => (!lv || (lv === 'error' ? l[4] === 'error' : l[4] !== 'info')) && (!st || l[2] === st));
	$('#log').innerHTML = found.map(([t, id, s, d, l, m]) => `<tr role="row"><td role="cell" class="num">${t}</td><td role="cell">${s} <span class="muted num">${id}</span></td><td role="cell">${l === 'info' ? '' : tag(l === 'error' ? 'red' : 'yellow', l === 'error' ? 'Error' : 'Peringatan')} ${m}</td><td role="cell" class="num">${d}</td></tr>`).join('');
	$('#log-none').hidden = found.length > 0; $('#log-box').hidden = !found.length;
}
$('#l-stage').insertAdjacentHTML('beforeend', [...new Set(LOG.map((l) => l[2]))].map((s) => `<option>${s}</option>`).join(''));
$('#l-level').onchange = $('#l-stage').onchange = log;
$('#log-clear').onclick = () => { $('#l-level').value = $('#l-stage').value = ''; log(); };
log();

// Model
const form = $('#model-form'), MODEL = { pola: 'Cara baca', vlm: 'Model VLM', vside: 'Sisi gambar VLM', ocr: 'Model OCR', oside: 'Sisi gambar OCR', conf: 'Batas keyakinan kata' };
const shown = (k, v) => (k === 'pola' ? `Pola ${v}` : k === 'conf' ? String(v).replace('.', ',') : v);
let used = Object.fromEntries(new FormData(form)), version = 2, tested = '';
const HISTORY = [{ v: 2, who: 'Admin, 28 Des 2026 14.20', what: 'Cara baca: Pola 1 menjadi <b>Pola 2</b>', set: { ...used } }, { v: 1, who: 'Admin, 27 Des 2026 10.05', what: 'Sisi gambar VLM: 1280 menjadi <b>1600</b>', set: { ...used, pola: '1' } }];
const draft = () => Object.fromEntries(new FormData(form));
function fill(v) { for (const [k, x] of Object.entries(v)) form.elements[k].value = x; }
function model() {
	const d = draft(), diff = Object.keys(MODEL).filter((k) => d[k] !== used[k]), same = tested === JSON.stringify(d);
	for (const k of Object.keys(MODEL)) { const b = $(`#${k}-was`); if (b) b.textContent = diff.includes(k) ? `Sekarang: ${shown(k, used[k])}` : ''; }
	$('#m-change').hidden = !diff.length;
	$('#m-count').textContent = `${diff.length} pengaturan berubah${same ? ', sudah diuji' : ' dan belum diuji'}. Berlaku mulai halaman berikutnya.`;
	$('#m-result').hidden = !same;
	$('#ocr-note').hidden = d.pola === '2';
	$('#m-now').textContent = `Versi ${version} sedang dipakai`;
	$('#m-history').innerHTML = HISTORY.map((h) => `<li><strong>Versi ${h.v}</strong><span>${h.what}</span><span class="muted">${h.who}</span>${h.v === version ? tag('green', 'Dipakai sekarang') : `<button class="link" data-use="${h.v}">Muat versi ini<span class="visually-hidden"> ${h.v}</span></button>`}</li>`).join('');
}
form.oninput = model;
form.onsubmit = (e) => {
	e.preventDefault();
	const d = draft(), diff = Object.keys(MODEL).filter((k) => d[k] !== used[k]);
	HISTORY.unshift({ v: HISTORY[0].v + 1, who: `Admin, hari ini ${now()}`, what: diff.map((k) => `${MODEL[k]}: ${esc(shown(k, used[k]))} menjadi <b>${esc(shown(k, d[k]))}</b>`).join('<br>'), set: d });
	version = HISTORY[0].v; used = d; tested = ''; model();
	toast(`Versi ${version} disimpan`, 'Dipakai mulai halaman berikutnya (contoh).');
};
$('#m-cancel').onclick = () => { fill(used); model(); };
$('#m-test').onclick = (e) => {
	if (!form.reportValidity()) return;
	const b = e.currentTarget, d = JSON.stringify(draft()); b.disabled = true; b.textContent = 'Sedang diuji...';
	setTimeout(() => { b.disabled = false; b.textContent = 'Uji pengaturan ini'; tested = d; model(); }, 900);
};
$('#m-history').onclick = (e) => { const b = e.target.closest('[data-use]'); if (b) { fill(HISTORY.find((h) => h.v == b.dataset.use).set); model(); $('#m-change').scrollIntoView({ block: 'center' }); } };
model();

// Components
$('#marks').innerHTML = Object.keys(NAMES).map((g) => tag(g)).join('');
$('#show-toast').onclick = () => toast('3 halaman baru perlu dicek', '2 Logbook Operasional, 1 Notulensi Rapat', true);
$('#hide-toast').onclick = () => ($('#toast-place').innerHTML = '');
$('#retry').onclick = () => { $('#fail').textContent = `Dicoba lagi pukul ${now()}, server tetap tidak menjawab (contoh).`; };

// Contrast is computed from the CSS, so this table cannot drift from it.
const css = getComputedStyle(document.documentElement), hex = (n) => css.getPropertyValue('--' + n).trim();
const lum = (h) => [1, 3, 5].map((i) => parseInt(h.substr(i, 2), 16) / 255).map((c) => (c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)).reduce((s, c, i) => s + c * [.2126, .7152, .0722][i], 0);
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
window.CHECKS = [['ink', 'bg', 4.5, 'Teks utama'], ['muted', 'bg', 4.5, 'Keterangan'], ['accent', 'bg', 4.5, 'Tombol utama, tautan'], ['accent-dark', 'accent-bg', 4.5, 'Menu aktif'], ['quality', 'quality-bg', 4.5, 'Ukuran mutu'],
	['green', 'green-bg', 4.5, 'Teks hijau'], ['yellow', 'yellow-bg', 4.5, 'Teks kuning'], ['red', 'red-bg', 4.5, 'Teks merah'],
	['green-fill', 'card', 3, 'Bentuk hijau'], ['yellow-fill', 'ink', 3, 'Bentuk kuning, terhadap tandanya'], ['red-fill', 'card', 3, 'Bentuk merah'], ['field-line', 'card', 3, 'Garis isian'], ['wait-fill', 'card', 3, 'Bentuk menunggu']]
	.map(([a, b, min, use]) => ({ a, b, min, use, hex: hex(a), r: ratio(hex(a), hex(b)) }));
$('#swatches').innerHTML = CHECKS.map((c) => `<div><i style="background:${c.hex}"></i><span>${c.use}</span><code>${c.hex} · ${c.r.toFixed(1).replace('.', ',')}</code></div>`).join('');
route();
