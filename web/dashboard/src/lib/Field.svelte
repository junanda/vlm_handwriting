<script lang="ts">
	import { untrack } from 'svelte';
	import { label } from './diff';
	import { amountText, readAmount } from './money';
	import { has, type Draft, type Spec } from './draft.svelte';

	/** One editable value of a page. */
	let { draft, spec, place, onedit }: { draft: Draft; spec: Spec; place: string; onedit: () => void } = $props();

	const s = $derived(spec.schema);
	const id = $derived(`f-${place.replace('.', '-')}`);
	const marks = $derived(draft.marks(place));
	const wrong = $derived(marks.some((m) => m.kind === 'wrong'));
	const list = $derived(has(s, 'array'));
	const options = $derived(s.enum ?? (has(s, 'boolean') ? ['true', 'false'] : undefined));

	const format = (v: unknown) =>
		spec.money && typeof v === 'number' ? amountText(v) : (v === null || v === undefined ? '' : Array.isArray(v) ? v.join('\n') : String(v));
	// What is typed stays as typed ("7," on the way to "7,5"); the draft gets the parsed value.
	let text = $state(untrack(() => format(draft.values[place])));
	const wide = untrack(() => list || text.length > 28);

	function parse(raw: string): unknown {
		if (list) return raw.split('\n').map((x) => x.trim()).filter(Boolean);
		const v = raw.trim();
		if (!v) return has(s, 'null') || s.enum ? null : '';
		if (has(s, 'boolean')) return v === 'true';
		if (spec.money) return readAmount(v) ?? v; // "55.000" is 55000 here, in other numbers it is 55
		if (has(s, 'number') || has(s, 'integer')) {
			const n = Number(v.replace(',', '.'));
			return Number.isFinite(n) && (has(s, 'number') || Number.isInteger(n)) ? n : v; // the schema check reports the rest
		}
		return raw;
	}
	function edited() {
		draft.set(place, parse(text));
		onedit();
	}
	const optionName = (o: string) => (o === 'true' ? 'Ya' : o === 'false' ? 'Tidak' : label(o));
</script>

<div class={['field', { wide, wrong, doubt: marks.length && !wrong }]}>
	<label for={id}>{spec.label}</label>
	{#if options}
		<select {id} bind:value={text} onchange={edited} aria-describedby="{id}-why" aria-invalid={wrong ? 'true' : undefined}>
			{#if !s.enum || has(s, 'null') || !text}<option value="">(kosong)</option>{/if}
			{#each options as o (o)}<option value={o}>{optionName(o)}</option>{/each}
			{#if s.enum && text && !s.enum.includes(text)}<option value={text}>{text}</option>{/if}
		</select>
	{:else if list || has(s, 'string')}
		<textarea
			{id}
			rows="1"
			spellcheck="false"
			placeholder={list ? 'Satu nama per baris' : s.description}
			bind:value={text}
			oninput={edited}
			aria-describedby="{id}-why"
			aria-invalid={wrong ? 'true' : undefined}
			{@attach (el) => {
				// Follows its text; field-sizing is not in every browser yet.
				text;
				el.style.height = 'auto';
				el.style.height = `${el.scrollHeight + 2}px`;
			}}></textarea>
	{:else}
		<input
			{id}
			inputmode="decimal"
			autocomplete="off"
			placeholder={s.description}
			bind:value={text}
			oninput={edited}
			onblur={() => {
				if (spec.money && typeof draft.values[place] === 'number') text = format(draft.values[place]);
			}}
			aria-describedby="{id}-why"
			aria-invalid={wrong ? 'true' : undefined}
		/>
	{/if}
	<div id="{id}-why">{#each marks as m (m.message)}<p class="why">{m.message}</p>{/each}{#if marks.length && draft.lost(place)}<p class="lost">Letak di foto tidak ditemukan{draft.near(place) ? ', barisnya disorot.' : '.'}</p>{/if}</div>
</div>

<style>
	.lost {
		font-size: 0.875rem;
		color: var(--muted);
	}
	textarea {
		display: block;
		overflow: hidden;
		padding-block: 9px;
		resize: none;
	}
</style>
