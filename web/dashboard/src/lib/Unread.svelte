<script lang="ts">
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { api } from './api';
	import Icon from './Icon.svelte';
	import { live } from './live.svelte';
	import { session } from './session.svelte';
	import { count, dateTime, sentence } from './text';
	import type { UnreadPage } from './types';

	const SHOWN = 5;

	let unread = $state.raw<{ items: UnreadPage[]; total: number }>();
	let busy = $state(false);
	let said = $state('');
	let error = $state('');
	let run = 0;

	async function load() {
		const mine = ++run;
		try {
			const result = await api<{ items: UnreadPage[]; total: number }>(`/v1/admin/unread?limit=${SHOWN}`);
			if (mine === run) unread = result;
		} catch (e) {
			if (mine === run && !unread) error = sentence((e as Error).message);
		}
	}

	$effect(() => {
		void live.loadedAt; // moves when pages change
		untrack(load);
	});

	async function again() {
		busy = true;
		said = error = '';
		try {
			const r = await api<{ queued: number; remaining: number }>('/v1/admin/pages/requeue', {});
			said = `${count(r.queued)} halaman masuk antrean lagi.${r.remaining ? ` ${count(r.remaining)} lainnya belum; tekan sekali lagi.` : ''}`;
		} catch (e) {
			error = sentence((e as Error).message);
		} finally {
			busy = false;
			load();
		}
	}
</script>

{#if unread?.total || said || error}
	<section class="card" aria-labelledby="unread-title">
		<div class="top">
			<div>
				<h2 id="unread-title">Gagal dibaca</h2>
				{#if unread?.total}
					<p class="muted">{count(unread.total)} halaman berhenti tanpa hasil. Perbaiki penyebabnya dulu, lalu antrekan ulang.</p>
				{/if}
			</div>
			{#if unread?.total}
				<button class="btn" disabled={busy} onclick={again}>
					<Icon name="putar" />{busy ? 'Mengantrekan...' : unread.total > 1 ? 'Antrekan ulang semua' : 'Antrekan ulang'}
				</button>
			{/if}
		</div>
		<p class="said" role="status">{said}</p>
		{#if error}<p class="notice bad" role="alert">{error}</p>{/if}
		{#if unread?.items.length}
			<ul>
				{#each unread.items as p (p.page_id)}
					<li>
						<span>
							{session.projectName(p.profile)}
							<a class="num" href={resolve('/data/[id]', { id: p.page_id })} aria-label="Buka halaman {p.page_id.slice(0, 8)}">{p.page_id.slice(0, 8)}</a>
						</span>
						<span class="muted num when">{dateTime(p.finished_at)}</span>
						<span class="why">{p.error ? sentence(p.error) : 'Penyebabnya tidak tercatat'}</span>
					</li>
				{/each}
			</ul>
			{#if unread.total > unread.items.length}
				<p class="muted">Dan {count(unread.total - unread.items.length)} halaman lagi yang lebih lama.</p>
			{/if}
		{/if}
	</section>
{/if}

<style>
	.top {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 12px 24px;
	}
	.top > div {
		flex: 1 1 280px;
	}
	.top p {
		margin-top: 4px;
	}
	.said:not(:empty) {
		margin-top: 12px;
	}
	.notice {
		margin-top: 12px;
	}
	ul {
		margin: 12px 0 0;
		padding: 0;
		list-style: none;
	}
	li {
		display: grid;
		grid-template-columns: 1fr auto;
		gap: 2px 16px;
		padding: 12px 0;
		border-top: 1px solid var(--line);
	}
	.why {
		grid-column: 1 / -1;
		color: var(--muted);
		overflow-wrap: anywhere;
	}
</style>
