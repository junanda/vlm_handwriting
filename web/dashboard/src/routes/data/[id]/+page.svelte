<script lang="ts">
	import { tick, untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { api, type ApiError } from '#lib/api.ts';
	import { boxesOf, kindOf, rowArea, type Spot } from '#lib/boxes.ts';
	import { compare, show } from '#lib/diff.ts';
	import Events from '#lib/Events.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Icon from '#lib/Icon.svelte';
	import Photo from '#lib/Photo.svelte';
	import { session } from '#lib/session.svelte.ts';
	import Tag from '#lib/Tag.svelte';
	import { versionName } from '#lib/settings.ts';
	import { ACTIONS, dateTime, pageLabel, reviewLabel, seconds, sentence, shortName } from '#lib/text.ts';
	import type { AuditEntry, Locations, PageDetail, PageEvent } from '#lib/types.ts';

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

	/** The boxes came after the page. Asked for alone: this is not a new view. */
	async function loadBoxes() {
		const mine = run;
		const [locations, e] = await Promise.all([
			api<Locations>(`/v1/review/pages/${id}/locations`),
			api<PageEvent[]>(`/v1/admin/pages/${id}/events`)
		]);
		if (mine === run && detail) [detail, events] = [{ ...detail, locations }, e];
	}

	$effect(() => {
		const current = id;
		untrack(() => {
			detail = undefined;
			missing = onlyChanged = false;
			at = undefined;
			load();
		});
		return live.listen({
			change: (c) => {
				if (c.page_id !== current) return;
				if (c.located && detail) loadBoxes().catch(() => {}); // the page is complete without them
				else load();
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
			detail.issues,
			detail.profile
		);
	});
	const changes = $derived(result?.groups.reduce((n, g) => n + g.lines.filter((l) => l.changed).length, 0) ?? 0);
	const groups = $derived(
		(result?.groups ?? [])
			.map((g) => (onlyChanged ? { ...g, lines: g.lines.filter((l) => l.changed) } : g))
			.filter((g) => g.lines.length)
	);
	let at = $state.raw<{ place: string }>(); // the field shown on the photo
	let sheet = $state<HTMLElement>();
	const boxes = $derived(boxesOf(detail?.locations));
	const lines = $derived(
		(result?.groups ?? []).flatMap((g, n) => g.lines.map((l) => ({ ...l, label: n ? `${l.label}, ${g.title.toLowerCase()}` : l.label })))
	);
	const spots = $derived(
		lines.flatMap((l): Spot[] => {
			const box = boxes?.[l.place];
			// What a validator has judged is no longer in doubt.
			const kinds = detail?.reviewed ? [] : l.issues.map((i) => kindOf(i.message));
			return box ? [{ place: l.place, box, label: l.label, kind: kinds.includes('wrong') ? 'wrong' : (kinds[0] ?? 'plain') }] : [];
		})
	);
	const nearOf = (place: string) => (boxes && place ? rowArea(boxes, place) : undefined);
	const near = $derived.by(() => {
		const box = at && nearOf(at.place);
		return box && { box, label: `${lines.find((l) => l.place === at?.place)?.label}: letak persis tidak ditemukan` };
	});
	const idOf = (place: string) => `v-${place.replace('.', '-')}`;
	async function pick(place: string) {
		at = { place };
		onlyChanged = false;
		await tick();
		const row = document.getElementById(idOf(place));
		row?.focus({ preventScroll: true });
		row?.scrollIntoView({ block: 'nearest' });
	}
	function find(place: string) {
		at = { place };
		sheet?.scrollIntoView({ block: 'nearest' }); // above the data on a small screen
	}

	const p = $derived(detail?.page);
	const finished = $derived(p?.status === 'done' || p?.status === 'failed');
	/** It ended without a result, and nobody has decided on it: reading it again loses nothing. */
	const unread = $derived(finished && !detail?.model.name && !p?.review_status && !p?.photo_deleted_at);
	let requeuing = $state(false);
	let requeueError = $state('');
	async function requeue() {
		requeuing = true;
		requeueError = '';
		try {
			await api('/v1/admin/pages/requeue', { page_ids: [id] }); // the page reloads when its status changes
		} catch (e) {
			requeueError = sentence((e as Error).message);
		} finally {
			requeuing = false;
		}
	}</script>

<svelte:head>
	<title>{live.todo ? `(${live.todo}) ` : ''}{detail ? shortName(detail.profile.project_name) : 'Halaman'} - OCR-VLM System</title>
</svelte:head>

<p class="back"><a class="more" href={resolve('/data')}>Semua data</a></p>

{#if missing}
	<h1>Halaman tidak ditemukan</h1>
	<p>Halaman ini tidak ada, atau bukan dari jenis dokumen Anda.</p>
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
		<div class="actions">
			{#if unread && session.me?.role === 'admin'}
				<button class="btn" disabled={requeuing} onclick={requeue}><Icon name="putar" />{requeuing ? 'Mengantrekan...' : 'Antrekan ulang'}</button>
			{/if}
			{#if finished}<a class="btn" href={resolve('/tinjau/[[id]]', { id: p.page_id })}>{p.review_status ? 'Tinjau lagi' : 'Tinjau dan koreksi'}</a>{/if}
		</div>
	</div>

	{#if requeueError}<p class="notice bad" role="alert">{requeueError}</p>{/if}

	<div class="columns">
		<section class="card sheet" aria-label="Foto" bind:this={sheet}>
			{#if p.photo_deleted_at}
				<p class="notice">
					Foto sudah dihapus pada {dateTime(p.photo_deleted_at)} sesuai aturan retensi. Data hasil baca tetap tersimpan.
				</p>
			{:else}
				{#key p.page_id}
					<Photo src="/v1/review/pages/{p.page_id}/image" alt="Foto halaman {shortName(detail.profile.project_name)}" {spots} {at} {near} all onpick={pick} note={p.status === 'done' && !boxes ? 'Letak isian di foto belum ditandai.' : ''} />
				{/key}
			{/if}
		</section>

		<section class="card" aria-labelledby="data-title">
			<div class="head">
				<h2 id="data-title">Hasil baca</h2>
				{#if detail.reviewed}
					<p>{changes ? `${changes} isian diubah validator` : 'Validator tidak mengubah isian apa pun'}</p>
					{#if changes}<label class="check"><input type="checkbox" bind:checked={onlyChanged} /> Hanya yang diubah</label>{/if}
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
				<table class="values">
					<thead>
						<tr><th>Isian</th><th>Dibaca model</th>{#if detail.reviewed}<th>Setelah dicek</th>{/if}</tr>
					</thead>
					{#each groups as g, n (n)}
						<tbody>
							<tr class="part">
								<th colspan={detail.reviewed ? 3 : 2} scope="rowgroup">
									{g.title}{g.note === 'added' ? ' (ditambahkan validator)' : g.note === 'removed' ? ' (dihapus validator)' : ''}
								</th>
							</tr>
							{#each g.lines as l (l.label)}
								<tr class={{ changed: l.changed, here: l.place && l.place === at?.place }}>
									<th scope="row">
										{#if !p.photo_deleted_at && (boxes?.[l.place] || nearOf(l.place))}
											<button id={idOf(l.place)} class="find" title="Tunjukkan di foto" aria-pressed={l.place === at?.place} onclick={() => find(l.place)}>{l.label}</button>
										{:else}{l.label}{/if}
									</th>
									<td>
										{#if show(l.model)}{show(l.model, l.money)}{:else}<span class="muted">kosong</span>{/if}
										{#each l.issues as i, k (k)}<p class="doubt-text">{i.message}</p>{/each}
									</td>
									{#if detail.reviewed}
										<td>
											{#if l.changed}
												<strong>{show(l.reviewed, l.money) || 'kosong'}</strong> <span class="changed-mark">diubah</span>
											{:else if show(l.reviewed)}{show(l.reviewed, l.money)}{:else}<span class="muted">kosong</span>{/if}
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

	<section class="card after" aria-labelledby="time-title">
		<h2 id="time-title">Linimasa proses</h2>
		{#if events.length}<Events {events} />{:else}<p class="muted">Tidak ada catatan proses. Catatan dihapus setelah batas simpan.</p>{/if}
	</section>

	<section class="card after" aria-labelledby="history-title">
		<h2 id="history-title">Riwayat pengguna</h2>
		<ul class="log">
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
	.title .actions {
		display: flex;
		flex-wrap: wrap;
		gap: 10px;
	}
	.columns {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: var(--gap);
		align-items: start;
	}
	.sheet {
		position: sticky;
		top: 16px;
		display: flex;
		flex-direction: column;
	}
	.sheet:not(:has(.notice)) {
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
	.values {
		table-layout: fixed;
	}
	.values :is(th, td) {
		vertical-align: top;
		overflow-wrap: anywhere;
	}
	.values tbody th {
		font-weight: 400;
		color: var(--muted);
		font-size: 0.9rem;
	}
	.values .part th {
		padding-top: 18px;
		font-weight: 700;
		font-size: 0.95rem;
		color: var(--ink);
	}
	.find {
		padding: 0;
		font: inherit;
		text-align: left;
		color: inherit;
		text-decoration: underline dotted;
		text-underline-offset: 4px;
		background: none;
		border: 0;
		cursor: pointer;
		scroll-margin: 24px 0 90px;
	}
	.find:hover,
	.here .find {
		color: var(--accent);
	}
	.here .find {
		font-weight: 600;
	}
	.changed td:last-child {
		background: var(--accent-bg);
	}
	.changed-mark {
		font-size: 0.85rem;
		color: var(--accent);
	}
	.doubt-text {
		font-size: 0.85rem;
		color: var(--yellow);
	}
	.rest {
		margin: 0 0 12px;
		padding: 10px 14px 10px 30px;
		background: var(--yellow-bg);
		color: var(--yellow);
		border-radius: var(--r-control);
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
		background: var(--bg);
		border-radius: var(--r-control);
	}
	.after {
		margin-top: var(--gap);
	}
	.log {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		gap: 6px;
		margin-top: 12px;
	}
	@media (max-width: 900px) {
		.columns {
			grid-template-columns: minmax(0, 1fr);
		}
		.sheet {
			position: static;
		}
		.sheet:not(:has(.notice)) {
			height: 60dvh;
		}
	}
</style>
