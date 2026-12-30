<script lang="ts">
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { api } from '#lib/api.ts';
	import { live } from '#lib/live.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { count, sentence } from '#lib/text.ts';
	import TypeEditor from '#lib/TypeEditor.svelte';
	import type { TypeView } from '#lib/types.ts';

	const admin = $derived(session.me?.role === 'admin');
	const name = $derived(page.params.name!);
	let view = $state.raw<TypeView>();
	let error = $state('');

	async function load() {
		const wanted = name;
		view = undefined;
		error = '';
		try {
			const v = await api<TypeView>(`/v1/admin/document-types/${encodeURIComponent(wanted)}`);
			if (wanted === name) view = v;
		} catch (e) {
			if (wanted === name) error = sentence((e as Error).message);
		}
	}
	$effect(() => {
		void name;
		if (admin) untrack(load);
	});
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}{view?.definition.title ?? 'Jenis dokumen'} - OCR-VLM System</title></svelte:head>

{#if !admin}
	<AdminOnly title="Jenis dokumen" intro="">{''}</AdminOnly>
{:else}
	<p><a class="more" href={resolve('/jenis-dokumen')}>Semua jenis dokumen</a></p>
	{#if error}
		<p class="notice bad" role="alert">{error}</p>
		<button class="btn" onclick={load}>Coba lagi</button>
	{:else if !view}
		<p class="muted">Memuat jenis dokumen...</p>
	{:else}
		<div class="page-head">
			<div>
				<h1>{view.definition.title}</h1>
				<p>
					Versi {view.latest}{view.active ? '' : ', diarsipkan'}. {view.pages
						? `${count(view.pages)} halaman yang sudah ada tetap memakai versi saat dibaca.`
						: 'Belum ada halaman yang memakainya.'}
				</p>
			</div>
		</div>
		<div class="board">
			{#key view}<TypeEditor {view} validators={view.reviewers.map((r) => r.username)} types={[]} onreload={load} />{/key}
		</div>
	{/if}
{/if}
