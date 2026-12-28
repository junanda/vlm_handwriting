import { expect, test } from '@playwright/test';
import { alignRows, compare, show } from '../src/lib/diff.ts';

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
