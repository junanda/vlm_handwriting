<script lang="ts">
	import { onDestroy, onMount, tick, untrack } from 'svelte';
	import { resolve } from '$app/paths';
	import { api, type ApiError } from './api';
	import { Draft, kept } from './draft.svelte';
	import Field from './Field.svelte';
	import Icon from './Icon.svelte';
	import Photo from './Photo.svelte';
	import { session } from './session.svelte';
	import Tag from './Tag.svelte';
	import { ACTIONS, dateTime, pageLabel, reviewLabel, seconds, sentence, shortName } from './text';
	import { live } from './live.svelte';
	import type { AuditEntry, Issue, Locations, PageDetail } from './types';

	/** One page to check. The parent makes a new one for every page. */
	let {
		detail,
		ondecided,
		onskip,
		onreload
	}: {
		detail: PageDetail;
		ondecided: (decision: 'approve' | 'rephoto') => void;
		onskip: () => void;
		onreload: () => void;
	} = $props();

	const p = $derived(detail.page);
	const name = $derived(shortName(detail.profile.project_name));
	const user = session.me?.username ?? '';
	const restored = untrack(() => kept.take(detail, user));
	const draft = restored ?? new Draft(untrack(() => detail));
	kept.keep(draft, user);

	let at = $state.raw<{ place: string }>(); // the field in use
	const everything = !draft.todo.length; // nothing stands out: show where every field was read

	const near = $derived(at && draft.near(at.place));
	const row = $derived(near && draft.fields.find((f) => f.place === at?.place)?.label);

	const idOf = (place: string) => `f-${place.replace('.', '-')}`;
	async function goTo(place: string) {
		const field = document.getElementById(idOf(place));
		field?.focus();
		at = { place };
	}
	/** The next field to check after the one in use, in the order of the form; `step` -1 goes back. */
	function goOn(step: 1 | -1) {
		const order = draft.fields.map((f) => f.place);
		const todo = step === 1 ? draft.todo : draft.todo.toReversed();
		const from = at ? order.indexOf(at.place) : -1;
		const next = todo.find((x) => (order.indexOf(x) - from) * step > 0 && from >= 0) ?? todo[0];
		if (next) goTo(next);
	}

	// The boxes come some seconds after the page itself. Asked for alone, so edits stay.
	onMount(() => {
		draft.locate(detail.locations);
		const load = () => {
			if (!draft.located)
				api<Locations>(`/v1/review/pages/${p.page_id}/locations`).then(
					(l) => draft.locate(l),
					() => {} // the page can be checked without boxes
				);
		};
		return live.listen({ change: (c) => c.located && c.page_id === p.page_id && load(), ready: load });
	});

	const finished = $derived(p.status === 'done' || p.status === 'failed');
	const advice = $derived(
		p.status === 'failed'
			? 'Isi datanya dari foto, atau minta foto ulang.'
			: p.gate === 'green'
				? 'Diambil sebagai sampel. Cocokkan seluruh isian dengan foto.'
				: p.gate === 'yellow'
					? 'Cocokkan isian yang disorot dengan foto.'
					: 'Cek seluruh halaman.'
	);

	let title = $state<HTMLElement>();
	let form = $state<HTMLElement>();
	let reasonBox = $state<HTMLTextAreaElement>();
	let history = $state.raw<AuditEntry[]>([]);
	let busy = $state(false);
	let error = $state('');
	let stale = $state(false); // someone else decided first
	let broken = $state.raw<Issue[]>(); // refused once because of these
	let asking = $state(false); // for a new photo
	let reason = $state('');

	onMount(() => {
		title?.focus({ preventScroll: true });
		api<AuditEntry[]>(`/v1/review/pages/${p.page_id}/audit`).then(
			(h) => (history = h),
			() => {} // the page can be checked without it
		);
	});

	let timer: ReturnType<typeof setTimeout> | undefined;
	let run = 0;
	function edited() {
		clearTimeout(timer);
		broken = undefined;
		const mine = ++run;
		timer = setTimeout(async () => {
			try {
				const { issues } = await api<{ issues: Issue[] }>(`/v1/review/pages/${p.page_id}/check`, { data: draft.data() });
				if (mine === run) draft.broken(issues);
			} catch {
				// Saving checks again.
			}
		}, 400);
	}
	onDestroy(() => {
		clearTimeout(timer);
		run++;
	});

	async function addRow() {
		const row = draft.addRow();
		edited();
		await tick();
		form?.querySelector<HTMLElement>(`[id^="f-${row}-"]`)?.focus();
	}
	async function removeRow(row: number) {
		draft.removeRow(row);
		edited();
		await tick();
		form?.querySelector<HTMLElement>('#add-row')?.focus({ preventScroll: true });
	}

	async function decide(decision: 'approve' | 'rephoto', accept_issues = false) {
		if (busy) return;
		error = '';
		stale = false;
		if (decision === 'rephoto' && !reason.trim()) {
			error = 'Tulis alasannya supaya petugas tahu apa yang harus diperbaiki.';
			reasonBox?.focus();
			return;
		}
		clearTimeout(timer);
		run++;
		busy = true;
		try {
			await api(`/v1/review/pages/${p.page_id}`, {
				decision,
				version: p.version,
				accept_issues,
				...(decision === 'approve' ? { data: draft.data() } : { note: reason.trim() })
			});
			draft.dirty = false;
			kept.clear();
			ondecided(decision);
		} catch (e) {
			const err = e as ApiError;
			if (err.issues) draft.broken(err.issues);
			if (err.status === 409 && err.issues) broken = err.issues;
			else {
				error = sentence(err.message);
				stale = err.status === 409;
				if (err.issues) {
					await tick();
					form?.querySelector<HTMLElement>('[aria-invalid]')?.focus();
				}
			}
		} finally {
			busy = false;
		}
	}
