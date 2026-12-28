<script lang="ts">
	import { onMount } from 'svelte';
	import Health from '#lib/Health.svelte';
	import { live } from '#lib/live.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { count, dayClock, duration } from '#lib/text.ts';

	let now = $state(Date.now());
	onMount(() => {
		const timer = setInterval(() => (now = Date.now()), 1000);
		return () => clearInterval(timer);
	});

	const o = $derived(live.overview);
	const sinceLoad = $derived(live.loadedAt ? Math.max(0, (now - live.loadedAt.getTime()) / 1000) : 0);
	const queued = $derived(o?.pages.queued ?? 0);
	const finished = $derived((o?.pages.done ?? 0) + (o?.pages.failed ?? 0));
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Ringkasan - Dashboard OCR</title></svelte:head>

<h1>Ringkasan</h1>

{#if live.error}
	<p class="notice bad" role="alert">{live.error}</p>
{/if}

{#if !o}
	{#if !live.error}<p class="muted">Menghitung halaman...</p>{/if}
{:else}
	<section class="todo" aria-labelledby="todo-title">
		<div>
			<h2 id="todo-title">Perlu dicek</h2>
			<p class="big num" data-testid="todo">{count(live.todo)}</p>
		</div>
		{#if live.todo}
			<ul>
				<li class="red"><b class="num">{count(o.todo.red)}</b> merah: hasil melanggar aturan atau gagal dibaca</li>
				<li class="yellow"><b class="num">{count(o.todo.yellow)}</b> kuning: ada isian yang diragukan</li>
				<li class="green"><b class="num">{count(o.todo.green)}</b> hijau: sampel untuk memeriksa mutu</li>
			</ul>
			<a class="btn primary" href="/review/" data-sveltekit-reload>Mulai mengecek</a>
		{:else}
			<p>Tidak ada halaman yang menunggu dicek.</p>
		{/if}
	</section>

	<section aria-labelledby="now-title">
		<h2 id="now-title">Sedang dibaca</h2>
		{#if o.processing.length}
			<table>
				<thead><tr><th>Jenis buku</th><th>Halaman</th><th>Sudah berjalan</th><th>Percobaan</th></tr></thead>
				<tbody>
					{#each o.processing as p (p.page_id)}
						<tr>
							<td>{session.projectName(p.profile)}</td>
							<td class="num" title={p.page_id}>{p.page_id.slice(0, 8)}</td>
							<td class="num">{duration(p.running_s + sinceLoad)}</td>
							<td class="num">ke-{p.attempts}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		{:else}
			<p class="muted">Tidak ada halaman yang sedang dibaca.</p>
		{/if}
		<p class="queue">
			{queued ? `${count(queued)} halaman menunggu giliran.` : 'Tidak ada halaman yang menunggu giliran.'}
			{#if o.schedule_window}
				Jadwal proses {o.schedule_window}{#if !o.processing_now_allowed && o.next_window_start}, mulai lagi {dayClock(
						o.next_window_start
					)}{/if}.
			{/if}
		</p>
	</section>

	<section aria-labelledby="all-title">
		<h2 id="all-title">Semua halaman</h2>
		{#if finished + queued + o.processing.length === 0}
			<p class="muted">Belum ada halaman. Foto dari PWA petugas atau menu Unggah akan dihitung di sini.</p>
		{:else}
			<dl>
				<div><dt>Selesai dibaca</dt><dd class="num">{count(o.pages.done)}</dd></div>
				<div class="sub"><dt>Hijau</dt><dd class="num">{count(o.gates.green)}</dd></div>
				<div class="sub"><dt>Kuning</dt><dd class="num">{count(o.gates.yellow)}</dd></div>
				<div class="sub"><dt>Merah, termasuk yang gagal</dt><dd class="num">{count(o.gates.red)}</dd></div>
				<div><dt>Gagal dibaca</dt><dd class="num">{count(o.pages.failed)}</dd></div>
				<div><dt>Sedang dibaca</dt><dd class="num">{count(o.pages.processing)}</dd></div>
				<div><dt>Menunggu giliran</dt><dd class="num">{count(queued)}</dd></div>
			</dl>
		{/if}
	</section>
{/if}

{#if session.me?.role === 'admin'}
	<Health />
{/if}

<style>
	h1 {
		margin-bottom: 20px;
	}
	.notice {
		margin-bottom: 16px;
	}
	:global(main > section) {
		margin-top: 36px;
	}
	.todo {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 16px 40px;
		margin-top: 0;
		padding: 20px 24px;
		background: var(--card);
		border: 1px solid var(--line);
		border-radius: 8px;
	}
	.todo h2 {
		margin: 0;
	}
	.big {
		font-size: 3.25rem;
		font-weight: 700;
		line-height: 1.05;
	}
	.todo ul {
		flex: 1 1 320px;
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		gap: 4px;
	}
	.red b {
		color: var(--red);
	}
	.yellow b {
		color: var(--yellow);
	}
	.green b {
		color: var(--green);
	}
	table {
		width: 100%;
		border-collapse: collapse;
	}
	th,
	td {
		text-align: left;
		padding: 8px 12px 8px 0;
		border-bottom: 1px solid var(--line);
	}
	th {
		font-size: 0.85rem;
		color: var(--muted);
	}
	.queue {
		margin-top: 10px;
	}
	dl {
		max-width: 420px;
		margin: 0;
	}
	dl div {
		display: flex;
		justify-content: space-between;
		padding: 6px 0;
		border-top: 1px solid var(--line);
	}
	dl .sub {
		padding-left: 20px;
		border-top: 0;
		color: var(--muted);
	}
	dd {
		margin: 0;
		font-weight: 600;
	}
</style>
