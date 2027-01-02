import type { FieldKind, TypeCheck, TypeDefinition, TypeError, TypeField, Writing } from './types';

export const KINDS: Record<FieldKind, string> = {
	teks: 'Teks',
	angka: 'Angka',
	uang: 'Uang (Rp)',
	tanggal: 'Tanggal',
	jam: 'Jam',
	pilihan: 'Pilihan',
	kode: 'Kode berpola',
	yatidak: 'Ya atau tidak',
	daftar: 'Daftar nama',
	tekanan: 'Tekanan darah'
};
export const WRITINGS: Record<Writing, string> = { tangan: 'Tulisan tangan', cetak: 'Teks cetak', campuran: 'Cetak dan tulisan tangan' };

export type Part = 'head' | 'rows';
export const PARTS: Part[] = ['head', 'rows'];

/** A field as it is typed: numbers and options are text until they are sent. */
export interface FormField {
	id: number;
	/** Only for a field that was saved before; its key and type are fixed. */
	key?: string;
	label: string;
	type: FieldKind;
	required: boolean;
	options: string;
	outside: NonNullable<TypeField['outside']>;
	min: string;
	max: string;
	mask: string;
}
/** Points at the fields by id, so renaming one changes nothing here. 0: not chosen. */
export interface FormCheck {
	id: number;
	kind: TypeCheck['kind'];
	a: number;
	b: number;
	c: number;
	d: number;
	e: number;
}
export interface TypeForm {
	title: string;
	writing: Writing;
	hint: string;
	head: FormField[];
	rows: FormField[];
	checks: FormCheck[];
}

/** Which part each number of a calculation comes from. */
const FROM: Record<TypeCheck['kind'], Partial<Record<'a' | 'b' | 'c' | 'd' | 'e', Part>>> = {
	kali: { a: 'rows', b: 'rows', c: 'rows' },
	jumlah: { a: 'rows', c: 'head' },
	total: { a: 'head', b: 'head', d: 'head', e: 'head', c: 'head' }
};
const SLOTS = ['a', 'b', 'c', 'd', 'e'] as const;

let last = 0;
export const newField = (): FormField => ({ id: ++last, label: '', type: 'teks', required: false, options: '', outside: 'error', min: '', max: '', mask: '' });
export const newCheck = (kind: TypeCheck['kind']): FormCheck => ({ id: ++last, kind, a: 0, b: 0, c: 0, d: 0, e: 0 });
export const blank = (): TypeForm => ({ title: '', writing: 'tangan', hint: '', head: [newField()], rows: [], checks: [] });

const typed = (n?: number) => (n === undefined ? '' : String(n).replace('.', ','));
/** `copy`: the start of another type, so no field is a saved one. */
export function toForm(d: TypeDefinition, copy = false): TypeForm {
	const ids: Record<Part, Map<string, number>> = { head: new Map(), rows: new Map() };
	const fields = (part: Part) =>
		d[part].map((f): FormField => {
			const field = newField();
			ids[part].set(f.key!, field.id);
			return {
				...field,
				key: copy ? undefined : f.key,
				label: f.label,
				type: f.type,
				required: f.required,
				options: f.options?.join(', ') ?? '',
				outside: f.outside ?? 'error',
				min: typed(f.min),
				max: typed(f.max),
				mask: f.mask ?? ''
			};
		});
	const [head, rows] = [fields('head'), fields('rows')];
	const checks = d.checks.map((c) => {
		const check = newCheck(c.kind);
		for (const s of SLOTS) check[s] = ids[FROM[c.kind][s] ?? 'head'].get(c[s] ?? '') ?? 0;
		return check;
	});
	return { title: d.title, writing: d.writing, hint: d.hint, head, rows, checks };
}

/** Like slug() in app/domain/document_type.py. */
export function slug(text: string): string {
	const s = text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 60).replace(/_+$/, '');
	return /^\d/.test(s) ? `isian_${s}` : s;
}

/** Field id -> the key it has or will get. A field without a name has none. */
export function keysOf(fields: FormField[]): Map<number, string> {
	const keys = new Map(fields.flatMap((f) => (f.key ? [[f.id, f.key] as const] : [])));
	const taken = new Set(keys.values());
	for (const f of fields) {
		const base = slug(f.label);
		if (f.key || !base) continue;
		let key = base;
		for (let n = 2; taken.has(key); n++) key = `${base}_${n}`;
		taken.add(key);
		keys.set(f.id, key);
	}
	return keys;
}

const numberOf = (text: string) => (text.trim() ? Number(text.trim().replace(',', '.')) : undefined);

