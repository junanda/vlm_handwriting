<script lang="ts">
	import { onDestroy } from 'svelte';
	import { api, type ApiError } from './api';
	import { compare, show } from './diff';
	import Icon from './Icon.svelte';
	import Tag from './Tag.svelte';
	import { count, GATES, seconds, sentence } from './text';
	import type { TypeError, TypeTrial } from './types';

	interface Props {
		/** Empty for a type that was never saved. */
		name?: string;
		/** What is in the form now, as JSON. */
		definition: string;
		valid: () => boolean;
		onrefused: (errors: TypeError[]) => void;
	}
	let { name, definition, valid, onrefused }: Props = $props();

	const EVERY_MS = 2000;
	const URL_TEST = '/v1/admin/document-types/test';

	let photo = $state.raw<File>();
	let picture = $state('');
	let trial = $state.raw<TypeTrial>();
	let used = $state('');
	let busy = $state(false);
	let error = $state('');
	let input = $state<HTMLInputElement>();
	let timer: ReturnType<typeof setTimeout>;
	let gone = false;
	onDestroy(() => {
		gone = true;
		clearTimeout(timer);
		URL.revokeObjectURL(picture);
	});

	function choose(file?: File) {
		if (!file) return;
		URL.revokeObjectURL(picture);
		photo = file;
		picture = URL.createObjectURL(file);
		trial = undefined;
		error = '';
	}

	async function run() {
		error = '';
		if (!photo) return input?.click();
		if (!valid()) return;
		busy = true;
		trial = undefined;
		used = definition;
		const form = new FormData();
		form.append('definition', definition);
		if (name) form.append('name', name);
		form.append('file', photo);
		try {
			await follow((await api<{ test_id: string }>(URL_TEST, form)).test_id);
		} catch (e) {
			failed(e);
		}
	}
	function failed(e: unknown) {
		const err = e as ApiError;
		busy = false;
		if (gone) return;
		if (err.errors) {
			error = 'Belum bisa diuji. Periksa isian yang ditandai merah.';
			onrefused(err.errors);
		} else error = sentence(err.message);
	}
	async function follow(id: string) {
		if (gone) return;
		trial = await api<TypeTrial>(`${URL_TEST}/${id}`);
		if (trial.status === 'queued' || trial.status === 'running') timer = setTimeout(() => follow(id).catch(failed), EVERY_MS);
		else {
			busy = false;
			if (trial.status === 'failed') error = `Uji gagal: ${trial.error}.`;
		}
	}

	const result = $derived.by(() => {
		if (!trial?.result) return;
		const { profile, result: r } = trial;
		const props = profile.output_schema.properties;
		const { groups, rest } = compare(
			Object.keys(props.header_context?.properties ?? {}),
			Object.keys(props.extracted_records.items.properties),
			r.data,
			null,
			r.issues,
			profile
		);
		const own = groups.map((g, i) => (i ? g : { ...g, lines: g.lines.filter((l) => l.place.startsWith('h.') || l.issues.length) }));
		const lines = own.flatMap((g) => g.lines);
		return {
			...r,
			groups: own.filter((g) => g.lines.length),
			rest,
			filled: lines.filter((l) => show(l.model)).length,
			total: lines.length,
			rows: r.data.extracted_records?.length ?? 0
		};
	});
</script>

<section class="card" aria-labelledby="trial-title">
	<h2 id="trial-title">Uji dengan satu foto</h2>
	<p class="muted">Dibaca dengan isian di atas tanpa menyimpannya. Foto dan hasilnya tidak masuk ke Data, dan dihapus setelah 7 hari.</p>
	<input
		class="visually-hidden"
		type="file"
		id="trial-photo"
		aria-label="Foto untuk diuji"
		accept="image/jpeg,image/png,image/heic,image/webp,.heic"
		tabindex="-1"
		bind:this={input}
		onchange={(e) => {
			choose(e.currentTarget.files?.[0]);
			e.currentTarget.value = ''; // the same file can be chosen again after it was changed
		}}
	/>
	<div class="actions-row">
		<button type="button" class="btn" disabled={busy} onclick={() => input?.click()}><Icon name="foto" />{photo ? 'Ganti foto' : 'Pilih foto'}</button>
		{#if photo}
			<button type="button" class="btn" disabled={busy} onclick={run}>{busy ? 'Sedang diuji...' : trial ? 'Uji lagi' : 'Uji'}</button>
			<span class="muted name">{photo.name}</span>
		{/if}
	</div>

	<div class="said" role="status">
		{#if busy}
			<p>{!trial ? 'Mengirim foto.' : trial.status === 'running' ? 'Worker sedang membaca foto.' : 'Menunggu worker mengambil uji ini.'}</p>
		{:else if result}
			{#if used !== definition}<p class="notice">Hasil ini dari isian sebelum perubahan terakhir. Uji lagi untuk melihat yang baru.</p>{/if}
			<p>
				<strong>{count(result.filled)} dari {count(result.total)} isian terbaca, {count(result.rows)} baris tabel.</strong>
				Dibaca dalam {seconds(result.latency_s)}.
			</p>
			<p>
				<Tag tone={result.gate} text="{GATES[result.gate]}: {result.issues.length ? `${count(result.issues.length)} hal perlu dicek` : 'tidak ada yang perlu dicek'}" />
			</p>
		{/if}
	</div>
	{#if error}<p class="error" role="alert">{error}</p>{/if}

	{#if result}
		{#if result.rest.length}
			<ul class="notice rest">
				{#each result.rest as i, n (n)}<li>{i.path.startsWith('(') ? '' : `${i.path}: `}{i.message}</li>{/each}
			</ul>
		{/if}
		<!-- Browsers other than Safari cannot show HEIC. -->
		<img src={picture} alt="Foto yang diuji" onerror={(e) => ((e.currentTarget as HTMLElement).hidden = true)} />
		<table>
			<thead><tr><th>Isian</th><th>Terbaca</th></tr></thead>
			{#each result.groups as g, n (n)}
				<tbody>
					<tr class="part"><th colspan="2" scope="rowgroup">{g.title}</th></tr>
					{#each g.lines as l (l.place)}
						<tr>
							<th scope="row">{l.label}</th>
							<td>
								{#if show(l.model)}{show(l.model, l.money)}{:else}<span class="muted">kosong</span>{/if}
								{#each l.issues as i, k (k)}<p class="error">{i.message}</p>{/each}
							</td>
						</tr>
					{/each}
				</tbody>
			{/each}
		</table>
	{/if}
</section>

<style>
	h2 + .muted {
		margin: 2px 0 14px;
	}
	.name {
		overflow-wrap: anywhere;
	}
	.said {
		display: grid;
		gap: 6px;
	}
	.said:has(p) {
		margin-top: 14px;
	}
	.error {
		margin-top: 8px;
	}
	.rest {
		margin: 12px 0 0;
		padding-left: 30px;
	}
	img {
		display: block;
		max-width: 100%;
		max-height: 420px;
		margin-top: 14px;
		border-radius: var(--r-control);
	}
	table {
		margin-top: 14px;
		table-layout: fixed;
	}
	:is(th, td) {
		vertical-align: top;
		overflow-wrap: anywhere;
	}
	tbody th {
		font-weight: 400;
		font-size: 0.9rem;
	}
	.part th {
		padding-top: 18px;
		font-weight: 700;
		color: var(--ink);
	}
	td .error {
		margin-top: 2px;
		font-size: 0.875rem;
	}
</style>
