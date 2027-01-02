<script lang="ts">
	import { tick, untrack } from 'svelte';
	import { beforeNavigate, goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { api, type ApiError } from './api';
	import {
		blank,
		EXAMPLES,
		KINDS,
		newCheck,
		newField,
		numberErrors,
		numbers,
		removeField,
		toDefinition,
		toForm,
		WRITINGS,
		type FormCheck,
		type FormField,
		type Part,
		type TypeForm
	} from './doctype';
	import Icon from './Icon.svelte';
	import { saved } from './saved.svelte';
	import { session } from './session.svelte';
	import { count, dateTime, sentence } from './text';
	import TypePreview from './TypePreview.svelte';
	import TypeTrial from './TypeTrial.svelte';
	import type { TypeCheck, TypeError, TypeRow, TypeView } from './types';

	/** `view` is empty for a new type. The parent makes a new editor for every version. */
	let { view, validators, types, onreload }: { view?: TypeView; validators: string[]; types: TypeRow[]; onreload: () => void } = $props();

	const URL = '/v1/admin/document-types';
	const list = () => goto(resolve('/jenis-dokumen'));

	let form = $state<TypeForm>(untrack(() => (view ? toForm(view.definition) : blank())));
	let allowed = $state<string[]>(untrack(() => view?.reviewers.filter((r) => r.allowed).map((r) => r.username) ?? []));
	const [startForm, startAllowed] = untrack(() => [JSON.stringify(form), JSON.stringify(allowed.toSorted())]);
	const changed = $derived(JSON.stringify(form) !== startForm);
	const peopleChanged = $derived(JSON.stringify(allowed.toSorted()) !== startAllowed);
	const dirty = $derived(changed || peopleChanged);

	let errors = $state.raw<TypeError[]>([]);
	let problem = $state(''); // not about one field
	let stale = $state(false);
	let busy = $state(false);
	let said = $state('');
	let asking = $state(false); // to archive
	let leaving = false;
	let root = $state<HTMLElement>();

	const errorAt = (path: string) => errors.find((e) => e.path === path)?.message;
	function touched() {
		problem = said = '';
		stale = false;
	}
	/** The message goes away once its field is edited; the others stay. */
	const fixed = (path: string) => {
		errors = errors.filter((e) => e.path !== path);
		touched();
	};
	const focus = async (id: string) => {
		await tick();
		document.getElementById(id)?.focus();
	};

	let from = $state('');
	async function startFrom() {
		const chosen = from;
		errors = [];
		touched();
		if (!chosen) form = blank();
		else if (chosen.startsWith('contoh:')) form = toForm(EXAMPLES[chosen.slice(7)], true);
		else
			try {
				const v = await api<TypeView>(`${URL}/${chosen}`);
				if (from === chosen) form = { ...toForm(v.definition, true), title: `${v.definition.title} (salinan)` };
			} catch (e) {
				problem = sentence((e as Error).message);
			}
	}

	// Errors point at positions, so they are dropped when the positions change.
	function add(part: Part) {
		const f = newField();
		form[part].push(f);
		touched();
		focus(`x${f.id}`);
	}
	function remove(part: Part, f: FormField) {
		const checks = removeField(form, part, f.id);
		errors = [];
		touched();
		said = `${f.label.trim() || 'Isian baru'} dihapus${checks ? `, beserta ${checks} cek hitungan yang memakainya` : ''}.`;
		focus(`add-${part}`);
	}
	function move(part: Part, i: number, by: 1 | -1) {
		const fields = form[part];
		const f = fields[i];
		[fields[i], fields[i + by]] = [fields[i + by], fields[i]];
		errors = [];
		touched();
		const end = i + by === (by === 1 ? fields.length - 1 : 0);
		focus(`x${f.id}-${(by === 1) !== end ? 'down' : 'up'}`);
	}
	function addCheck(kind: TypeCheck['kind']) {
		const c = newCheck(kind);
		form.checks.push(c);
		touched();
		focus(`c${c.id}-a`);
	}
	function removeCheck(id: number) {
		form.checks = form.checks.filter((c) => c.id !== id);
		errors = [];
		touched();
		focus('add-kali');
	}

	async function restore(version: number) {
		if (dirty && !confirm('Perubahan yang belum disimpan akan diganti. Lanjutkan?')) return;
		try {
			const v = await api<TypeView>(`${URL}/${view!.name}?version=${version}`);
			form = toForm(v.definition);
			errors = [];
			touched();
			said = `Isi versi ${version} sudah dimuat. Simpan untuk memakainya.`;
		} catch (e) {
			problem = sentence((e as Error).message);
		}
	}

	function refuse(e: unknown) {
		const err = e as ApiError;
		errors = err.errors ?? [];
		problem = errors.length ? '' : sentence(err.message);
		stale = err.status === 409;
	}
	async function showErrors() {
		await tick();
		(root?.querySelector<HTMLElement>('[aria-invalid]') ?? root?.querySelector<HTMLElement>('.error[tabindex]'))?.focus();
	}

	async function leave(text: string, trouble = '') {
		leaving = true;
		await session.refresh().catch(() => {}); // the list to upload to follows at the next start otherwise
		[saved.text, saved.problem] = [text, trouble];
		await list();
	}

	async function save(e: SubmitEvent) {
		e.preventDefault();
		if (busy) return;
		touched();
		errors = numberErrors(form);
		if (errors.length) return showErrors();
		busy = true;
		try {
			const definition = toDefinition(form);
			let name = view?.name;
			if (!view) name = (await api<TypeView>(URL, definition)).name;
			else if (changed) await api(`${URL}/${view.name}/versions`, { base_version: view.latest, definition });
			let trouble = '';
			if (peopleChanged)
				try {
					await api(`${URL}/${name}/reviewers`, { usernames: allowed });
				} catch (err) {
					if (view && !changed) throw err;
					trouble = `Validatornya belum diatur: ${(err as Error).message}. Buka lagi jenis dokumen ini untuk mengaturnya.`;
				}
			await leave(`${form.title.trim()} disimpan.${view ? '' : ' Sudah bisa dipilih di Unggah.'}`, trouble);
		} catch (err) {
			refuse(err);
			showErrors();
		} finally {
			busy = false;
		}
	}

	async function archive(active: boolean) {
		busy = true;
		try {
			await api(`${URL}/${view!.name}/archive`, { base_version: view!.latest, active });
			await leave(`${view!.definition.title} ${active ? 'dipakai lagi.' : 'diarsipkan.'}`);
		} catch (err) {
			refuse(err);
		} finally {
			busy = false;
		}
	}

	beforeNavigate((nav) => {
		if (!dirty || leaving) return;
		if (nav.willUnload) nav.cancel(); // the browser asks
		else if (!confirm('Perubahan jenis dokumen ini belum disimpan. Tinggalkan?')) nav.cancel();
	});
</script>

{#snippet message(id: string, text?: string)}
	{#if text}<small class="error" {id}>{text}</small>{/if}
{/snippet}

{#snippet item(f: FormField, part: Part, i: number)}
	{const id = $derived(`x${f.id}`)}
	{const at = $derived(`${part}[${i}]`)}
	{const name = $derived(f.label.trim() || 'isian baru')}
	<li class="item">
		<div class="field">
			<label for={id}>Nama isian</label>
			<input
				{id}
				autocomplete="off"
				bind:value={f.label}
				oninput={() => fixed(`${at}.label`)}
				aria-invalid={errorAt(`${at}.label`) ? 'true' : undefined}
				aria-describedby="{id}-label-why"
			/>
			{@render message(`${id}-label-why`, errorAt(`${at}.label`))}
		</div>
		<div class="field">
			<label for="{id}-type">Jenis isian</label>
			<select id="{id}-type" bind:value={f.type} onchange={touched} disabled={!!f.key} aria-describedby={f.key ? 'locked' : undefined}>
				{#each Object.entries(KINDS) as [k, text] (k)}<option value={k}>{text}</option>{/each}
			</select>
		</div>
		<div class="tools">
			<label class="check"><input type="checkbox" bind:checked={f.required} onchange={touched} />Wajib</label>
			<button type="button" class="btn square bare" id="{id}-up" aria-label="Naikkan {name}" disabled={!i} onclick={() => move(part, i, -1)}><Icon name="naik" /></button>
			<button type="button" class="btn square bare" id="{id}-down" aria-label="Turunkan {name}" disabled={i === form[part].length - 1} onclick={() => move(part, i, 1)}><Icon name="turun" /></button>
			<button type="button" class="btn square bare" aria-label="Hapus {name}" onclick={() => remove(part, f)}><Icon name="hapus" /></button>
		</div>
		{#if f.type === 'pilihan'}
			<div class="more-set">
				<div class="field">
					<label for="{id}-options">Pilihannya, pisahkan dengan koma</label>
					<input id="{id}-options" bind:value={f.options} oninput={() => fixed(`${at}.options`)} aria-invalid={errorAt(`${at}.options`) ? 'true' : undefined} aria-describedby="{id}-options-why" />
					{@render message(`${id}-options-why`, errorAt(`${at}.options`))}
				</div>
				<label class="check">
					<input
						type="checkbox"
						checked={f.outside === 'warning'}
						onchange={(e) => {
							f.outside = e.currentTarget.checked ? 'warning' : 'error';
							touched();
						}}
					/>Boleh nilai lain
				</label>
			</div>
		{:else if f.type === 'kode'}
			<div class="more-set">
				<div class="field">
					<label for="{id}-mask">Pola</label>
					<input id="{id}-mask" autocomplete="off" bind:value={f.mask} oninput={() => fixed(`${at}.mask`)} aria-invalid={errorAt(`${at}.mask`) ? 'true' : undefined} aria-describedby="{id}-mask-hint {id}-mask-why" />
					<small id="{id}-mask-hint">9 untuk angka, A untuk huruf besar. Contoh: REG-9999</small>
					{@render message(`${id}-mask-why`, errorAt(`${at}.mask`))}
				</div>
			</div>
		{:else if f.type === 'angka'}
			<div class="more-set">
				{#each [['min', 'Paling kecil'], ['max', 'Paling besar']] as const as [k, text] (k)}
					<div class="field">
						<label for="{id}-{k}">{text} (boleh kosong)</label>
						<input id="{id}-{k}" inputmode="decimal" autocomplete="off" bind:value={f[k]} oninput={() => fixed(`${at}.${k}`)} aria-invalid={errorAt(`${at}.${k}`) ? 'true' : undefined} aria-describedby="{id}-{k}-why" />
						{@render message(`${id}-${k}-why`, errorAt(`${at}.${k}`))}
					</div>
				{/each}
			</div>
		{/if}
	</li>
{/snippet}

{#snippet part(key: Part, title: string, text: string, button: string)}
	<section class="card" aria-labelledby="{key}-title">
		<h2 id="{key}-title">{title}</h2>
		<p class="muted">{text}</p>
		<ul class="items">
			{#each form[key] as f, i (f.id)}{@render item(f, key, i)}{/each}
		</ul>
		{#if errorAt(key)}<p class="error" tabindex="-1">{errorAt(key)}</p>{/if}
		<button type="button" class="btn" id="add-{key}" onclick={() => add(key)}><Icon name="tambah" />{button}</button>
	</section>
{/snippet}

{#snippet pick(c: FormCheck, i: number, slot: 'a' | 'b' | 'c' | 'd' | 'e', from: Part, name: string, none = 'Pilih isian')}
	{const options = $derived(numbers(form[from]))}
	<select
		id="c{c.id}-{slot}"
		aria-label="{name}, cek {i + 1}"
		value={options.some((f) => f.id === c[slot]) ? c[slot] : 0}
		onchange={(e) => {
			c[slot] = Number(e.currentTarget.value);
			fixed(`checks[${i}]`);
		}}
		aria-invalid={errorAt(`checks[${i}]`) && none === 'Pilih isian' ? 'true' : undefined}
		aria-describedby="c{c.id}-why"
	>
		<option value={0}>{none}</option>
		{#each options as f (f.id)}<option value={f.id}>{f.label}</option>{/each}
	</select>
{/snippet}

<form class="edit" novalidate onsubmit={save} bind:this={root}>
	<div>
		<section class="card" aria-labelledby="basics-title">
			<h2 id="basics-title">Dokumen</h2>
			<p class="muted">Nama ini muncul di Unggah, Data, dan Tinjau.</p>
			<div class="basics">
				{#if !view}
					<div class="field">
						<label for="from">Mulai dari</label>
						<select id="from" bind:value={from} onchange={startFrom}>
							<option value="">Kosong</option>
							{#each Object.entries(EXAMPLES) as [k, d] (k)}<option value="contoh:{k}">Contoh: {d.title}</option>{/each}
							{#each types as t (t.name)}<option value={t.name}>Salin {t.title}</option>{/each}
						</select>
						<small>Mengganti semua isian di bawah.</small>
					</div>
				{/if}
				<div class="field">
					<label for="title">Nama jenis dokumen</label>
					<input id="title" autocomplete="off" bind:value={form.title} oninput={() => fixed('title')} aria-invalid={errorAt('title') ? 'true' : undefined} aria-describedby="title-why" />
					{@render message('title-why', errorAt('title'))}
				</div>
				<div class="field">
					<label for="writing">Isi dokumen</label>
					<select id="writing" bind:value={form.writing} onchange={touched}>
						{#each Object.entries(WRITINGS) as [k, text] (k)}<option value={k}>{text}</option>{/each}
					</select>
				</div>
				<div class="field">
					<label for="hint">Petunjuk untuk model (boleh kosong)</label>
					<textarea id="hint" rows="3" bind:value={form.hint} oninput={() => fixed('hint')} aria-invalid={errorAt('hint') ? 'true' : undefined} aria-describedby="hint-hint hint-why"></textarea>
					<small id="hint-hint">Hal yang tidak terlihat dari nama isiannya, misalnya arti singkatan.</small>
					{@render message('hint-why', errorAt('hint'))}
				</div>
			</div>
		</section>

		{#if view}
			<p class="muted" id="locked">Jenis isian yang sudah disimpan dikunci supaya satu kolom tidak berisi angka dan teks. Untuk menggantinya, hapus isian itu lalu buat yang baru.</p>
		{/if}
		{@render part('head', 'Isian kepala', 'Data yang muncul sekali di setiap halaman.', 'Tambah isian')}
		{@render part('rows', 'Kolom tabel', 'Data yang berulang di setiap baris. Jumlah barisnya mengikuti dokumen.', 'Tambah kolom')}

		<section class="card" aria-labelledby="checks-title">
			<h2 id="checks-title">Cek hitungan</h2>
			<p class="muted">Halaman yang hitungannya tidak cocok menjadi merah, supaya dicek validator. Hanya isian angka dan uang yang bisa dihitung.</p>
			{#each form.checks as c, i (c.id)}
				<div class="rule">
					{#if c.kind === 'kali'}
						{@render pick(c, i, 'a', 'rows', 'Kolom pertama')} × {@render pick(c, i, 'b', 'rows', 'Kolom kedua')} = {@render pick(c, i, 'c', 'rows', 'Kolom hasil')}
					{:else if c.kind === 'jumlah'}
						Jumlah semua {@render pick(c, i, 'a', 'rows', 'Kolom yang dijumlah')} = {@render pick(c, i, 'c', 'head', 'Isian hasil')}
					{:else}
						{@render pick(c, i, 'a', 'head', 'Isian awal')} − {@render pick(c, i, 'b', 'head', 'Pengurang', 'Tidak ada')} + {@render pick(c, i, 'd', 'head', 'Penambah', 'Tidak ada')} + pajak bila belum termasuk {@render pick(c, i, 'e', 'head', 'Pajak bila belum termasuk', 'Tidak ada')} = {@render pick(c, i, 'c', 'head', 'Isian hasil')}
					{/if}
					<button type="button" class="btn square bare" aria-label="Hapus cek {i + 1}" onclick={() => removeCheck(c.id)}><Icon name="hapus" /></button>
					<div class="why-line">{@render message(`c${c.id}-why`, errorAt(`checks[${i}]`))}</div>
				</div>
			{/each}
			{#if errorAt('checks')}<p class="error" tabindex="-1">{errorAt('checks')}</p>{/if}
			<div class="actions-row">
				<button type="button" class="btn" id="add-kali" onclick={() => addCheck('kali')}><Icon name="tambah" />Perkalian per baris</button>
				<button type="button" class="btn" onclick={() => addCheck('jumlah')}><Icon name="tambah" />Jumlah kolom</button>
				<button type="button" class="btn" onclick={() => addCheck('total')}><Icon name="tambah" />Hitungan total</button>
			</div>
		</section>

		<section class="card" aria-labelledby="people-title">
			<h2 id="people-title">Siapa yang boleh mengecek</h2>
			<p class="muted">Admin selalu bisa membuka semua jenis dokumen.</p>
			{#if validators.length}
				<div class="people">
					{#each validators as v (v)}<label class="check"><input type="checkbox" value={v} bind:group={allowed} onchange={touched} />{v}</label>{/each}
				</div>
			{:else}
				<p>Belum ada akun validator. Akun dibuat di server dengan <code>ocr-admin users add</code>.</p>
			{/if}
		</section>

		<TypeTrial
			name={view?.name}
			definition={JSON.stringify(toDefinition(form))}
			valid={() => {
				touched();
				errors = numberErrors(form);
				if (errors.length) showErrors();
				return !errors.length;
			}}
			onrefused={(found) => {
				errors = found;
				showErrors();
			}}
		/>

		{#if view}
			<section class="card" aria-labelledby="history-title">
				<h2 id="history-title">Riwayat versi</h2>
				<ol class="history">
					{#each view.history as h (h.version)}
						<li>
							<strong>Versi {h.version}{h.active ? '' : ', diarsipkan'}</strong>
							<p class="muted">{h.by === 'system' ? 'Isi awal' : h.by}, {dateTime(h.at)}</p>
							{#if h.version === view.latest}<p class="muted">Berlaku sekarang</p>
							{:else}<button type="button" class="link" onclick={() => restore(h.version)}>Muat isinya<span class="visually-hidden"> versi {h.version}</span></button>{/if}
						</li>
					{/each}
				</ol>
			</section>

			<section class="card" aria-labelledby="archive-title">
				<h2 id="archive-title">{view.active ? 'Arsipkan' : 'Pakai lagi'}</h2>
				<p class="muted">
					{view.active
						? 'Tidak muncul lagi di Unggah. Halaman dan datanya tetap ada, dan bisa dipakai lagi kapan saja.'
						: 'Jenis dokumen ini muncul lagi di Unggah.'}
				</p>
				{#if dirty}
					<p>Simpan atau batalkan perubahan dulu.</p>
				{:else if asking}
					<div class="actions-row">
						<button type="button" class="btn primary" id="archive-yes" disabled={busy} onclick={() => archive(false)}>Ya, arsipkan</button>
						<button type="button" class="btn" disabled={busy} onclick={() => (asking = false)}>Batal</button>
					</div>
				{:else}
					<button
						type="button"
						class="btn"
						disabled={busy}
						onclick={() => {
							if (!view.active) return archive(true);
							asking = true;
							focus('archive-yes');
						}}>{view.active ? 'Arsipkan' : 'Pakai lagi'}</button
					>
				{/if}
			</section>
		{/if}

		<div class="save">
			<p class={errors.length || problem ? 'error' : 'muted'} role="status">
				{#if problem}{problem}
				{:else if errors.length}Periksa isian yang ditandai merah.
				{:else if said}{said}
				{:else if dirty}Ada perubahan yang belum disimpan.
				{:else}Belum ada perubahan.{/if}
				{#if stale}<button type="button" class="link" onclick={onreload}>Muat ulang</button>{/if}
			</p>
			<button type="button" class="btn" disabled={busy} onclick={list}>Batal</button>
			<button class="btn primary" disabled={busy || !dirty}>
				{busy ? 'Menyimpan...' : !view ? 'Simpan jenis dokumen' : changed ? `Simpan versi ${count(view.latest + 1)}` : 'Simpan'}
			</button>
		</div>
	</div>
	<TypePreview {form} />
</form>

<style>
	.edit,
	.edit > div {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: var(--gap);
		align-items: start;
	}
	.card > h2 + .muted {
		margin: 2px 0 14px;
	}
	.basics {
		display: grid;
		gap: 14px;
	}
	.items {
		margin: 0;
		padding: 0;
		list-style: none;
	}
	.item {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 8px 10px;
		align-items: start;
		padding: 14px 0;
		border-top: 1px solid var(--line);
	}
	.tools {
		display: flex;
		gap: 6px;
	}
	.check {
		font-weight: 600;
		font-size: 0.9rem;
	}
	.tools .check {
		margin-right: auto;
	}
	.more-set {
		grid-column: 1 / -1;
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));
		gap: 10px;
		align-items: start;
	}
	.more-set .check {
		margin-top: 26px; /* level with the box beside it, not with its label */
	}
	:is(input, select, textarea) {
		scroll-margin: 40px 0 150px; /* label above, the save bar below */
	}
	.rule {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px;
		padding: 12px 0;
		border-top: 1px solid var(--line);
		font-weight: 600;
	}
	.rule select {
		flex: 1 1 128px;
		width: auto;
		min-width: 0;
	}
	.why-line {
		flex-basis: 100%;
		font-weight: 400;
	}
	.why-line:not(:has(small)) {
		display: none;
	}
	.people {
		display: flex;
		flex-wrap: wrap;
		gap: 0 24px;
	}
	.save {
		position: sticky;
		bottom: calc(65px + env(safe-area-inset-bottom, 0px));
		z-index: 4;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 10px;
		padding: 14px var(--pad);
		background: var(--card);
		border-radius: var(--r-card);
		box-shadow: var(--shadow-over);
	}
	.save p {
		flex: 1 1 200px;
	}
	@media (max-width: 767px) {
		.save {
			padding: 10px 14px;
		}
		.save p {
			flex-basis: 100%;
		}
		.save .primary {
			flex: 1;
		}
	}
	@media (min-width: 768px) {
		.save {
			bottom: 14px;
		}
	}
	@container (min-width: 560px) {
		.item {
			grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) auto;
		}
		.tools {
			margin-top: 26px;
		}
	}
	@container (min-width: 900px) {
		.edit {
			grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
		}
	}
</style>
