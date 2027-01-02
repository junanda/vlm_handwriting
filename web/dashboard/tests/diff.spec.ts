import { expect, test } from '@playwright/test';
import { alignRows, compare, show } from '../src/lib/diff.ts';
import { EXAMPLES, INVOICE, newField, removeField, slug, toDefinition, toForm } from '../src/lib/doctype.ts';
import { amountText, readAmount } from '../src/lib/money.ts';

const rows = (...names: string[]) => names.map((n) => ({ jam: `0${n.length}:00`, isi: n }));
const keys = ['jam', 'isi'];

test('baris yang ditambah atau dihapus tidak membuat baris lain tampak berubah', () => {
	expect(alignRows(rows('a', 'bb', 'ccc'), rows('bb', 'ccc'), keys)).toEqual([[0, null], [1, 0], [2, 1]]);
	expect(alignRows(rows('a', 'ccc'), rows('a', 'bb', 'ccc'), keys)).toEqual([[0, 0], [null, 1], [1, 2]]);
	expect(alignRows([], rows('a'), keys)).toEqual([[null, 0]]);
	// One field corrected in the remaining row still counts as the same row.
	expect(alignRows(rows('a', 'bb'), [{ jam: '02:00', isi: 'BB' }], keys)).toEqual([[0, null], [1, 0]]);
});

test('alasan menempel pada isiannya, dan yang tidak punya isian tetap tampil', () => {
	const model = { header_context: { nama: 'x' }, extracted_records: [{ paraf: true, tindak_lanjut: null }] };
	const { groups, rest } = compare(['nama'], ['paraf', 'tindak_lanjut', 'field_flags'], model, null, [
		{ path: 'header_context.nama', message: 'ragu' },
		{ path: 'extracted_records[0].Paraf', message: 'ragu' },
		{ path: 'extracted_records[4].paraf', message: 'baris tidak ada' },
		{ path: '(proses)', message: 'batas waktu' }
	]);
	expect(groups[0].lines.at(-1)!.issues).toHaveLength(1);
	expect(groups[1].lines.map((l) => [l.label, l.issues.length])).toEqual([['Paraf', 1], ['Tindak lanjut', 0]]);
	expect(rest.map((i) => i.message).sort()).toEqual(['baris tidak ada', 'batas waktu']);
	expect(groups.flatMap((g) => g.lines).some((l) => l.changed)).toBe(false); // nothing reviewed yet
});

test('nilai tampil apa adanya', () => {
	expect([show(false), show(0), show(['A', 'B']), show(null), show([])]).toEqual(['Tidak', '0', 'A, B', '', '']);
});

test('nama isian dan rupiah mengikuti jenis dokumennya', () => {
	const model = { header_context: { total: 1500000 }, extracted_records: [{ harga_2: 55000.5 }] };
	const { groups } = compare(['total'], ['harga_2'], model, null, [], {
		labels: { 'header_context.total': 'Total tagihan', 'extracted_records[].harga_2': 'Harga' },
		money_fields: ['header_context.total', 'extracted_records[].harga_2']
	});
	const lines = [groups[0].lines.at(-1)!, groups[1].lines[0]];
	expect(lines.map((l) => [l.label, show(l.model, l.money)])).toEqual([['Total tagihan', 'Rp1.500.000'], ['Harga', 'Rp55.000,50']]);
});

test('nominal yang diketik dibaca seperti di server, dan yang tidak pasti ditolak', () => {
	const read = ['55.000', 'Rp 1.500.000,-', '1.500.000,50', '55000', '1,500,000.50', '-15.000', '55.00', '1.5', '5 jt', ''].map(readAmount);
	expect(read).toEqual([55000, 1500000, 1500000.5, 55000, 1500000.5, -15000, 55, undefined, undefined, undefined]);
	for (const n of [0, 999, 1500000, 1500000.5, -15000]) expect(readAmount(amountText(n))).toBe(n);
});

test('jenis dokumen: kunci isian sama dengan server, dan cek hitungan mengikuti isiannya', () => {
	expect(['Nama Barang', 'PPN 11%', '2024', 'Café', '???', 'a'.repeat(90)].map(slug)).toEqual(['nama_barang', 'ppn_11', 'isian_2024', 'cafe', '', 'a'.repeat(60)]);
	for (const d of Object.values(EXAMPLES)) expect(toDefinition(toForm(d, true))).toMatchObject({ checks: d.checks, head: d.head, rows: d.rows });
	const form = toForm(INVOICE, true);
	expect(toDefinition(form)).toMatchObject({ checks: INVOICE.checks, head: INVOICE.head, rows: INVOICE.rows });
	form.rows[1].label = 'Banyaknya';
	expect(toDefinition(form).checks[0]).toEqual({ kind: 'kali', a: 'banyaknya', b: 'harga_satuan', c: 'total_baris' });
	expect(removeField(form, 'rows', form.rows[1].id)).toBe(1);
	expect(removeField(form, 'head', form.head.find((f) => f.label === 'Diskon')!.id)).toBe(0); // a discount is optional
	expect(toDefinition(form).checks.map((c) => c.kind)).toEqual(['jumlah', 'total', 'total']);
	expect(toDefinition(form).checks[1]).toEqual({ kind: 'total', a: 'subtotal', c: 'total' });

	// A new field with the name a saved one had before it was renamed.
	const saved = toForm(INVOICE);
	saved.rows[3].label = 'Harga per buah';
	saved.rows.push({ ...newField(), label: 'Harga satuan' });
	expect(toDefinition(saved).rows.map((f) => f.key).slice(3)).toEqual(['harga_satuan', 'total_baris', 'harga_satuan_2']);
});
