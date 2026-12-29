<script lang="ts">
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { api } from '#lib/api.ts';
	import { describe, PROGRAMS } from '#lib/audit.ts';
	import { live } from '#lib/live.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import Tag from '#lib/Tag.svelte';
	import { ACTIONS, count, dateTimeFull, dayStart, query, sentence } from '#lib/text.ts';
	import type { AuditRow } from '#lib/types.ts';

	const SIZE = 15;
	const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
	const FILTERS = ['pengguna', 'tindakan', 'halaman', 'dari', 'sampai'] as const;
	const f = $derived(Object.fromEntries(FILTERS.map((k) => [k, page.url.searchParams.get(k) ?? ''])));
	const filtered = $derived(FILTERS.some((k) => f[k]));
	const admin = $derived(session.me?.role === 'admin');

	const offset = $derived(Math.max(0, Number(page.url.searchParams.get('mulai')) || 0));

	let list = $state.raw<{ items: AuditRow[]; total: number }>();
	let error = $state('');
	let run = 0;
	let actors = $state.raw<string[]>([]);
	let pageError = $state('');
	let checking = $state(false);
	let checked = $state.raw<{ ok: boolean; broken_id: number | null; checked: number }>();
	let checkError = $state('');

	const path = $derived(
		`/v1/admin/audit?${query({
			actor: f.pengguna,
			action: f.tindakan,
			page_id: f.halaman,
			since: f.dari && dayStart(f.dari),
			until: f.sampai && dayStart(f.sampai, 1),
			limit: SIZE,
			offset
		})}`
	);

	async function load() {
		const mine = ++run;
		try {
			const result = await api<{ items: AuditRow[]; total: number }>(path);
			if (mine !== run) return; // a newer filter is on its way
			list = result;
			error = '';
		} catch (e) {
			if (mine === run) error = (e as Error).message;
		}
	}

	$effect(() => {
		void path;
		if (admin) untrack(load);
	});
	$effect(() => {
		void live.loadedAt; // moves when pages change
		untrack(() => {
			if (list && !offset) load(); // further back, new entries would only push the rows along
		});
	});
	$effect(() => {
		// Without the names the other filters still work.
		if (admin) api<string[]>('/v1/admin/audit/actors').then((names) => (actors = names), () => {});
	});
	// A name from the address stays selected, also when it is not on the list.
	const names = $derived(f.pengguna && !actors.includes(f.pengguna) ? [...actors, f.pengguna] : actors);

	function show(changes: Record<string, string | number>) {
		const q = query({ ...f, ...changes });
		goto(`${resolve('/audit')}${q ? `?${q}` : ''}`, { reset: 'mulai' in changes });
	}
	const change = (key: string) => (e: Event) => show({ [key]: (e.currentTarget as HTMLInputElement | HTMLSelectElement).value });

	function changePage(e: Event) {
		const value = (e.currentTarget as HTMLInputElement).value.trim();
		pageError = value && !UUID.test(value) ? 'Tempel ID halaman lengkap, 36 karakter.' : '';
		if (!pageError) show({ halaman: value.toLowerCase() });
	}

	async function verify() {
		checking = true;
		checkError = '';
		checked = undefined;
		try {
			checked = await api('/v1/admin/audit/verify');
		} catch (e) {
			checkError = (e as Error).message;
		} finally {
			checking = false;
		}
	}
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Audit - OCR-VLM System</title></svelte:head>

