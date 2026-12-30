import { rupiah } from './money';
import type { Issue, PageData, PageDetail } from './types';

export interface Line {
	/** Where the model's value belongs ("h.tanggal", "3.jam"); empty when it has none. */
	place: string;
	label: string;
	model: unknown;
	reviewed: unknown;
	changed: boolean;
	issues: Issue[];
	money?: boolean;
}

export interface Group {
	title: string;
	note: '' | 'added' | 'removed';
	lines: Line[];
}

type Row = Record<string, unknown>;

const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
export const label = (key: string) => (key.charAt(0).toUpperCase() + key.slice(1)).replaceAll('_', ' ');

type Named = Pick<PageDetail['profile'], 'labels' | 'money_fields'>;
type Part = 'header_context' | 'extracted_records[]';
export const fieldName = (p: Named, part: Part, key: string) => p.labels?.[`${part}.${key}`] ?? label(key);
export const isMoney = (p: Named, part: Part, key: string) => !!p.money_fields?.includes(`${part}.${key}`);

/**
 * Pairs of [model row, reviewed row]. When the reviewer added or removed rows, comparing by position would mark
 * every row after it as changed, so rows are matched to keep the number of differing fields smallest.
 */
export function alignRows(a: Row[], b: Row[], keys: string[]): [number | null, number | null][] {
	if (a.length === b.length) return a.map((_, i) => [i, i]);
	const distance = (x: Row, y: Row) => keys.filter((k) => !same(x[k], y[k])).length / Math.max(1, keys.length);
	const GAP = 0.45; // two rows are the same row when fewer than 90% of the fields differ
	const cost = Array.from({ length: a.length + 1 }, (_, i) =>
		Array.from({ length: b.length + 1 }, (_, j) => (i === 0 ? j * GAP : j === 0 ? i * GAP : 0))
	);
	for (let i = 1; i <= a.length; i++)
		for (let j = 1; j <= b.length; j++)
			cost[i][j] = Math.min(
				cost[i - 1][j - 1] + distance(a[i - 1], b[j - 1]),
				cost[i - 1][j] + GAP,
				cost[i][j - 1] + GAP
			);
	const pairs: [number | null, number | null][] = [];
	let i = a.length;
	let j = b.length;
	while (i || j) {
		if (i && j && cost[i][j] === cost[i - 1][j - 1] + distance(a[i - 1], b[j - 1])) pairs.push([--i, --j]);
		else if (i && cost[i][j] === cost[i - 1][j] + GAP) pairs.push([--i, null]);
		else pairs.push([null, --j]);
	}
	return pairs.reverse();
}

/** Models sometimes flag a field by its printed label ("Paraf", "TL") instead of its key. */
export function fieldOf(name: string, keys: string[]): string | undefined {
	if (keys.includes(name)) return name;
	const want = name.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
	return want ? (keys.find((k) => k === want) ?? keys.find((k) => k.startsWith(want))) : undefined;
}

/** The page as groups of fields: page header first, then each record. `rest` holds issues without a field. */
export function compare(
	headerKeys: string[],
	recordKeys: string[],
	model: PageData,
	reviewed: PageData | null,
	issues: Issue[],
	profile: Named = {}
): { groups: Group[]; rest: Issue[] } {
	const keys = recordKeys.filter((k) => k !== 'field_flags');
	const at = new Map<string, Issue[]>();
	const rest: Issue[] = [];
	for (const issue of issues) {
		const m = issue.path.match(/^(?:(header_context)|extracted_records\[(\d+)\])\.(.+)$/);
		const field = m ? fieldOf(m[3], m[1] ? headerKeys : keys) : undefined;
		const place = field ? `${m![2] ?? 'h'}.${field}` : ['document_type', 'page_number_detected'].includes(issue.path) ? issue.path : '';
		if (place) at.set(place, [...(at.get(place) ?? []), issue]);
		else rest.push(issue);
	}
	const named = (part: Part, key: string) => fieldName(profile, part, key);
	const line = (text: string, a: unknown, b: unknown, place: string, money = false): Line => ({
		place,
		money,
		label: text,
		model: a,
		reviewed: b,
		changed: reviewed !== null && !same(a, b),
		issues: at.get(place) ?? []
	});

	const groups: Group[] = [
		{
			title: 'Kepala halaman',
			note: '',
			lines: [
				line('Jenis dokumen', model.document_type, reviewed?.document_type, 'document_type'),
				line('Nomor halaman', model.page_number_detected, reviewed?.page_number_detected, 'page_number_detected'),
				...headerKeys.map((k) => line(named('header_context', k), model.header_context?.[k], reviewed?.header_context?.[k], `h.${k}`, isMoney(profile, 'header_context', k)))
			]
		}
	];
	const before = model.extracted_records ?? [];
	const after = reviewed ? (reviewed.extracted_records ?? []) : before;
	for (const [i, j] of alignRows(before, after, keys)) {
		groups.push({
			title: `Baris ${(j ?? i)! + 1}`,
			note: i === null ? 'added' : j === null ? 'removed' : '',
			lines: keys.map((k) =>
				line(
					named('extracted_records[]', k),
					i === null ? null : before[i][k],
					j === null ? null : after[j][k],
					i === null ? '' : `${i}.${k}`,
					isMoney(profile, 'extracted_records[]', k)
				)
			)
		});
	}
	// An issue on a row that does not exist would otherwise disappear.
	for (const [place, list] of at) if (/^\d/.test(place) && +place.split('.')[0] >= before.length) rest.push(...list);
	return { groups, rest };
}

export function show(value: unknown, money = false): string {
	if (money && typeof value === 'number') return rupiah(value);
	if (value === null || value === undefined || value === '' || (Array.isArray(value) && !value.length)) return '';
	if (typeof value === 'boolean') return value ? 'Ya' : 'Tidak';
	if (Array.isArray(value)) return value.map((v) => show(v)).join(', ');
	return typeof value === 'object' ? JSON.stringify(value) : String(value);
}
