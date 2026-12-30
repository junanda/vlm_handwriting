import { SvelteSet } from 'svelte/reactivity';
import { boxesOf, kindOf, rowArea, type Boxes, type Spot } from './boxes';
import { alignRows, fieldName, fieldOf, isMoney } from './diff';
import type { Box, FieldSchema, Issue, Locations, PageData, PageDetail } from './types';

export interface Spec {
	key: string;
	label: string;
	schema: FieldSchema;
	money?: boolean;
}
export interface Mark {
	kind: 'doubt' | 'wrong';
	message: string;
}

export const has = (s: FieldSchema, type: string) => [s.type ?? []].flat().includes(type);
const empty = (s: FieldSchema) => (has(s, 'array') ? [] : null);

/**
 * A page as the reviewer edits it. Every field has a place ("h.tanggal", "3.jam"); a row keeps its number when
 * another is removed, so what the model doubted stays with the right field.
 */
export class Draft {
	readonly id: string;
	readonly version: number;
	readonly head: Spec[];
	readonly columns: Spec[];
	rows = $state<number[]>([]);
	values = $state<Record<string, unknown>>({});
	dirty = $state(false);

	/** Row here -> row as the model read it, which is what the boxes belong to. */
	#from = new Map<number, number>();
	#boxes = $state.raw<Boxes>();

	#next = 0;
	#touched = new SvelteSet<string>();
	#model: { place: string; path: string; mark: Mark }[] = [];
	#rules = $state.raw<{ place: string; path: string; mark: Mark }[]>([]);

	constructor(d: PageDetail) {
		this.id = d.page.page_id;
		this.version = d.page.version;
		const top = d.profile.output_schema.properties;
		const specs = (props: Record<string, FieldSchema> = {}, part: 'header_context' | 'extracted_records[]', prefix = '') =>
			Object.entries(props).map(([k, schema]) => ({
				key: prefix + k,
				label: fieldName(d.profile, part, k),
				schema,
				money: isMoney(d.profile, part, k)
			}));
		this.head = [
			{ key: 'document_type', label: 'Jenis dokumen', schema: top.document_type },
			{ key: 'page_number_detected', label: 'Nomor halaman', schema: top.page_number_detected },
			...specs(top.header_context?.properties, 'header_context', 'h.')
		];
		this.columns = specs(top.extracted_records.items.properties, 'extracted_records[]').filter((c) => c.key !== 'field_flags');

		const data = d.reviewed ?? d.model.data;
		const values: Record<string, unknown> = { document_type: data.document_type, page_number_detected: data.page_number_detected };
		for (const s of this.head.slice(2)) values[s.key] = data.header_context?.[s.key.slice(2)] ?? empty(s.schema);
		for (const row of data.extracted_records ?? []) {
			for (const c of this.columns) values[`${this.#next}.${c.key}`] = row[c.key] ?? empty(c.schema);
			this.rows.push(this.#next++);
		}
		this.values = values;
		const keys = this.columns.map((c) => c.key);
		for (const [model, here] of alignRows(d.model.data.extracted_records ?? [], data.extracted_records ?? [], keys))
			if (model !== null && here !== null) this.#from.set(here, model);
		this.locate(d.locations);
		// A person has already judged what the model doubted on a page that was decided before.
		if (!d.reviewed) this.#model = d.issues.map((i) => this.#locate(i, kindOf(i.message)));
	}

	#locate(i: Issue, kind: Mark['kind']) {
		const m = i.path.match(/^(?:(header_context)|extracted_records\[(\d+)\])\.(.+)$/);
		let place = this.head.some((s) => s.key === i.path) ? i.path : '';
		if (m) {
			const keys = m[1] ? this.head.slice(2).map((s) => s.key.slice(2)) : this.columns.map((c) => c.key);
			const field = fieldOf(m[3], keys);
			const row = m[1] ? 'h' : this.rows[+m[2]];
			if (field && row !== undefined) place = `${row}.${field}`;
		}
		return { place, path: i.path, mark: { kind, message: i.message } };
	}

