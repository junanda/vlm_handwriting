<script lang="ts">
	import { untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { api, type ApiError } from '#lib/api.ts';
	import { compare, show } from '#lib/diff.ts';
	import Events from '#lib/Events.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Photo from '#lib/Photo.svelte';
	import Tag from '#lib/Tag.svelte';
	import { versionName } from '#lib/settings.ts';
	import { dateTime, pageLabel, reviewLabel, seconds, shortName } from '#lib/text.ts';
	import type { AuditEntry, PageDetail, PageEvent } from '#lib/types.ts';

	const ACTIONS: Record<string, string> = {
		view: 'membuka halaman',
		approve: 'menyetujui',
		rephoto: 'meminta foto ulang',
		upload: 'mengunggah',
		config_test: 'memakai halaman ini untuk menguji pengaturan model',
		photo_delete: 'menghapus foto sesuai aturan retensi'
	};

	const id = $derived(page.params.id!);
	let detail = $state.raw<PageDetail>();
	let events = $state.raw<PageEvent[]>([]);
	let history = $state.raw<AuditEntry[]>([]);
	let error = $state('');
	let missing = $state(false);
	let onlyChanged = $state(false);
	let run = 0;

	async function load() {
		const mine = ++run;
		try {
			// First the page: opening it adds the "view" entry that the history then shows.
			const d = await api<PageDetail>(`/v1/review/pages/${id}`);
			const [e, h] = await Promise.all([
				api<PageEvent[]>(`/v1/admin/pages/${id}/events`),
				api<AuditEntry[]>(`/v1/review/pages/${id}/audit`)
			]);
			if (mine !== run) return;
			[detail, events, history, error] = [d, e, h, ''];
		} catch (e) {
			if (mine !== run) return;
			error = (e as Error).message;
			missing = (e as ApiError).status === 404;
		}
	}

	$effect(() => {
		const current = id;
		untrack(() => {
			detail = undefined;
			missing = onlyChanged = false;
			load();
		});
		return live.listen({
			change: (c) => {
				if (c.page_id === current) load();
			}
		});
	});

	const result = $derived.by(() => {
		if (!detail) return;
		const props = detail.profile.output_schema.properties;
		return compare(
			Object.keys(props.header_context?.properties ?? {}),
			Object.keys(props.extracted_records.items.properties),
			detail.model.data,
			detail.reviewed,
			detail.issues
		);
	});
	const changes = $derived(result?.groups.reduce((n, g) => n + g.lines.filter((l) => l.changed).length, 0) ?? 0);
	const groups = $derived(
		(result?.groups ?? [])
			.map((g) => (onlyChanged ? { ...g, lines: g.lines.filter((l) => l.changed) } : g))
			.filter((g) => g.lines.length)
	);
	const p = $derived(detail?.page);
	const finished = $derived(p?.status === 'done' || p?.status === 'failed');
</script>

<svelte:head>
	<title>{live.todo ? `(${live.todo}) ` : ''}{detail ? shortName(detail.profile.project_name) : 'Halaman'} - Dashboard OCR</title>
</svelte:head>

<p class="back"><a href={resolve('/data')}>Semua data</a></p>

{#if missing}
	<h1>Halaman tidak ditemukan</h1>
	<p>Halaman ini tidak ada, atau bukan dari jenis buku Anda.</p>
{:else if error}
	<p class="notice bad" role="alert">{error}</p>
	{#if !detail}<button class="btn" onclick={load}>Coba lagi</button>{/if}
{:else if !detail}
	<p class="muted">Memuat halaman...</p>
{/if}

{#if detail && p && result && !missing}
	<div class="title">
		<div>
			<h1>{shortName(detail.profile.project_name)}</h1>
			<p class="muted">
				<span class="num">{p.page_id}</span>, diunggah {dateTime(p.created_at)}{#if detail.model.name}, dibaca dengan {detail.model.name}{p.config_version === null ? '' : ` (${versionName(p.config_version)})`}{/if}{p.latency_s ? ` dalam ${seconds(p.latency_s)}` : ''}
			</p>
			<p>
				<Tag {...pageLabel(p)} />
				{#if p.review_status}
					<span>· {reviewLabel(p.review_status)} oleh {p.reviewed_by}{p.reviewed_at ? `, ${dateTime(p.reviewed_at)}` : ''}</span>
				{/if}
			</p>
			{#if p.review_note}<p>Catatan: {p.review_note}</p>{/if}
			{#if p.error}<p class="error">{p.error}</p>{/if}
		</div>
		{#if finished}<a class="btn" href="/review/#{p.page_id}" data-sveltekit-reload>{p.review_status ? 'Tinjau lagi' : 'Tinjau dan koreksi'}</a>{/if}
	</div>

	<div class="columns">
		<section class="photo" aria-label="Foto">
			{#if p.photo_deleted_at}
				<p class="notice">
					Foto sudah dihapus pada {dateTime(p.photo_deleted_at)} sesuai aturan retensi. Data hasil baca tetap tersimpan.
				</p>
			{:else}
				{#key p.page_id}
					<Photo src="/v1/review/pages/{p.page_id}/image" alt="Foto halaman {shortName(detail.profile.project_name)}" />
				{/key}
			{/if}
		</section>

		<section aria-labelledby="data-title">
			<div class="head">
				<h2 id="data-title">Hasil baca</h2>
				{#if detail.reviewed}
					<p>{changes ? `${changes} isian diubah validator` : 'Validator tidak mengubah isian apa pun'}</p>
					{#if changes}<label><input type="checkbox" bind:checked={onlyChanged} /> Hanya yang diubah</label>{/if}
				{/if}
			</div>
			{#if !finished}
				<p class="muted">Hasil muncul di sini setelah halaman selesai dibaca.</p>
			{:else}
				{#if result.rest.length}
					<ul class="rest">
						{#each result.rest as i, n (n)}<li>{i.path.startsWith('(') ? '' : `${i.path}: `}{i.message}</li>{/each}
					</ul>
				{/if}
				<table class="fields">
					<thead>
						<tr><th>Isian</th><th>Dibaca model</th>{#if detail.reviewed}<th>Setelah dicek</th>{/if}</tr>
					</thead>
					{#each groups as g, n (n)}
						<tbody>
							<tr class="group">
								<th colspan={detail.reviewed ? 3 : 2} scope="rowgroup">
									{g.title}{g.note === 'added' ? ' (ditambahkan validator)' : g.note === 'removed' ? ' (dihapus validator)' : ''}
								</th>
							</tr>
							{#each g.lines as l (l.label)}
								<tr class={{ changed: l.changed }}>
									<th scope="row">{l.label}</th>
									<td>
										{#if show(l.model)}{show(l.model)}{:else}<span class="muted">kosong</span>{/if}
										{#each l.issues as i, k (k)}<p class="why">{i.message}</p>{/each}
									</td>
									{#if detail.reviewed}
										<td>
											{#if l.changed}
												<strong>{show(l.reviewed) || 'kosong'}</strong> <span class="mark">diubah</span>
											{:else if show(l.reviewed)}{show(l.reviewed)}{:else}<span class="muted">kosong</span>{/if}
										</td>
									{/if}
								</tr>
							{/each}
						</tbody>
					{/each}
				</table>
				{#if detail.model.ocr_text}
					<details>
						<summary>Teks mentah dari OCR</summary>
						<pre>{detail.model.ocr_text}</pre>
					</details>
				{/if}
			{/if}
		</section>
	</div>

	<section class="after" aria-labelledby="time-title">
		<h2 id="time-title">Linimasa proses</h2>
		{#if events.length}<Events {events} />{:else}<p class="muted">Tidak ada catatan proses. Catatan dihapus setelah batas simpan.</p>{/if}
	</section>

	<section class="after" aria-labelledby="history-title">
		<h2 id="history-title">Riwayat pengguna</h2>
		<ul class="history">
			{#each history as h (h.id)}
				<li>
					<span class="num muted">{dateTime(h.at)}</span>
					{h.actor}
					{ACTIONS[h.action] ?? h.action}{h.detail.changed?.length ? `, ${h.detail.changed.length} isian diubah` : ''}
				</li>
			{/each}
		</ul>
	</section>
{/if}

<style>
	.back {
		margin-bottom: 8px;
	}
	.title {
		display: flex;
		flex-wrap: wrap;
		justify-content: space-between;
		align-items: flex-start;
		gap: 12px 24px;
		margin-bottom: 20px;
	}
	.title > div {
		display: grid;
		gap: 4px;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.columns {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 28px;
		align-items: start;
	}
	.photo {
		position: sticky;
		top: 16px;
		display: flex;
		flex-direction: column;
	}
	.photo:not(:has(.notice)) {
		height: calc(100dvh - 32px);
	}
	.head {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 4px 20px;
		margin-bottom: 8px;
	}
	.head h2 {
		margin: 0;
	}
	.head label {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		min-height: 32px;
	}
	.head input {
		width: 18px;
		min-height: 18px;
		accent-color: var(--accent);
	}
	.fields {
		table-layout: fixed;
	}
	.fields :is(th, td) {
		vertical-align: top;
		overflow-wrap: anywhere;
	}
	.fields tbody th {
		font-weight: 400;
		color: var(--muted);
		font-size: 0.9rem;
	}
	.fields .group th {
		padding-top: 18px;
		font-weight: 700;
		font-size: 0.95rem;
		color: var(--ink);
	}
	.changed td:last-child {
		background: var(--card);
	}
	.mark {
		font-size: 0.85rem;
		color: var(--accent);
	}
	.why {
		font-size: 0.85rem;
		color: var(--yellow);
	}
	.rest {
		margin: 0 0 12px;
		padding: 10px 14px 10px 30px;
		background: var(--yellow-bg);
		color: var(--yellow);
		border-radius: 6px;
	}
	details {
		margin-top: 16px;
	}
	summary {
		cursor: pointer;
		padding: 8px 0;
	}
	pre {
		max-height: 50vh;
		overflow: auto;
		white-space: pre-wrap;
		margin: 0;
		padding: 12px;
		background: var(--card);
		border: 1px solid var(--line);
		border-radius: 6px;
	}
	.after {
		margin-top: 36px;
		max-width: 1000px;
	}
	.history {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		gap: 6px;
	}
	@media (max-width: 900px) {
		.columns {
			grid-template-columns: minmax(0, 1fr);
		}
		.photo {
			position: static;
		}
		.photo:not(:has(.notice)) {
			height: 60dvh;
		}
	}
</style>
