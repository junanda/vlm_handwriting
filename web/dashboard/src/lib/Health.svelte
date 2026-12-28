<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from './api';
	import { live } from './live.svelte';
	import { count, duration, fileSize } from './text';
	import type { Health } from './types';

	const EVERY_MS = 30_000;
	let health = $state.raw<Health>();
	let error = $state('');

	async function load() {
		if (document.hidden) return;
		try {
			health = await api<Health>('/v1/admin/health');
			error = '';
		} catch (e) {
			error = (e as Error).message;
		}
	}

	onMount(() => {
		load();
		const timer = setInterval(load, EVERY_MS);
		document.addEventListener('visibilitychange', load);
		return () => {
			clearInterval(timer);
			document.removeEventListener('visibilitychange', load);
		};
	});

	type Row = { name: string; state: 'ok' | 'bad' | 'unknown'; label: string; detail: string };
	const up = (ok: boolean) => ({ state: ok ? 'ok' : 'bad', label: ok ? 'Berjalan' : 'Tidak menjawab' }) as const;

	const rows = $derived.by((): Row[] => {
		if (!health) return [];
		const h = health;
		const online = h.workers.items.filter((w) => w.online);
		const lost = h.workers.items.filter((w) => !w.online);
		const waiting = live.overview?.waiting;
		const all: Row[] = [
			...h.model_servers.map((m) => ({
				name: m.name === 'ocr' ? 'Server model OCR' : 'Server model VLM',
				...up(m.ok),
				detail: m.url
			})),
			{
				name: 'Worker',
				state: h.workers.ok ? 'ok' : 'bad',
				label: h.workers.ok ? `${online.length} berjalan` : 'Tidak ada yang berjalan',
				detail: [
					h.workers.ok ? '' : 'Halaman baru tidak akan dibaca sampai worker dijalankan.',
					...online.map((w) => w.worker_id),
					...lost.map((w) => `${w.worker_id} terakhir terlihat ${duration(w.seen_s_ago)} lalu`)
				]
					.filter(Boolean)
					.join(' · ')
			},
			{
				name: 'Antrean (RabbitMQ)',
				...up(h.rabbitmq.ok),
				detail: h.rabbitmq.ok && waiting != null ? `${count(waiting)} pesan menunggu` : ''
			},
			{ name: 'Database (PostgreSQL)', ...up(h.postgres.ok), detail: '' },
			{
				name: 'Penyimpanan foto',
				state: h.disk.ok ? 'ok' : 'bad',
				label: h.disk.ok ? 'Cukup' : 'Hampir penuh',
				detail: `${fileSize(h.disk.free_bytes)} kosong (${count(h.disk.free_pct)}%)`
			},
			{
				name: 'Jam server',
				state: h.clock.synced === null ? 'unknown' : h.clock.synced ? 'ok' : 'bad',
				label: h.clock.synced === null ? 'Tidak diketahui' : h.clock.synced ? 'Tersinkron' : 'Belum tersinkron',
				detail: h.clock.detail
			}
		];
		const order = { bad: 0, unknown: 1, ok: 2 };
		return all.sort((a, b) => order[a.state] - order[b.state]);
	});
</script>

<section aria-labelledby="health-title">
	<h2 id="health-title">Kesehatan sistem</h2>
	{#if error}<p class="notice bad" role="alert">{error}</p>{/if}
	{#if health}
		<dl class={{ stale: !!error }}>
			{#each rows as r (r.name)}
				<div>
					<dt>{r.name}</dt>
					<dd><strong class={r.state}>{r.label}</strong> <span class="muted">{r.detail}</span></dd>
				</div>
			{/each}
		</dl>
	{:else if !error}
		<p class="muted">Memeriksa server model, worker, dan penyimpanan...</p>
	{/if}
</section>

<style>
	dl {
		margin: 0;
	}
	.stale {
		opacity: 0.6;
	}
	dl div {
		display: grid;
		grid-template-columns: 200px 1fr;
		gap: 2px 16px;
		padding: 8px 0;
		border-top: 1px solid var(--line);
	}
	dd {
		margin: 0;
		overflow-wrap: anywhere;
	}
	strong {
		margin-right: 8px;
	}
	.ok {
		color: var(--green);
	}
	.bad {
		color: var(--red);
	}
	.unknown {
		color: var(--yellow);
	}
	@media (max-width: 600px) {
		dl div {
			grid-template-columns: 1fr;
		}
	}
</style>
