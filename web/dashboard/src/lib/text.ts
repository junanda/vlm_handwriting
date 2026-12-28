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

export function pageLabel(p: PageState): { text: string; tone: Tone } {
	if (p.status === 'queued') return { text: 'Menunggu giliran', tone: 'plain' };
	if (p.status === 'processing') return { text: 'Sedang dibaca', tone: 'plain' };
	if (p.status === 'failed') return { text: 'Gagal dibaca, perlu dicek', tone: 'red' };
	if (p.gate === 'green') return { text: 'Hijau: selesai', tone: 'green' };
	if (p.gate === 'yellow') return { text: 'Kuning: perlu dicek', tone: 'yellow' };
	return { text: 'Merah: perlu dicek ulang', tone: 'red' };
}
