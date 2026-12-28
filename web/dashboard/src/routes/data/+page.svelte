<script lang="ts">
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { api } from '#lib/api.ts';
	import { live } from '#lib/live.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import Tag from '#lib/Tag.svelte';
	import { count, dateTime, dayStart, pageLabel, query, reviewLabel, shortName } from '#lib/text.ts';
	import type { PageRow } from '#lib/types.ts';

	const SIZE = 50;
	const FILTERS = ['profile', 'status', 'gate', 'review', 'dari', 'sampai'] as const;

	// The filters live in the address, so Back and a copied link show the same list.
	const f = $derived(Object.fromEntries(FILTERS.map((k) => [k, page.url.searchParams.get(k) ?? ''])));
	const filtered = $derived(FILTERS.some((k) => f[k]));
	const offset = $derived(Math.max(0, Number(page.url.searchParams.get('mulai')) || 0));

	let list = $state.raw<{ items: PageRow[]; total: number }>();
	let error = $state('');
	let run = 0;

	async function load() {
		const mine = ++run;
		try {
			const result = await api<{ items: PageRow[]; total: number }>(
				`/v1/admin/pages?${query({
					profile: f.profile,
					status: f.status,
					gate: f.gate,
					review: f.review,
					since: f.dari && dayStart(f.dari),
					until: f.sampai && dayStart(f.sampai, 1),
					limit: SIZE,
					offset
				})}`
			);
			if (mine !== run) return; // a newer filter is on its way
			list = result;
			error = '';
		} catch (e) {
			if (mine === run) error = (e as Error).message;
		}
	}

	$effect(() => {
		void live.loadedAt; // moves when pages change
		void [f, offset];
		untrack(load);
	});

	function show(changes: Record<string, string | number>) {
		const q = query({ ...f, ...changes });
		goto(`${resolve('/data')}${q ? `?${q}` : ''}`, { reset: 'mulai' in changes });
	}
	const change = (key: string) => (e: Event) => show({ [key]: (e.currentTarget as HTMLInputElement | HTMLSelectElement).value });
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Data - Dashboard OCR</title></svelte:head>

<h1>Data</h1>

<form class="filters" onsubmit={(e) => e.preventDefault()} aria-label="Saring halaman">
	<label>
		Jenis buku
		<select value={f.profile} onchange={change('profile')}>
			<option value="">Semua</option>
			{#each session.me?.profiles ?? [] as p (p.name)}<option value={p.name}>{shortName(p.project_name)}</option>{/each}
		</select>
	</label>
	<label>
		Status
		<select value={f.status} onchange={change('status')}>
			<option value="">Semua</option>
			<option value="queued">Menunggu giliran</option>
			<option value="processing">Sedang dibaca</option>
			<option value="done">Selesai dibaca</option>
			<option value="failed">Gagal dibaca</option>
		</select>
	</label>
	<label>
		Warna
		<select value={f.gate} onchange={change('gate')}>
			<option value="">Semua</option>
			<option value="red">Merah</option>
			<option value="yellow">Kuning</option>
			<option value="green">Hijau</option>
		</select>
	</label>
	<label>
		Tinjauan
		<select value={f.review} onchange={change('review')}>
			<option value="">Semua</option>
			<option value="none">Belum ditinjau</option>
			<option value="approved">Disetujui</option>
			<option value="rephoto">Diminta foto ulang</option>
		</select>
	</label>
	<label>Diunggah dari <input type="date" value={f.dari} max={f.sampai || undefined} onchange={change('dari')} /></label>
	<label>Sampai <input type="date" value={f.sampai} min={f.dari || undefined} onchange={change('sampai')} /></label>
</form>

{#if error}<p class="notice bad" role="alert">{error}</p>{/if}

{#if list}
	<p class="total" role="status">
		{count(list.total)} halaman{filtered ? ' sesuai saringan' : ''}
		{#if filtered}<a href={resolve('/data')}>Hapus saringan</a>{/if}
	</p>
	{#if list.items.length}
		<div class="scroll">
			<table>
				<thead>
					<tr><th>Halaman</th><th>Diunggah</th><th>Hasil</th><th>Perlu dicek</th><th>Tinjauan</th></tr>
				</thead>
				<tbody>
					{#each list.items as p (p.page_id)}
						<tr>
							<td>
								<a href={resolve('/data/[id]', { id: p.page_id })}>{session.projectName(p.profile)}</a>
								<span class="muted num">{p.page_id.slice(0, 8)}</span>
							</td>
							<td class="num">{dateTime(p.created_at)}</td>
							<td><Tag {...pageLabel(p)} /></td>
							<td class="num">{p.n_issues ? `${count(p.n_issues)} hal` : ''}</td>
							<td>
								{#if p.review_status}{reviewLabel(p.review_status)} oleh {p.reviewed_by}{/if}
								{#if p.photo_deleted_at}<span class="muted">Foto sudah dihapus</span>{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{:else if offset}
		<p>Tidak ada halaman lagi. <a href={resolve('/data')}>Kembali ke awal</a></p>
	{:else if !filtered}
		<p class="muted">Belum ada halaman. <a href={resolve('/unggah')}>Unggah foto</a> untuk memulai.</p>
	{/if}
	{#if list.total > SIZE}
		<nav class="pager" aria-label="Pindah daftar">
			<button class="btn" disabled={!offset} onclick={() => show({ mulai: Math.max(0, offset - SIZE) || '' })}>Lebih baru</button>
			<span class="num">{count(offset + 1)}-{count(Math.min(offset + SIZE, list.total))} dari {count(list.total)}</span>
			<button class="btn" disabled={offset + SIZE >= list.total} onclick={() => show({ mulai: offset + SIZE })}>Lebih lama</button>
		</nav>
	{/if}
{:else if !error}
	<p class="muted">Memuat daftar halaman...</p>
{/if}

<style>
	h1 {
		margin-bottom: 16px;
	}
	.total {
		margin: 16px 0 8px;
	}
	.pager {
		display: flex;
		align-items: center;
		gap: 16px;
		margin-top: 16px;
	}
</style>
