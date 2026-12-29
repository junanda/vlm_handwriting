<script lang="ts">
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import Nothing from './Nothing.svelte';
	import { live } from './live.svelte';
	import { session } from './session.svelte';
	import { count, dayClock, duration, STAGES } from './text';

	const EVERY_MS = 4000; // the stream does not report the steps of a page

	let now = $state(Date.now());
	onMount(() => {
		const tick = setInterval(() => (now = Date.now()), 1000);
		const follow = setInterval(() => {
			if (!document.hidden && live.overview?.processing.length) live.refresh();
		}, EVERY_MS);
		return () => {
			clearInterval(tick);
			clearInterval(follow);
		};
	});

	const o = $derived(live.overview);
	const queued = $derived(o?.pages.queued ?? 0);
	const sinceLoad = $derived(live.loadedAt ? Math.max(0, (now - live.loadedAt.getTime()) / 1000) : 0);

	/** Steps finished. When OCR fails the page is read straight from the photo, which takes the place of `map`. */
	const done = (steps: string[], stage: string | null) => {
		const i = steps.indexOf(stage === 'read' && !steps.includes('read') ? 'map' : (stage ?? ''));
		return i + 1;
	};
</script>

<section class="card w6" aria-labelledby="reading-title">
	<h2 id="reading-title">Sedang dibaca</h2>
	{#each o?.processing ?? [] as p (p.page_id)}
		{const finished = $derived(done(p.steps, p.stage))}
		<div class="page">
			<p class="title">
				<span>
					{session.projectName(p.profile)}
					<a class="num" href={resolve('/data/[id]', { id: p.page_id })}>{p.page_id.slice(0, 8)}</a>
				</span>
				<span class="muted num">{duration(p.running_s + sinceLoad)}{p.attempts > 1 ? `, percobaan ke-${p.attempts}` : ''}</span>
			</p>
			<ol class="track" style:grid-template-columns="repeat({p.steps.length + 1}, minmax(0, 1fr))">
				<li class="past">Diterima</li>
				{#each p.steps as step, i (step)}
					<li class={{ past: i < finished, here: i === finished }} aria-current={i === finished ? 'step' : undefined}>{STAGES[step]}</li>
				{/each}
			</ol>
		</div>
	{:else}
		{#if o}
			<Nothing
				icon={queued ? 'jam' : 'selesai'}
				title={queued ? `${count(queued)} dokumen menunggu giliran` : 'Tidak ada dokumen yang diproses saat ini'}
				text={queued
					? 'Begitu mulai dibaca, tahapnya tampil di sini.'
					: 'Semua yang masuk sudah selesai dibaca. Foto berikutnya langsung tampil di sini, lengkap dengan tahapnya.'}
			/>
		{:else}
			<p class="muted">{live.error || 'Memuat...'}</p>
		{/if}
	{/each}
	<p class="muted next">
		{#if o?.processing.length}
			{queued ? `${count(queued)} halaman berikutnya menunggu giliran.` : 'Tidak ada halaman lain yang menunggu.'}
		{/if}
		{#if o?.schedule_window}
			Jadwal proses {o.schedule_window}{#if !o.processing_now_allowed && o.next_window_start}, mulai lagi {dayClock(o.next_window_start)}{/if}.
		{/if}
	</p>
</section>

<style>
	.page {
		margin-top: 14px;
	}
	.title {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		gap: 2px 14px;
		margin-bottom: 10px;
	}
	.next {
		margin-top: 16px;
	}
</style>
