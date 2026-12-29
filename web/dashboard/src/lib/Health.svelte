<script lang="ts">
	import { resolve } from '$app/paths';
	import Icon from './Icon.svelte';
	import { live } from './live.svelte';
	import { system } from './system.svelte';
	import { count, duration, fileSize } from './text';

	/** brief: one line per part without details, for the Dashboard. */
	let { brief = false }: { brief?: boolean } = $props();

	const health = $derived(system.health);
	const error = $derived(system.error);

	type Row = { icon: string; name: string; state: 'ok' | 'bad' | 'unknown'; label: string; detail: string };
	const up = (ok: boolean) => ({ state: ok ? 'ok' : 'bad', label: ok ? 'Berjalan' : 'Tidak menjawab' }) as const;

	const rows = $derived.by((): Row[] => {
		if (!health) return [];
		const h = health;
		const online = h.workers.items.filter((w) => w.online);
		const lost = h.workers.items.filter((w) => !w.online);
		const waiting = live.overview?.waiting;
		const all: Row[] = [
			...h.model_servers.map((m) => ({
				icon: m.name === 'ocr' ? 'teks' : 'chip',
				name: m.name === 'ocr' ? 'Server model OCR' : 'Server model VLM',
				...up(m.ok),
				detail: m.url
			})),
			{
				icon: 'worker',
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
				icon: 'antre',
				name: 'Antrean (RabbitMQ)',
				...up(h.rabbitmq.ok),
				detail: h.rabbitmq.ok && waiting != null ? `${count(waiting)} pesan menunggu` : ''
			},
			{
				icon: 'lembar',
				name: 'Pembacaan',
				state: h.queue.ok ? 'ok' : 'bad',
				label: h.queue.ok ? 'Lancar' : 'Tidak bergerak',
				detail: h.queue.ok ? '' : `${count(h.queue.queued)} halaman menunggu, tidak ada yang dibaca selama ${duration(h.queue.idle_s ?? 0)}`
			},
			{ icon: 'database', name: 'Database (PostgreSQL)', ...up(h.postgres.ok), detail: '' },
			{
				icon: 'foto',
				name: 'Penyimpanan foto',
				state: h.disk.ok ? 'ok' : 'bad',
				label: h.disk.ok ? 'Cukup' : 'Hampir penuh',
				detail: `${fileSize(h.disk.free_bytes)} kosong (${count(h.disk.free_pct)}%)`
			},
			{
				icon: 'jam',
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

{#if brief}
	<section class="card status" aria-labelledby="health-title">
		<div class="card-head">
			<h2 id="health-title">Kondisi sistem</h2>
			<a class="more" href={resolve('/proses')}>Lihat rinciannya<Icon name="lanjut" /></a>
		</div>
		{#if health}
			<dl class={['tiles', { stale: !!error }]}>
				{#each rows as r (r.name)}
					<div>
						<span class="badge {r.state}"><Icon name={r.icon} /></span>
						<dt>{r.name.replace(/ \(.*/, '')}</dt>
						<dd class={r.state}>{r.label}</dd>
					</div>
				{/each}
			</dl>
		{:else}
			<p class="muted">{error || 'Memeriksa server model, worker, dan penyimpanan...'}</p>
		{/if}
	</section>
{:else}
	<section class="card" aria-labelledby="health-title">
		<h2 id="health-title">Kondisi sistem</h2>
		{#if error}<p class="notice bad" role="alert">{error}</p>{/if}
		{#if health}
			<dl class={['parts', { stale: !!error }]}>
				{#each rows as r (r.name)}
					<div>
						<dt><Icon name={r.icon} />{r.name}</dt>
						<dd><strong class={r.state}>{r.label}</strong><span class="muted">{r.detail}</span></dd>
					</div>
				{/each}
			</dl>
		{:else if !error}
			<p class="muted">Memeriksa server model, worker, dan penyimpanan...</p>
		{/if}
	</section>
{/if}

<style>
	.stale {
		opacity: 0.6;
	}
	.parts {
		margin-top: 10px;
	}
	.parts dt {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	:is(dd, strong).bad {
		color: var(--red);
	}
	:is(dd, strong).unknown {
		color: var(--yellow);
	}
</style>
