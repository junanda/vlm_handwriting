import type { PageState } from './types';

const time = new Intl.DateTimeFormat('id-ID', { hour: '2-digit', minute: '2-digit' });
const dayTime = new Intl.DateTimeFormat('id-ID', { weekday: 'long', hour: '2-digit', minute: '2-digit' });
const number = new Intl.NumberFormat('id-ID');
const decimal = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 1 });

const ratio = new Intl.NumberFormat('id-ID', { style: 'percent', maximumFractionDigits: 1 });
const whole = new Intl.NumberFormat('id-ID', { style: 'percent', maximumFractionDigits: 0 });

/** 389 of 412 -> "94,4%" */
export const percent = (n: number, of = 1) => ratio.format(n / of);
export const wholePercent = (n: number, of = 1) => whole.format(of ? n / of : 0);

export const clock = (d: Date) => time.format(d);
export const dayClock = (iso: string) => dayTime.format(new Date(iso));
export const count = (n: number | undefined) => number.format(n ?? 0);

/** "Logbook Operasional / Daily Log" -> "Logbook Operasional" */
export const shortName = (project: string) => project.split(' / ')[0];

export function fileSize(bytes: number): string {
	if (bytes >= 1e9) return `${decimal.format(bytes / 1e9)} GB`;
	if (bytes >= 1e6) return `${decimal.format(bytes / 1e6)} MB`;
	return `${number.format(Math.ceil(bytes / 1e3))} KB`;
}

export function duration(seconds: number): string {
	const s = Math.max(0, Math.round(seconds));
	if (s < 60) return `${s} detik`;
	const m = Math.floor(s / 60);
	return m < 60 ? `${m} menit ${s % 60} detik` : `${Math.floor(m / 60)} jam ${m % 60} menit`;
}

export type Tone = 'wait' | 'run' | 'green' | 'yellow' | 'red';

export const GATES = { green: 'Hijau', yellow: 'Kuning', red: 'Merah' };

/** What each colour means for the person reading a chart. */
export const MEANING = {
	green: 'Semua isian terbaca dan sesuai aturan. Selesai tanpa dicek; sebagian kecil diambil sebagai sampel.',
	yellow: 'Ada isian yang diragukan, misalnya katanya kurang jelas. Cocokkan isian yang disorot dengan foto.',
	red: 'Ada isian yang melanggar aturan, misalnya jam 25:10. Cek seluruh halaman.'
};

export function pageLabel(p: PageState): { text: string; tone: Tone } {
	// Once a person has decided, nothing is left to check; the colour still tells how the reading went.
	if (p.review_status && p.gate) return { text: p.status === 'failed' ? 'Gagal dibaca' : GATES[p.gate], tone: p.gate };
	if (p.status === 'queued') return { text: 'Menunggu giliran', tone: 'wait' };
	if (p.status === 'processing') return { text: 'Sedang dibaca', tone: 'run' };
	if (p.status === 'failed') return { text: 'Gagal dibaca, perlu dicek', tone: 'red' };
	if (p.gate === 'green') return { text: 'Hijau: selesai', tone: 'green' };
	if (p.gate === 'yellow') return { text: 'Kuning: perlu dicek', tone: 'yellow' };
	return { text: 'Merah: perlu dicek ulang', tone: 'red' };
}

const stamp = new Intl.DateTimeFormat('id-ID', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
const stampSeconds = new Intl.DateTimeFormat('id-ID', {
	day: 'numeric',
	month: 'short',
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit'
});
export const dateTime = (iso: string) => stamp.format(new Date(iso));
export const dateTimeSeconds = (iso: string) => stampSeconds.format(new Date(iso));
const stampFull = new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'medium' });
/** With the year: for entries that are kept for good. */
export const dateTimeFull = (iso: string) => stampFull.format(new Date(iso));
export const seconds = (s: number) => (s < 0.1 ? '< 0,1 detik' : s < 60 ? `${decimal.format(s)} detik` : duration(s));

export const STAGES: Record<string, string> = {
	received: 'Diterima',
	queued: 'Masuk antrean',
	started: 'Mulai dibaca',
	ocr: 'OCR',
	map: 'Isi skema',
	read: 'Baca gambar',
	compare: 'Baca ulang untuk pembanding',
	validate: 'Cek aturan',
	retry: 'Dicoba lagi',
	done: 'Selesai',
	locate: 'Cari letak isian',
	failed: 'Gagal'
};
/** What someone did, from the audit log; it follows the name in a sentence. */
export const ACTIONS: Record<string, string> = {
	view: 'membuka halaman',
	approve: 'menyetujui',
	rephoto: 'meminta foto ulang',
	upload: 'mengunggah',
	config_test: 'memakai halaman ini untuk menguji pengaturan model',
	photo_delete: 'menghapus foto sesuai aturan retensi',
	requeue: 'mengantrekan ulang halaman',
	export: 'mengekspor data',
	login: 'masuk',
	login_failed: 'gagal masuk',
	logout: 'keluar',
	config_change: 'mengubah pengaturan model',
	document_type_save: 'menyimpan jenis dokumen',
	document_type_archive: 'mengarsipkan atau memakai lagi jenis dokumen',
	document_type_reviewers: 'mengatur validator jenis dokumen',
	document_type_test: 'menguji jenis dokumen dengan satu foto',
	user_add: 'membuat akun',
	user_passwd: 'mengganti password akun',
	user_disable: 'menonaktifkan akun',
	clock_synced: 'mencatat jam server tersinkron',
	clock_unsynced: 'mencatat jam server tidak tersinkron',
	clock_unknown: 'mencatat jam server tidak bisa dicek'
};
export const LEVELS: Record<string, string> = { info: 'Info', warning: 'Peringatan', error: 'Error' };

export const reviewLabel = (status: 'approved' | 'rephoto') => (status === 'approved' ? 'Disetujui' : 'Diminta foto ulang');

/** Local calendar day from <input type="date"> to an instant; `days` later for an inclusive end. */
export function dayStart(day: string, days = 0): string {
	const [y, m, d] = day.split('-').map(Number);
	return new Date(y, m - 1, d + days).toISOString();
}

/** A query string without the empty values. */
export function query(params: Record<string, string | number | undefined>): string {
	return new URLSearchParams(
		Object.entries(params)
			.filter(([, v]) => v !== undefined && v !== '')
			.map(([k, v]) => [k, String(v)])
	).toString();
}

/** Messages from the server start in lower case. */
export const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
