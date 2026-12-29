<script lang="ts">
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { api } from './api';
	import Icon from './Icon.svelte';
	import { live } from './live.svelte';
	import Mark from './Mark.svelte';
	import { session } from './session.svelte';
	import { clock, dateTime, pageLabel } from './text';
	import type { PageRow } from './types';

	let pages = $state.raw<PageRow[]>();
	let error = $state('');

	async function load() {
		try {
			pages = (await api<{ items: PageRow[] }>('/v1/admin/pages?limit=4')).items;
			error = '';
		} catch (e) {
			error = (e as Error).message;
		}
	}
	$effect(() => {
		if (live.loadedAt) untrack(load);
	});

	const when = (iso: string) => (new Date(iso).toDateString() === new Date().toDateString() ? clock(new Date(iso)) : dateTime(iso));
</script>

<section class="card side-by-side w4" aria-labelledby="new-title">
	<div class="card-head"><h2 id="new-title">Baru masuk</h2><a class="more" href={resolve('/data')}>Lihat semua<Icon name="lanjut" /></a></div>
	{#if pages?.length}
		<ul class="links">
			{#each pages as p (p.page_id)}
				{const label = $derived(pageLabel(p))}
				<li>
					<a href={resolve('/data/[id]', { id: p.page_id })}>
						<Mark tone={label.tone} />
						<span>{session.projectName(p.profile)}<span class="muted">{label.text}</span></span>
						<span class="muted num">{when(p.created_at)}</span>
					</a>
				</li>
			{/each}
		</ul>
	{:else if error}
		<p class="error" role="alert">{error}</p>
	{:else}
		<p class="muted">{pages ? 'Belum ada halaman.' : 'Memuat...'}</p>
	{/if}
</section>