export function toDefinition(form: TypeForm): TypeDefinition {
	const keys = { head: keysOf(form.head), rows: keysOf(form.rows) };
	const fields = (part: Part) =>
		form[part].map((f): TypeField => ({
			key: keys[part].get(f.id),
			label: f.label,
			type: f.type,
			required: f.required,
			...(f.type === 'pilihan' && { options: f.options.split(',').map((o) => o.trim()).filter(Boolean), outside: f.outside }),
			...(f.type === 'angka' && { min: numberOf(f.min), max: numberOf(f.max) }),
			...(f.type === 'kode' && { mask: f.mask })
		}));
	return {
		title: form.title,
		writing: form.writing,
		hint: form.hint,
		head: fields('head'),
		rows: fields('rows'),
		checks: form.checks.map((c) => ({
			kind: c.kind,
			...Object.fromEntries(
				SLOTS.flatMap((s) => {
					const part = FROM[c.kind][s];
					const key = part && numbers(form[part]).some((f) => f.id === c[s]) && keys[part].get(c[s]);
					return key ? [[s, key]] : [];
				})
			)
		}))
	};
}

/** Fields that can be calculated with. */
export const numbers = (fields: FormField[]) => fields.filter((f) => (f.type === 'angka' || f.type === 'uang') && f.label.trim());

/** Text that is not a number cannot be sent; everything else is checked by the server. */
export function numberErrors(form: TypeForm): TypeError[] {
	return PARTS.flatMap((part) =>
		form[part].flatMap((f, i) =>
			f.type !== 'angka'
				? []
				: (['min', 'max'] as const).filter((k) => !Number.isFinite(numberOf(f[k]) ?? 0)).map((k) => ({ path: `${part}[${i}].${k}`, message: 'Tulis angka saja, misalnya 0 atau 2,5.' }))
		)
	);
}

/** Without the field, and without the calculations that cannot go on without it. */
export function removeField(form: TypeForm, part: Part, id: number): number {
	form[part] = form[part].filter((f) => f.id !== id);
	const before = form.checks.length;
	form.checks = form.checks.filter((c) => c.a !== id && c.c !== id && !(c.kind === 'kali' && c.b === id));
	for (const c of form.checks) for (const s of ['b', 'd', 'e'] as const) if (c[s] === id) c[s] = 0;
	return before - form.checks.length;
}

const f = (key: string, label: string, type: FieldKind = 'teks', required = false): TypeField => ({ key, label, type, required });
/** Prices include PPN: it is not added to the total, only compared with it when DPP is on the invoice. */
export const INVOICE: TypeDefinition = {
	title: 'Invoice',
	writing: 'cetak',
	hint: 'Halaman berisi invoice dari penjual. Tabel hanya memuat barang atau jasa yang dibeli; subtotal, diskon, pajak, total, dan pembayaran bukan baris tabel. Jumlah adalah banyaknya barang (qty). Harga satuan adalah harga untuk satu barang. Total baris adalah jumlah dikali harga satuan. Harga sudah termasuk PPN. Subtotal adalah jumlah semua total baris sebelum diskon. DPP adalah total sebelum pajak, dan PPN adalah nominal pajaknya. Tulis nominal hanya angkanya, tanpa kode atau huruf di belakangnya.',
	head: [
		f('nomor_invoice', 'Nomor invoice', 'teks', true),
		f('tanggal', 'Tanggal', 'tanggal', true),
		f('jatuh_tempo', 'Jatuh tempo', 'tanggal'),
		f('penjual', 'Penjual', 'teks', true),
		f('pembeli', 'Pembeli'),
		f('subtotal', 'Subtotal', 'uang'),
		f('diskon', 'Diskon', 'uang'),
		f('dpp', 'DPP', 'uang'),
		f('ppn', 'PPN', 'uang'),
		f('total', 'Total', 'uang', true)
	],
	rows: [
		f('nama_barang', 'Nama barang', 'teks', true),
		f('jumlah', 'Jumlah', 'angka', true),
		f('satuan', 'Satuan'),
		f('harga_satuan', 'Harga satuan', 'uang', true),
		f('total_baris', 'Total baris', 'uang', true)
	],
	checks: [
		{ kind: 'kali', a: 'jumlah', b: 'harga_satuan', c: 'total_baris' },
		{ kind: 'jumlah', a: 'total_baris', c: 'subtotal' },
		{ kind: 'total', a: 'subtotal', b: 'diskon', c: 'total' },
		{ kind: 'total', a: 'dpp', d: 'ppn', c: 'total' }
	]
};