</script>

<svelte:window
	onkeydown={(e) => {
		if (e.key === 'F8' && finished) {
			e.preventDefault();
			return goOn(e.shiftKey ? -1 : 1);
		}
		if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey) || asking || !finished) return;
		e.preventDefault();
		decide('approve');
	}}
/>

<section class="card photo" aria-label="Foto">
	{#if p.photo_deleted_at}
		<p class="notice">Foto sudah dihapus pada {dateTime(p.photo_deleted_at)} sesuai aturan retensi. Data hasil baca tetap tersimpan.</p>
	{:else}
		<Photo src="/v1/review/pages/{p.page_id}/image" alt="Foto halaman {name}" spots={draft.spots} {at} near={near && { box: near, label: `${row}: letak persis tidak ditemukan` }} all={everything} onpick={goTo} note={p.status === 'done' && !draft.located ? 'Letak isian di foto belum ditandai.' : ''} />
	{/if}
</section>

<section class="card" aria-labelledby="check-title">
	<p class="back"><a class="more" href={resolve('/tinjau/[[id]]', {})}>Kembali ke antrean</a></p>
	<h2 id="check-title" tabindex="-1" bind:this={title}>{name}</h2>
	<p class="state"><Tag {...pageLabel(p)} /></p>
	{#if p.review_status}
		<p>{reviewLabel(p.review_status)} oleh {p.reviewed_by}{p.reviewed_at ? `, ${dateTime(p.reviewed_at)}` : ''}.</p>
		{#if p.review_note}<p>Catatan: {p.review_note}</p>{/if}
	{:else if finished}
		<p>{advice}</p>
	{/if}
	{#if p.error}<p class="error">{p.error}</p>{/if}
	<p class="muted">Diunggah {dateTime(p.created_at)}{p.latency_s ? `, dibaca dalam ${seconds(p.latency_s)}` : ''}</p>
	{#if restored}<p class="notice good">Perubahan Anda yang belum disimpan masih ada di sini.</p>{/if}

	{#if !finished}
		<p class="notice">Halaman ini belum selesai dibaca, jadi belum bisa dicek.</p>
	{:else}
		{#if draft.general.length}
			<ul class="notice general">
				{#each draft.general as g, n (n)}<li>{g.path.startsWith('(') ? '' : `${g.path}: `}{g.mark.message}</li>{/each}
			</ul>
		{/if}
		{#if draft.todo.length}
			<p class="next">
				<button type="button" class="btn" title="F8" aria-keyshortcuts="F8" onclick={() => goOn(1)}>Isian berikutnya yang perlu dicek</button>
				<span class="muted">{draft.todo.length} isian</span>
			</p>
		{/if}
		<!-- svelte-ignore a11y_no_static_element_interactions -->
		<div
			class="fields"
			bind:this={form}
			onfocusin={(e) => {
				const field = e.target as HTMLElement;
				if (!field.id.startsWith('f-')) return;
				at = { place: field.id.slice(2).replace('-', '.') };
				// The browser's own scrolling ignores scroll-margin, so the photo or the buttons could cover the field.
				requestAnimationFrame(() => field.scrollIntoView({ block: 'nearest' }));
			}}
		>
			<fieldset>
				<legend>Kepala halaman</legend>
				{#each draft.head as spec (spec.key)}<Field {draft} {spec} place={spec.key} onedit={edited} />{/each}
			</fieldset>
			{#each draft.rows as row, n (row)}
				<fieldset>
					<legend>
						Baris {n + 1}
						<button type="button" class="link" onclick={() => removeRow(row)}>Hapus<span class="visually-hidden"> baris {n + 1}</span></button>
					</legend>
					{#each draft.columns as spec (spec.key)}<Field {draft} {spec} place="{row}.{spec.key}" onedit={edited} />{/each}
				</fieldset>
			{/each}
			<button type="button" class="btn" id="add-row" onclick={addRow}><Icon name="tambah" />Tambah baris</button>
		</div>

		{#if detail.model.ocr_text}
			<details><summary>Teks hasil OCR</summary><pre>{detail.model.ocr_text}</pre></details>
		{/if}
		{#if history.length}
			<details>
				<summary>Riwayat halaman</summary>
				<ul class="past">
					{#each history as h (h.id)}
						<li>
							<span class="muted">{dateTime(h.at)}</span>
							{h.actor}
							{ACTIONS[h.action] ?? h.action}{h.detail?.changed?.length ? `, ${h.detail.changed.length} isian diubah` : ''}
						</li>
					{/each}
				</ul>
			</details>
		{/if}

		<div class="decide">
			{#if broken}
				<div class="notice bad" role="alert">
					<p>Masih ada isian yang melanggar aturan. Perbaiki, atau setujui bila di kertas memang begitu.</p>
					<button class="btn" disabled={busy} onclick={() => decide('approve', true)}>Sudah sesuai foto, setujui</button>
				</div>
			{/if}
			{#if error && !asking}
				<p class="error" role="alert">
					{error}
					{#if stale}<button class="link" onclick={onreload}>Muat ulang halaman</button>{/if}
				</p>
			{/if}
			{#if asking}
				<div class="field">
					<label for="reason">Alasan foto ulang, dikirim ke petugas</label>
					<textarea
						id="reason"
						rows="2"
						maxlength="2000"
						bind:this={reasonBox}
						bind:value={reason}
						aria-describedby="reason-error"
						{@attach (el) => el.focus()}></textarea>
					<p class="error" id="reason-error" role="alert">
						{error}
						{#if stale}<button class="link" onclick={onreload}>Muat ulang halaman</button>{/if}
					</p>
				</div>
				<div class="actions-row">
					<button class="btn primary" disabled={busy} onclick={() => decide('rephoto')}>Kirim permintaan</button>
					<button
						class="btn"
						disabled={busy}
						onclick={() => {
							asking = false;
							error = '';
						}}>Batal</button
					>
				</div>
			{:else}
				<div class="actions-row">
					<button class="btn primary" disabled={busy} title="Ctrl + Enter" aria-keyshortcuts="Control+Enter" onclick={() => decide('approve')}>
						{busy ? 'Menyimpan...' : p.review_status ? 'Setujui lagi' : 'Setujui'}
					</button>
					<button
						class="btn"
						disabled={busy}
						onclick={() => {
							asking = true;
							error = '';
							broken = undefined;
						}}>Minta foto ulang</button
					>
					<button class="link" disabled={busy} onclick={onskip}>Lewati</button>
				</div>
			{/if}
		</div>
	{/if}
</section>

<style>
	h2 {
		font-size: 1.25rem;
	}
	h2:focus {
		outline: none; /* moved here by the page, not by the user */
	}
	.state {
		margin: 6px 0 2px;
	}
	.next {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 6px 12px;
		margin-top: 12px;
	}
	.fields {
		margin: 18px 0;
	}
	.notice {
		margin-top: 12px;
	}
	.photo .notice,
	.decide .notice {
		margin: 0;
	}
	.decide .notice .btn {
		margin-top: 8px;
	}
	.general {
		padding-left: 30px;
	}
	legend {
		display: flex;
		align-items: center;
		justify-content: space-between;
		width: 100%;
		min-height: 32px;
	}
	#add-row {
		justify-self: start;
	}
	summary {
		padding: 8px 0;
		font-weight: 600;
	}
	pre {
		max-height: 50vh;
		overflow: auto;
		margin: 0;
		padding: 12px;
		white-space: pre-wrap;
		background: var(--bg);
		border-radius: var(--r-control);
	}
	.past {
		display: grid;
		gap: 6px;
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.decide {
		margin-top: 12px;
	}
</style>
