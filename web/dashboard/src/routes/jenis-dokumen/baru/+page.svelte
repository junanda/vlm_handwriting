<script lang="ts">
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { api } from '#lib/api.ts';
	import { live } from '#lib/live.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import TypeEditor from '#lib/TypeEditor.svelte';
	import type { TypeRow } from '#lib/types.ts';

	const admin = $derived(session.me?.role === 'admin');
	let ready = $state.raw<{ validators: string[]; types: TypeRow[] }>();
	let error = $state('');

	async function load() {
		error = '';
		try {
			const [validators, types] = await Promise.all([api<string[]>('/v1/admin/validators'), api<TypeRow[]>('/v1/admin/document-types')]);
			ready = { validators, types };
		} catch (e) {
			error = (e as Error).message;
		}
	}
	onMount(() => {
		if (admin) load();
	});
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Jenis dokumen baru - OCR-VLM System</title></svelte:head>

{#if !admin}
	<AdminOnly title="Jenis dokumen" intro="">{''}</AdminOnly>
{:else}
	<p><a class="more" href={resolve('/jenis-dokumen')}>Semua jenis dokumen</a></p>
	<div class="page-head">
		<div>
			<h1>Jenis dokumen baru</h1>
			<p>Tentukan data yang diambil, uji dengan satu foto, lalu simpan.</p>
		</div>
	</div>
	{#if error}
		<p class="notice bad" role="alert">{error}</p>
		<button class="btn" onclick={load}>Coba lagi</button>
	{:else if ready}
		<div class="board"><TypeEditor {...ready} onreload={load} /></div>
	{:else}
		<p class="muted">Memuat formulir...</p>
	{/if}
{/if}