	/** What the model marked, until the field is edited, and the rules that are broken now. */
	#shown = $derived.by(() => {
		const seen = new Set<string>();
		return [...this.#model.filter((i) => !this.#touched.has(i.place)), ...this.#rules].filter((i) => {
			const key = `${i.place || i.path}: ${i.mark.message}`;
			return !seen.has(key) && seen.add(key);
		});
	});
	marks = (place: string): Mark[] => this.#shown.filter((i) => i.place === place).map((i) => i.mark);
	/** Marks that belong to the page and not to one field. */
	general = $derived(this.#shown.filter((i) => !i.place));

	locate(found: Locations) {
		this.#boxes = boxesOf(found) ?? this.#boxes;
	}
	/** The place in the model's own rows. A row the reviewer added has none. */
	#origin(place: string): string | undefined {
		const m = place.match(/^(\d+)(\..+)$/);
		if (!m) return place;
		const row = this.#from.get(+m[1]);
		return row === undefined ? undefined : row + m[2];
	}
	#box(place: string): Box | undefined {
		const origin = this.#origin(place);
		return origin === undefined ? undefined : this.#boxes?.[origin];
	}
	/** The fields were looked for on the photo; those without a box were not found. */
	get located() {
		return !!this.#boxes;
	}

	/** Every field in the order of the form. */
	fields = $derived.by(() => [
		...this.head.map((s) => ({ place: s.key, label: s.label })),
		...this.rows.flatMap((r, n) => this.columns.map((c) => ({ place: `${r}.${c.key}`, label: `${c.label}, baris ${n + 1}` })))
	]);
	/** Places that need a look. */
	todo = $derived.by(() => {
		const marked = new Set(this.#shown.map((i) => i.place));
		return this.fields.filter((f) => marked.has(f.place)).map((f) => f.place);
	});
	spots = $derived.by(() =>
		this.fields.flatMap(({ place, label }): Spot[] => {
			const box = this.#box(place);
			if (!box) return [];
			const marks = this.marks(place);
			return [{ place, box, label, kind: marks.some((m) => m.kind === 'wrong') ? 'wrong' : marks.length ? 'doubt' : 'plain' }];
		})
	);
	/** Looked for, but not found on the photo. A row the reviewer added was never looked for. */
	lost(place: string): boolean {
		return !!this.#boxes && this.#origin(place) !== undefined && !this.#box(place);
	}
	near(place: string): Box | undefined {
		const origin = this.#origin(place);
		return this.#boxes && origin !== undefined ? rowArea(this.#boxes, origin) : undefined;
	}

	set(place: string, value: unknown) {
		this.values[place] = value;
		this.#touched.add(place);
		this.dirty = true;
	}

	addRow(): number {
		const row = this.#next++;
		for (const c of this.columns) this.values[`${row}.${c.key}`] = empty(c.schema);
		this.rows.push(row);
		this.dirty = true;
		return row;
	}

	removeRow(row: number) {
		this.rows = this.rows.filter((r) => r !== row);
		for (const c of this.columns) this.#touched.add(`${row}.${c.key}`);
		this.#rules = this.#rules.filter((i) => !i.place.startsWith(`${row}.`));
		this.dirty = true;
	}

	/** The result of checking `data()`; ask only while the rows are still the same. */
	broken(issues: Issue[]) {
		this.#rules = issues.filter((i) => i.kind !== 'doubt').map((i) => this.#locate(i, 'wrong'));
	}

	data(): PageData {
		const v = this.values;
		return {
			document_type: v.document_type,
			page_number_detected: v.page_number_detected,
			header_context: Object.fromEntries(this.head.slice(2).map((s) => [s.key.slice(2), v[s.key]])),
			extracted_records: this.rows.map((r) => ({
				...Object.fromEntries(this.columns.map((c) => [c.key, v[`${r}.${c.key}`]])),
				field_flags: []
			}))
		};
	}
}

/** Edits outlive the screen when the session ends halfway; only the same person gets them back. */
class Kept {
	draft?: Draft;
	#user = '';

	keep(draft: Draft, user: string) {
		this.draft = draft;
		this.#user = user;
	}
	/** The edits of this page, unless someone has decided on it since. */
	take(d: PageDetail, user: string): Draft | undefined {
		const k = this.draft;
		return k?.dirty && k.id === d.page.page_id && k.version === d.page.version && this.#user === user ? k : undefined;
	}
	clear() {
		this.draft = undefined;
	}
}
export const kept = new Kept();
