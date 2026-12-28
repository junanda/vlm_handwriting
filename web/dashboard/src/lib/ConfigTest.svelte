<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import { api } from './api';
	import { compare, show, type Group } from './diff';
	import { session } from './session.svelte';
	import { count, dateTime, seconds } from './text';
	import type { ConfigTrial, ModelValues, PageData, PageDetail, PageRow } from './types';

	interface Props {
		settings: ModelValues;
		valid: () => boolean;
		/** Called with the settings, as JSON, that a finished trial used. */
		ontested: (settings: string) => void;
	}
	let { settings, valid, ontested }: Props = $props();

	const EVERY_MS = 2000;
	const GATES = { green: 'hijau', yellow: 'kuning', red: 'merah' };

	let checked = $state.raw<PageRow[]>([]);
	let unchecked = $state.raw<PageRow[]>([]);
	let loaded = $state(false);
	let pageId = $state('');
	let trial = $state.raw<ConfigTrial>();
	let detail = $state.raw<PageDetail>();
	let usedSettings = $state('');
	let busy = $state(false);
	let error = $state('');
	let timer: ReturnType<typeof setTimeout>;
	let gone = false;
	onDestroy(() => {
		gone = true;
		clearTimeout(timer);
	});

	onMount(async () => {
		try {
			const find = async (review: string) =>
				(await api<{ items: PageRow[] }>(`/v1/admin/pages?status=done&review=${review}&limit=25`)).items.filter((p) => !p.photo_deleted_at);
			[checked, unchecked] = await Promise.all([find('approved'), find('none')]);
			pageId = (checked[0] ?? unchecked[0])?.page_id ?? '';
			loaded = true;
		} catch (e) {
			error = (e as Error).message;
		}
	});

	async function run() {
		if (!valid()) return;
		busy = true;
		error = '';
		trial = detail = undefined;
		usedSettings = JSON.stringify(settings);
		try {
			const { test_id } = await api<{ test_id: string }>('/v1/admin/config/test', { page_id: pageId, settings });
			await follow(test_id);
		} catch (e) {
			error = (e as Error).message;
			busy = false;
		}
	}

	async function follow(id: string) {
		if (gone) return;
		const t = await api<ConfigTrial>(`/v1/admin/config/test/${id}`);
		if (t.status === 'done') {
			detail = await api<PageDetail>(`/v1/review/pages/${t.page_id}`);
			ontested(usedSettings);
		}
		trial = t;
		if (t.status === 'failed') error = `Uji gagal: ${t.error}.`;
		if (t.status === 'queued' || t.status === 'running') {
			timer = setTimeout(
				() =>
					follow(id).catch((e) => {
						error = (e as Error).message;
						busy = false;
					}),
				EVERY_MS
			);
		} else busy = false;
	}

	/** Only fields that hold something in either reading: two empty fields say nothing about the model. */
	function score(groups: Group[]) {
		const lines = groups.flatMap((g) => g.lines).filter((l) => show(l.model) || show(l.reviewed));
		return { same: lines.filter((l) => !l.changed).length, total: lines.length };
	}

	const result = $derived.by(() => {
		if (!trial?.result || !detail) return;
		const props = detail.profile.output_schema.properties;
		const against = (data: PageData, base: PageData) =>
			compare(Object.keys(props.header_context?.properties ?? {}), Object.keys(props.extracted_records.items.properties), data, base, []).groups;
		const groups = against(trial.result.data, detail.reviewed ?? detail.model.data);
		return {
			gate: trial.result.gate,
			latency: trial.result.latency_s,
			issues: trial.result.issues,
			score: score(groups),
			before: detail.reviewed ? score(against(detail.model.data, detail.reviewed)) : undefined,
			differences: groups.flatMap((g) => g.lines.filter((l) => l.changed).map((l) => ({ ...l, group: g.title })))
		};
	});
</script>

