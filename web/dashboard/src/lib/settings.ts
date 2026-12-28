import type { Config, ModelValues } from './types';

export const NAMES: Record<string, string> = {
	pipeline_mode: 'Cara baca bawaan',
	vlm_base_url: 'Server model VLM',
	vlm_model: 'Model VLM',
	vlm_max_tokens: 'Panjang jawaban maksimal (token)',
	vlm_timeout_s: 'Batas waktu satu panggilan (detik)',
	img_max_side: 'Sisi terpanjang gambar untuk VLM (piksel)',
	ocr_base_url: 'Server model OCR',
	ocr_model: 'Model OCR',
	ocr_max_side: 'Sisi terpanjang gambar untuk OCR (piksel)',
	ocr_word_conf: 'Batas keyakinan kata OCR',
	worker_max_jobs: 'Halaman dibaca sekaligus per worker',
	page_timeout_s: 'Batas waktu satu halaman (detik)'
};

export const PATTERNS = { pola1: 'Pola 1: foto langsung ke skema', pola2: 'Pola 2: OCR dulu, lalu isi skema' };

export const EDITABLE = [
	'pipeline_mode',
	'vlm_base_url',
	'vlm_model',
	'img_max_side',
	'ocr_base_url',
	'ocr_model',
	'ocr_max_side',
	'ocr_word_conf'
] as const satisfies (keyof ModelValues)[];

export const valueText = (name: string, value: string | number) =>
	name === 'pipeline_mode' ? (PATTERNS[value as keyof typeof PATTERNS] ?? value) : typeof value === 'number' ? value.toLocaleString('id-ID') : value;

export const valuesOf = (config: Config) =>
	Object.fromEntries(EDITABLE.map((k) => [k, config.settings[k].value])) as unknown as ModelValues;

export const versionName = (version: number) => (version ? `versi ${version}` : 'pengaturan server');