/** Shop receipts and restaurant bills: tax is in the prices at one and comes on top at the other. */
export const STRUK: TypeDefinition = {
	title: 'Struk',
	writing: 'campuran',
	hint: "Foto berisi satu struk belanja, tagihan restoran, atau bon toko. Tabel hanya memuat barang yang dibeli; subtotal, biaya layanan, pajak, total, dan pembayaran bukan baris tabel. Nama barang bisa tertulis di atas jumlah dan harganya, misalnya '4x @45.000 180.000' milik nama di atasnya. Penjual adalah nama toko saja, tanpa alamat dan NPWP. Subtotal adalah jumlah harga semua barang; kalau struk hanya menulis total belanja, isi dengan nominal itu. Diskon hanya diisi kalau tertulis diskon atau potongan. Biaya layanan adalah service charge. DPP hanya diisi kalau tertulis DPP. Pajak adalah nominal di belakang tulisan PPN, PJK, PB1, atau TAX, misalnya 2,727 dari 'DPP= 27,273 PJK= 2,727'. Tulis nominal hanya angkanya.",
	head: [
		f('tanggal', 'Tanggal', 'tanggal', true),
		f('penjual', 'Penjual', 'teks', true),
		f('subtotal', 'Subtotal', 'uang', true),
		f('diskon', 'Diskon', 'uang'),
		f('biaya_layanan', 'Biaya layanan', 'uang'),
		f('dpp', 'DPP', 'uang'),
		f('pajak', 'Pajak', 'uang'),
		f('total', 'Total', 'uang', true)
	],
	rows: [
		f('nama_barang', 'Nama barang', 'teks', true),
		f('jumlah', 'Jumlah', 'angka'),
		f('harga_satuan', 'Harga satuan', 'uang'),
		f('total_baris', 'Total baris', 'uang', true)
	],
	checks: [
		{ kind: 'kali', a: 'jumlah', b: 'harga_satuan', c: 'total_baris' },
		{ kind: 'jumlah', a: 'total_baris', c: 'subtotal' },
		{ kind: 'total', a: 'subtotal', b: 'diskon', d: 'biaya_layanan', e: 'pajak', c: 'total' },
		{ kind: 'total', a: 'dpp', d: 'pajak', c: 'total' }
	]
};
export const EXAMPLES: Record<string, TypeDefinition> = { invoice: INVOICE, struk: STRUK };

/** Made-up values for the preview; those of the examples add up. */
const SAMPLES: Record<string, unknown> = {
	nomor_invoice: 'INV-0012',
	penjual: 'Toko Contoh',
	pembeli: 'PT Contoh Pembeli',
	jatuh_tempo: '2027-01-12',
	subtotal: 965000,
	diskon: 15000,
	dpp: 855856,
	biaya_layanan: 0,
	ppn: 94144,
	pajak: 94144,
	total: 950000,
	nama_barang: ['Kertas A4', 'Tinta printer', 'Map plastik'],
	jumlah: [10, 4, 25],
	satuan: ['rim', 'botol', 'buah'],
	harga_satuan: [55000, 85000, 3000],
	total_baris: [550000, 340000, 75000]
};
function sample(field: FormField, key: string, row?: number): unknown {
	const known = SAMPLES[key];
	const value = Array.isArray(known) ? (row === undefined ? undefined : known[row]) : row === undefined ? known : undefined;
	const isNumber = field.type === 'angka' || field.type === 'uang';
	if (value !== undefined && (isNumber ? typeof value === 'number' : typeof value === 'string' && ['teks', 'tanggal'].includes(field.type))) return value;
	let digit = 0;
	switch (field.type) {
		case 'angka':
			return numberOf(field.min) || 12;
		case 'uang':
			return 150000;
		case 'tanggal':
			return '2026-12-29';
		case 'jam':
			return '08:30';
		case 'pilihan':
			return field.options.split(',')[0].trim() || 'Contoh';
		case 'kode':
			return field.mask.replace(/\\(.)|[9A]/g, (c, kept) => kept ?? (c === '9' ? String(++digit % 10) : 'A'));
		case 'yatidak':
			return true;
		case 'daftar':
			return ['Contoh A', 'Contoh B'];
		case 'tekanan':
			return '120/80';
		default:
			return 'Contoh';
	}
}

export interface SampleField {
	key: string;
	label: string;
	money: boolean;
	values: unknown[];
}
/** The named fields of one part with their values: one for the head, three rows for the table. */
export function samples(form: TypeForm, part: Part): SampleField[] {
	const keys = keysOf(form[part]);
	return form[part].flatMap((x) => {
		const key = keys.get(x.id);
		if (!key) return [];
		const values = part === 'head' ? [sample(x, key)] : [0, 1, 2].map((i) => sample(x, key, i));
		return [{ key, label: x.label, money: x.type === 'uang', values }];
	});
}
