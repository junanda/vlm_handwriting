<script lang="ts">
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { api } from './api';
	import Events from './Events.svelte';
	import { live } from './live.svelte';
	import { session } from './session.svelte';
	import { dayStart, LEVELS, query, shortName, STAGES } from './text';
	import type { PageEvent } from './types';

	const SIZE = 100;
	const FILTERS = ['tingkat', 'tahap', 'profile', 'halaman', 'dari', 'sampai'] as const;
	const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

	const f = $derived(Object.fromEntries(FILTERS.map((k) => [k, page.url.searchParams.get(k) ?? ''])));
	const filtered = $derived(FILTERS.some((k) => f[k]));

	let events = $state.raw<PageEvent[]>();
	let more = $state(false);
	let older = $state(false); // earlier entries were added: do not replace the list under the reader
	let busy = $state(false);
	let error = $state('');
	let pageError = $state('');
	let run = 0;

	async function load(before?: number) {
		const mine = ++run;
		busy = before !== undefined;
		try {
			const base = query({
				stage: f.tahap,
				profile: f.profile,
				page_id: f.halaman,
				since: f.dari && dayStart(f.dari),
				until: f.sampai && dayStart(f.sampai, 1),
				before_id: before,
				limit: SIZE
			});
			const level = { masalah: '&level=warning&level=error', error: '&level=error' }[f.tingkat] ?? '';
			const rows = await api<PageEvent[]>(`/v1/admin/logs?${base}${level}`);
			if (mine !== run) return;
			events = before ? [...(events ?? []), ...rows] : rows;
			older = before !== undefined;
			more = rows.length === SIZE;
			error = '';
		} catch (e) {
			if (mine === run) error = (e as Error).message;
		} finally {
			if (mine === run) busy = false;
		}
	}

	$effect(() => {
		void f;
		untrack(() => load());
	});
	$effect(() => {
		void live.loadedAt;
		untrack(() => {
			if (events && !older) load();
		});
	});

	function show(key: string, value: string) {
		const q = query({ ...f, [key]: value });
		goto(`${resolve('/proses')}${q ? `?${q}` : ''}`, { reset: false });
	}
	const change = (key: string) => (e: Event) => show(key, (e.currentTarget as HTMLInputElement | HTMLSelectElement).value);

	function changePage(e: Event) {
		const value = (e.currentTarget as HTMLInputElement).value.trim();
		pageError = value && !UUID.test(value) ? 'Tempel ID halaman lengkap, 36 karakter.' : '';
		if (!pageError) show('halaman', value.toLowerCase());
	}
</script>

<section class="card" aria-labelledby="log-title">
	<h2 id="log-title">Log</h2>
	<form class="filters" onsubmit={(e) => e.preventDefault()} aria-label="Saring log">
		<div class="field">
			<label for="f-tingkat">Tingkat</label>
			<select id="f-tingkat" value={f.tingkat} onchange={change('tingkat')}>
				<option value="">Semua</option>
				<option value="masalah">{LEVELS.warning} dan error</option>
				<option value="error">Hanya error</option>
			</select>
		</div>
		<div class="field">
			<label for="f-tahap">Tahap</label>
			<select id="f-tahap" value={f.tahap} onchange={change('tahap')}>
				<option value="">Semua</option>
				{#each Object.entries(STAGES) as [value, text] (value)}<option {value}>{text}</option>{/each}
			</select>
		</div>
		<div class="field">
			<label for="f-jenis-buku">Jenis dokumen</label>
			<select id="f-jenis-buku" value={f.profile} onchange={change('profile')}>
				<option value="">Semua</option>
				{#each session.me?.profiles ?? [] as p (p.name)}<option value={p.name}>{shortName(p.project_name)}</option>{/each}
			</select>
		</div>
		<div class="field">
			<label for="f-dari">Dari</label>
			<input id="f-dari" type="date" value={f.dari} max={f.sampai || undefined} onchange={change('dari')} />
		</div>
		<div class="field">
			<label for="f-sampai">Sampai</label>
			<input id="f-sampai" type="date" value={f.sampai} min={f.dari || undefined} onchange={change('sampai')} />
		</div>
		<div class="field">
			<label for="f-id-halaman">ID halaman</label>
			<input id="f-id-halaman" value={f.halaman} onchange={changePage} spellcheck="false" aria-describedby="page-error" aria-invalid={pageError ? 'true' : undefined} />
		</div>
	</form>
	<p id="page-error" class="error" role="alert">{pageError}</p>

	{#if error}<p class="notice bad" role="alert">{error}</p>{/if}
	{#if filtered}<p class="clear"><a href={resolve('/proses')}>Hapus saringan</a></p>{/if}
	{#if events?.length}
		<Events {events} pages />
		<div class="end">
			{#if more}<button class="btn" disabled={busy} onclick={() => load(events!.at(-1)!.id)}>{busy ? 'Memuat...' : 'Muat yang lebih lama'}</button>{/if}
			{#if older}<button class="link" onclick={() => load()}>Kembali ke yang terbaru</button>{/if}
		</div>
	{:else if events}
		<p class="muted">{filtered ? 'Tidak ada kejadian yang sesuai saringan.' : 'Belum ada kejadian. Log terisi saat halaman diunggah dan dibaca.'}</p>
	{:else if !error}
		<p class="muted">Memuat log...</p>
	{/if}
</section>

<style>
	.filters {
		margin: 14px 0;
	}
	.clear {
		margin: 12px 0;
	}
	.end {
		display: flex;
		gap: 16px;
		margin-top: 16px;
	}
</style>