<AdminOnly title="Audit" intro="Siapa melakukan apa, dan kapan. Catatan ini tidak bisa diubah dari dashboard.">
	<section class="card" aria-labelledby="check-title">
		<div class="check">
			<div>
				<h2 id="check-title">Keutuhan catatan</h2>
				<p class="muted">Setiap catatan terkunci ke catatan sebelumnya, jadi perubahan langsung di database akan ketahuan.</p>
			</div>
			<button class="btn" disabled={checking} onclick={verify}>{checking ? 'Memeriksa...' : 'Cek keutuhan'}</button>
		</div>
		<div role="status">
			{#if checked?.ok}
				<p class="result"><Tag tone="green" text="Utuh" /> {count(checked.checked)} catatan diperiksa, semuanya cocok.</p>
			{:else if checked}
				<p class="notice bad result">
					Catatan nomor {checked.broken_id} tidak cocok: isinya diubah, atau catatan sebelumnya dihapus. Catatan sejak nomor itu tidak bisa
					dipastikan. Simpan salinan database sebelum memperbaiki apa pun.
				</p>
			{/if}
		</div>
		{#if checkError}<p class="notice bad result" role="alert">Pemeriksaan gagal: {checkError}</p>{/if}
	</section>

	<section class="card" aria-labelledby="log-title">
		<h2 id="log-title">Catatan</h2>
		<form class="filters" onsubmit={(e) => e.preventDefault()} aria-label="Saring catatan">
			<div class="field">
				<label for="f-pengguna">Pengguna</label>
				<select id="f-pengguna" value={f.pengguna} onchange={change('pengguna')}>
					<option value="">Semua</option>
					{#each names as name (name)}<option value={name}>{PROGRAMS[name] ?? name}</option>{/each}
				</select>
			</div>
			<div class="field">
				<label for="f-tindakan">Tindakan</label>
				<select id="f-tindakan" value={f.tindakan} onchange={change('tindakan')}>
					<option value="">Semua</option>
					{#each Object.entries(ACTIONS) as [value, text] (value)}<option {value}>{sentence(text)}</option>{/each}
				</select>
			</div>
			<div class="field">
				<label for="f-dari">Dari</label>
				<input id="f-dari" type="date" value={f.dari} max={f.sampai || undefined} onchange={change('dari')} />
			</div>
			<div class="field">
				<label for="f-sampai">Sampai</label>
				<input id="f-sampai" type="date" value={f.sampai} min={f.dari || undefined} onchange={change('sampai')} />
			</div>
			<div class="field">
				<label for="f-id-halaman">ID halaman</label>
				<input id="f-id-halaman" value={f.halaman} onchange={changePage} spellcheck="false" aria-describedby="page-error" aria-invalid={pageError ? 'true' : undefined} />
			</div>
		</form>
		<p id="page-error" class="error" role="alert">{pageError}</p>

		{#if error}<p class="notice bad" role="alert">{error}</p>{/if}
		{#if list}
			<p class="total" role="status">
				{count(list.total)} catatan{filtered ? ' sesuai saringan' : ''}
				{#if filtered}<a href={resolve('/audit')}>Hapus saringan</a>{/if}
			</p>
		{/if}
		{#if list?.items.length}
			<div class="scroll">
				<table class="stack-table">
					<thead><tr><th>Waktu</th><th>Pengguna</th><th>Tindakan</th><th>Rincian</th></tr></thead>
					<tbody>
						{#each list.items as e (e.id)}
							<tr>
								<td class="num when" title="Catatan nomor {e.id}">{dateTimeFull(e.at)}</td>
								<td>
									{#if e.actor}{PROGRAMS[e.actor] ?? e.actor}{:else}<span class="muted">Nama tidak terdaftar</span>{/if}
								</td>
								<td>
									{sentence(ACTIONS[e.action] ?? e.action)}
									{#if e.page_id}<a class="num" href={resolve('/data/[id]', { id: e.page_id })} aria-label="Buka halaman {e.page_id.slice(0, 8)}">{e.page_id.slice(0, 8)}</a>{/if}
								</td>
								<td>
									{#if e.id === checked?.broken_id}<Tag tone="red" text="Tidak cocok" />{/if}
									{describe(e, (name) => session.projectName(name))}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else if list && offset}
			<p>Tidak ada catatan lagi. <button class="link" onclick={() => show({ mulai: '' })}>Kembali ke awal</button></p>
		{:else if list}
			<p class="muted">Tidak ada catatan yang sesuai saringan.</p>
		{:else if !error}
			<p class="muted">Memuat catatan...</p>
		{/if}
		{#if list && list.total > SIZE}
			<nav class="pager" aria-label="Pindah daftar">
				<button class="btn" disabled={!offset} onclick={() => show({ mulai: Math.max(0, offset - SIZE) || '' })}>Lebih baru</button>
				{#if list.items.length}
					<span class="num">{count(offset + 1)}-{count(offset + list.items.length)} dari {count(list.total)}</span>
				{/if}
				<button class="btn" disabled={offset + SIZE >= list.total} onclick={() => show({ mulai: offset + SIZE })}>Lebih lama</button>
			</nav>
		{/if}
	</section>
</AdminOnly>

<style>
	.check {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 12px 24px;
	}
	.check > div {
		flex: 1 1 280px;
	}
	.check p {
		margin-top: 4px;
	}
	.result {
		margin-top: 14px;
	}
	.filters {
		margin: 14px 0;
	}
	.total {
		margin: 12px 0 8px;
	}
	.when {
		white-space: nowrap;
	}
	td {
		overflow-wrap: anywhere;
	}
	@media (max-width: 640px) {
		/* Who and when, then what, then the details. */
		tr td:nth-child(1) {
			order: -1;
			color: var(--muted);
		}
		tr td:nth-child(n + 3) {
			order: 0;
			grid-column: 1 / -1;
		}
	}
</style>
