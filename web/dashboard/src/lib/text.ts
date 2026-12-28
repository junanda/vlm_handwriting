import type { PageState } from './types';

const time = new Intl.DateTimeFormat('id-ID', { hour: '2-digit', minute: '2-digit' });
const dayTime = new Intl.DateTimeFormat('id-ID', { weekday: 'long', hour: '2-digit', minute: '2-digit' });
const number = new Intl.NumberFormat('id-ID');
const decimal = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 1 });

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

export type Tone = 'plain' | 'green' | 'yellow' | 'red';

const GATES = { green: 'Hijau', yellow: 'Kuning', red: 'Merah' };

export function pageLabel(p: PageState): { text: string; tone: Tone } {
	// Once a person has decided, nothing is left to check; the colour still tells how the reading went.
	if (p.review_status && p.gate) return { text: p.status === 'failed' ? 'Gagal dibaca' : GATES[p.gate], tone: p.gate };
	if (p.status === 'queued') return { text: 'Menunggu giliran', tone: 'plain' };
	if (p.status === 'processing') return { text: 'Sedang dibaca', tone: 'plain' };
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
	failed: 'Gagal'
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
