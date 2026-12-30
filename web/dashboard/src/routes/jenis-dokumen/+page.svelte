<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { api } from '#lib/api.ts';
	import Icon from '#lib/Icon.svelte';
	import { live } from '#lib/live.svelte.ts';
	import { saved } from '#lib/saved.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { count } from '#lib/text.ts';
	import type { TypeRow } from '#lib/types.ts';

	const admin = $derived(session.me?.role === 'admin');
	let types = $state.raw<TypeRow[]>();
	let error = $state('');

	async function load() {
		error = '';
		try {
			const all = await api<TypeRow[]>('/v1/admin/document-types');
			types = all.toSorted((a, b) => Number(b.active) - Number(a.active) || a.title.localeCompare(b.title, 'id'));
		} catch (e) {
			error = (e as Error).message;
		}
	}
	onMount(() => {
		if (admin) load();
	});
	onDestroy(() => {
		saved.text = saved.problem = '';
	});

	const LINES = [62, 44, 52, 36, 48];
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Jenis dokumen - OCR-VLM System</title></svelte:head>

{#if !admin}
	<AdminOnly title="Jenis dokumen" intro="">{''}</AdminOnly>
{:else}
	<div class="page-head">
		<div>
			<h1>Jenis dokumen</h1>
			<p>Dokumen yang bisa dibaca sistem, dan data yang diambil dari masing-masing.</p>
		</div>
		<div class="actions"><a class="btn primary" href={resolve('/jenis-dokumen/baru')}><Icon name="tambah" />Tambah jenis dokumen</a></div>
	</div>
	<div class="said" role="status">
		{#if saved.text}<p class="notice good">{saved.text}</p>{/if}
		{#if saved.problem}<p class="notice bad">{saved.problem}</p>{/if}
	</div>
	{#if error}
		<p class="notice bad" role="alert">{error}</p>
		<button class="btn" onclick={load}>Coba lagi</button>
	{:else if !types}
		<p class="muted">Memuat jenis dokumen...</p>
	{:else}
		<div class="types">
			{#each types as t (t.name)}
				<section class={['card', 'type', { off: !t.active }]} aria-labelledby="t-{t.name}">
					<div class="mini" aria-hidden="true">
						<div>
							{#each LINES.slice(0, t.head) as width (width)}<i style:width="{width}%"></i>{/each}
							{#if t.rows}
								{#each [0, 1, 2, 3] as r (r)}
									<div class="cols">{#each { length: t.rows }, c (c)}<i></i>{/each}</div>
								{/each}
							{/if}
						</div>
					</div>
					<div>
						<h2 id="t-{t.name}">{t.title}</h2>
						<p class="muted">{t.head} isian kepala, {t.rows} kolom tabel</p>
						<p class="muted num">{count(t.pages)} halaman, versi {t.version}</p>
						{#if !t.active}<p class="muted"><strong>Diarsipkan.</strong> Tidak muncul di Unggah.</p>{/if}
					</div>
					<a class="btn" href={resolve('/jenis-dokumen/ubah/[name]', { name: t.name })}>Ubah<span class="visually-hidden"> {t.title}</span></a>
				</section>
			{/each}
		</div>
	{/if}
{/if}

<style>
	.said {
		display: grid;
		gap: 8px;
	}
	.said:has(p) {
		margin-bottom: 20px;
	}
	.types {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr));
		gap: var(--gap);
	}
	.type {
		display: flex;
		flex-direction: column;
		gap: 14px;
	}
	.type h2 {
		overflow-wrap: anywhere;
	}
	.type .btn {
		align-self: start;
		margin-top: auto;
	}
	.off .mini {
		opacity: 0.45;
	}
	/* A sheet with as many lines and columns as the type has. */
	.mini {
		height: 132px;
		padding: 14px 16px 0;
		overflow: hidden;
		background: #dfe5f0;
		border-radius: var(--r-control);
	}
	.mini > div {
		display: grid;
		align-content: start;
		gap: 5px;
		height: 130px;
		padding: 12px;
		background: #fffefa;
		clip-path: polygon(0 0, calc(100% - 16px) 0, 100% 16px, 100% 100%, 0 100%);
	}
	.mini i {
		display: block;
		height: 5px;
		background: var(--accent);
		border-radius: 3px;
	}
	.cols {
		display: flex;
		gap: 4px;
		margin-top: 5px;
	}
	.cols i {
		flex: 1;
		background: #b9c8ee;
	}
	.cols:first-of-type i {
		background: var(--ink);
	}
	@media (max-width: 767px) {
		.page-head {
			flex-wrap: wrap;
		}
		.page-head .actions .btn:not(.square) {
			display: inline-flex; /* no tab at the bottom leads there */
		}
	}
</style>
