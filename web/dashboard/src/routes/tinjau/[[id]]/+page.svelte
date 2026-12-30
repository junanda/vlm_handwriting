<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { beforeNavigate, goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { api, type ApiError } from '#lib/api.ts';
	import Check from '#lib/Check.svelte';
	import { kept } from '#lib/draft.svelte.ts';
	import { live } from '#lib/live.svelte.ts';
	import Mark from '#lib/Mark.svelte';
	import Nothing from '#lib/Nothing.svelte';
	import { notify } from '#lib/notify.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { count, dateTime, GATES, query, reviewLabel, shortName } from '#lib/text.ts';
	import type { Gate, PageDetail, QueueItem } from '#lib/types.ts';

	const STEP = 50;
	const MOST = 200; // the server gives no more at once

	const id = $derived(page.params.id);
	const profiles = $derived(session.me?.profiles ?? []);
	let tab = $state<'todo' | 'done'>('todo');
	let gate = $state('');
	let profile = $state('');
	let limit = $state(STEP);

	let items = $state.raw<QueueItem[]>();
	let waiting = $state(0);
	let queueError = $state('');
	let detail = $state.raw<PageDetail>();
	let error = $state('');
	let said = $state(''); // what just happened to the previous page

	let queueRun = 0;
	async function loadQueue() {
		const mine = ++queueRun;
		try {
			const q = await api<{ items: QueueItem[]; todo: Record<Gate, number> }>(`/v1/review/pages?${query({ queue: tab, gate, profile, limit })}`);
			if (mine !== queueRun) return;
			items = q.items;
			waiting = q.todo.red + q.todo.yellow + q.todo.green;
			queueError = '';
		} catch (e) {
			if (mine === queueRun) queueError = (e as Error).message;
		}
	}
	$effect(() => {
		void [tab, gate, profile, limit];
		untrack(loadQueue);
	});

	onMount(() => {
		notify.close(); // the queue shows what the message was about
		let timer: ReturnType<typeof setTimeout> | undefined;
		const soon = () => {
			timer ??= setTimeout(() => {
				timer = undefined;
				loadQueue();
			}, 1000);
		};
		const stop = live.listen({ change: soon, ready: soon });
		return () => {
			stop();
			clearTimeout(timer);
		};
	});

	let pageRun = 0;
	async function loadPage() {
		const mine = ++pageRun;
		error = '';
		detail = undefined;
		if (!id) return;
		try {
			const d = await api<PageDetail>(`/v1/review/pages/${id}`);
			if (mine === pageRun) detail = d;
		} catch (e) {
			if (mine === pageRun)
				error = (e as ApiError).status === 404 ? 'Halaman ini tidak ada, atau bukan dari jenis dokumen Anda.' : (e as Error).message;
		}
	}
	$effect(() => {
		void id;
		untrack(loadPage);
	});

	const open = (next?: QueueItem) => goto(next ? resolve('/tinjau/[[id]]', { id: next.page_id }) : resolve('/tinjau/[[id]]', {}));
	/** The page after this one, or the first when this was the last. */
	function following(): QueueItem | undefined {
		const all = items ?? [];
		const i = all.findIndex((x) => x.page_id === id);
		return all[i + 1] ?? all.find((x) => x.page_id !== id);
	}

	async function decided(decision: 'approve' | 'rephoto') {
		const next = tab === 'todo' ? following() : undefined;
		if (tab === 'todo') items = items?.filter((x) => x.page_id !== id);
		await loadQueue();
		if (tab === 'todo') await open(next);
		else await loadPage();
		said = decision === 'approve' ? 'Disetujui.' : 'Permintaan foto ulang terkirim.';
	}

	beforeNavigate((nav) => {
		said = '';
		if (!kept.draft?.dirty || nav.to?.url.pathname === page.url.pathname) return;
		if (nav.willUnload) nav.cancel(); // the browser asks
		else if (confirm('Perubahan di halaman ini belum disimpan. Tinggalkan?')) kept.clear();
		else nav.cancel();
	});

	const GATE_NAMES = { ...GATES, green: 'Sampel hijau' };
	const summary = (p: QueueItem) =>
		p.review_status
			? `${reviewLabel(p.review_status)} oleh ${p.reviewed_by}`
			: (p.status === 'failed' ? 'Gagal dibaca' : GATE_NAMES[p.gate ?? 'red']) +
				(p.n_issues ? `, ${count(p.n_issues)} catatan` : '') +
				(p.priority === 'high' ? ', prioritas' : '');
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Tinjau - OCR-VLM System</title></svelte:head>

<div class="page-head">
	<div>
		<h1>Tinjau</h1>
		<p role="status">
			{said}
			{#if items}{waiting ? `${count(waiting)} halaman menunggu dicek.` : 'Semua halaman sudah dicek.'}{/if}
		</p>
	</div>
</div>

<div class="board">
	<div class={['review', { open: id }]}>
		<section class="card queue" aria-label="Antrean">
			<div class="seg" role="group" aria-label="Pilih antrean">
				<button aria-pressed={tab === 'todo'} onclick={() => ((tab = 'todo'), (limit = STEP))}>Belum<span class="visually-hidden"> dicek</span></button>
				<button aria-pressed={tab === 'done'} onclick={() => ((tab = 'done'), (limit = STEP))}>Sudah<span class="visually-hidden"> dicek</span></button>
			</div>
			<div class="narrow">
				<div class="field">
					<label for="q-gate">Hasil</label>
					<select id="q-gate" bind:value={gate}>
						<option value="">Semua</option>
						<option value="red">Merah</option>
						<option value="yellow">Kuning</option>
						<option value="green">Sampel hijau</option>
					</select>
				</div>
				{#if profiles.length > 1}
					<div class="field">
						<label for="q-profile">Jenis dokumen</label>
						<select id="q-profile" bind:value={profile}>
							<option value="">Semua</option>
							{#each profiles as p (p.name)}<option value={p.name}>{shortName(p.project_name)}</option>{/each}
						</select>
					</div>
				{/if}
			</div>
			<div class="links list">
				{#if queueError}<p class="error" role="alert">{queueError} <button class="link" onclick={loadQueue}>Coba lagi</button></p>{/if}
				<ul>
					{#each items ?? [] as p (p.page_id)}
						<li>
							<a href={resolve('/tinjau/[[id]]', { id: p.page_id })} aria-current={p.page_id === id ? 'true' : undefined}>
								<Mark tone={p.gate ?? 'red'} />
								<span>
									{session.projectName(p.profile)}
									<span class="muted">{summary(p)}</span>
									<span class="muted num">{dateTime(p.reviewed_at ?? p.created_at)}</span>
								</span>
							</a>
						</li>
					{/each}
				</ul>
				{#if items && !items.length}
					<p class="muted none">
						{gate || profile
							? 'Tidak ada halaman yang sesuai pilihan ini.'
							: tab === 'todo'
								? 'Tidak ada halaman yang menunggu dicek.'
								: 'Belum ada halaman yang dicek.'}
					</p>
				{:else if !items && !queueError}
					<p class="muted none">Memuat antrean...</p>
				{/if}
				{#if items && items.length >= limit && limit < MOST}
					<button class="btn" onclick={() => (limit = Math.min(MOST, limit + STEP))}>Tampilkan lebih banyak</button>
				{/if}
			</div>
		</section>

		{#if detail}
			{#key detail}
				<Check {detail} ondecided={decided} onskip={() => open(following())} onreload={() => (kept.clear(), loadPage())} />
			{/key}
		{:else if error}
			<section class="card wait" aria-label="Halaman">
				<p class="error" role="alert">{error}</p>
				<p><a href={resolve('/tinjau/[[id]]', {})}>Kembali ke antrean</a></p>
			</section>
		{:else if id}
			<section class="card wait" aria-label="Halaman"><p class="muted">Memuat halaman...</p></section>
		{:else}
			<section class="card wait" aria-label="Halaman">
				{#if tab === 'todo' && items?.length}
					<Nothing icon="tinjau" title="Siap mengecek?" text="Pilih halaman di antrean, atau mulai dari yang teratas. Fotonya tampil di samping isian yang perlu dicocokkan.">
						<button class="btn primary" onclick={() => open(items?.[0])}>Mulai dari yang teratas</button>
					</Nothing>
				{:else if tab === 'todo' && items && !waiting}
					<Nothing icon="selesai" title="Semua sudah dicek" text="Halaman baru yang perlu dicek muncul di antrean dengan sendirinya." />
				{:else}
					<Nothing icon="lembar" title="Belum ada halaman yang dibuka" text="Pilih halaman di antrean untuk melihat foto dan isiannya." />
				{/if}
			</section>
		{/if}
	</div>
</div>

<style>
	.narrow {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr));
		gap: 10px;
	}
	.list {
		align-content: start;
		margin: 0 -8px;
	}
	ul {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.list a > :last-child {
		margin-left: 0;
		text-align: left;
	}
	.none {
		padding: 8px;
	}
	.list .btn {
		margin: 10px 8px;
	}
</style>