{#snippet options(pages: PageRow[])}
	{#each pages as p (p.page_id)}
		<option value={p.page_id}>{session.projectName(p.profile)}, {dateTime(p.created_at)} ({p.page_id.slice(0, 8)})</option>
	{/each}
{/snippet}

<section class="test" aria-labelledby="test-title">
	<h3 id="test-title">Uji pada satu foto</h3>
	{#if loaded && !pageId}
		<p>Belum ada halaman yang selesai dibaca. <a href={resolve('/unggah')}>Unggah satu foto</a> dulu untuk bisa menguji.</p>
	{:else if loaded}
		<div class="pick">
			<div class="field">
				<label for="test-page">Halaman</label>
				<select id="test-page" bind:value={pageId} disabled={busy}>
					{#if checked.length}<optgroup label="Sudah dicek validator">{@render options(checked)}</optgroup>{/if}
					{#if unchecked.length}<optgroup label="Belum dicek">{@render options(unchecked)}</optgroup>{/if}
				</select>
			</div>
			<button type="button" class="btn" disabled={busy} onclick={run}>{busy ? 'Sedang diuji...' : 'Uji pengaturan ini'}</button>
		</div>
		<p class="muted">Data halamannya tidak berubah. Pilih halaman yang sudah dicek supaya hasilnya dibandingkan dengan isian yang benar.</p>
	{/if}

	<div role="status">
		{#if busy}
			<p>{trial?.status === 'running' ? 'Worker sedang membaca foto.' : 'Menunggu worker mengambil uji ini.'}</p>
		{:else if result && detail}
			{#if usedSettings !== JSON.stringify(settings)}
				<p class="notice">Hasil ini memakai pengaturan sebelum perubahan terakhir di form.</p>
			{/if}
			<p>
				<strong>
					{count(result.score.same)} dari {count(result.score.total)} isian sama dengan {detail.reviewed ? 'data yang sudah dicek' : 'hasil baca sekarang'}.
				</strong>
				{#if result.before}Hasil baca sekarang: {count(result.before.same)} dari {count(result.before.total)}.{/if}
			</p>
			<p>
				Warna {GATES[result.gate]}, {count(result.issues.length)} hal perlu dicek, {seconds(result.latency)}.
				{#if detail.page.gate}Sekarang: {GATES[detail.page.gate]}{detail.page.latency_s ? `, ${seconds(detail.page.latency_s)}` : ''}.{/if}
			</p>
		{/if}
	</div>
	{#if error}<p class="error" role="alert">{error}</p>{/if}

	{#if result && detail}
		{#if result.differences.length}
			<div class="scroll">
				<table>
					<thead><tr><th>Isian yang berbeda</th><th>Hasil uji</th><th>{detail.reviewed ? 'Sudah dicek' : 'Hasil sekarang'}</th></tr></thead>
					<tbody>
						{#each result.differences as d, n (n)}
							<tr>
								<th scope="row">{d.group}: {d.label}</th>
								<td>{show(d.model) || 'kosong'}</td>
								<td>{show(d.reviewed) || 'kosong'}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
		{#if result.issues.length}
			<details>
				<summary>Hal yang perlu dicek pada hasil uji</summary>
				<ul>
					{#each result.issues as i, n (n)}<li>{i.path.startsWith('(') ? '' : `${i.path}: `}{i.message}</li>{/each}
				</ul>
			</details>
		{/if}
	{/if}
</section>

<style>
	.test {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 10px;
		padding-top: 18px;
		border-top: 1px solid var(--line);
	}
	h3 {
		margin: 0;
		font-size: 1rem;
	}
	.pick {
		display: flex;
		flex-wrap: wrap;
		align-items: end;
		gap: 10px;
	}
	.field {
		display: grid;
		gap: 4px;
		flex: 1 1 280px;
		min-width: 0;
		font-size: 0.9rem;
	}
	select {
		font-size: 1rem;
	}
	[role='status'] {
		display: grid;
		gap: 6px;
	}
	td,
	li {
		overflow-wrap: anywhere;
	}
</style>
