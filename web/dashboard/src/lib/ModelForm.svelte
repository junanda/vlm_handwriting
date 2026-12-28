<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import { api } from './api';
	import ConfigTest from './ConfigTest.svelte';
	import { EDITABLE, NAMES, PATTERNS, valuesOf, valueText } from './settings';
	import type { Config, ModelServer } from './types';

	let { config, onsaved, onreload }: { config: Config; onsaved: (c: Config) => void; onreload: () => void } = $props();

	// The parent makes a new form for every version, so the starting values never change under the user.
	const start = untrack(() => valuesOf(config));
	const draft = $state({ ...start });
	const changed = $derived(EDITABLE.filter((k) => draft[k] !== start[k]));

	let servers = $state.raw<ModelServer[]>();
	let serversError = $state('');
	let form: HTMLFormElement;
	let saving = $state(false);
	let error = $state('');
	let tested = $state('');
	const untested = $derived(tested !== JSON.stringify(draft));

	async function loadServers() {
		serversError = '';
		try {
			servers = await api<ModelServer[]>('/v1/admin/config/servers');
		} catch (e) {
			serversError = (e as Error).message;
		}
	}
	onMount(() => {
		loadServers();
	});

	const offered = (url: string) => servers?.find((s) => s.url === url)?.models;
	/** The value in use stays selectable while its server does not answer. */
	const models = (url: string, current: string) => [...new Set([...(offered(url) ?? []), current])].filter(Boolean);

	function pickServer(kind: 'vlm' | 'ocr', url: string) {
		draft[`${kind}_base_url`] = url;
		const list = offered(url) ?? [];
		if (!list.includes(draft[`${kind}_model`])) draft[`${kind}_model`] = list.length === 1 ? list[0] : '';
	}

	async function save(e: SubmitEvent) {
		e.preventDefault();
		saving = true;
		error = '';
		try {
			onsaved(await api<Config>('/v1/admin/config', { base_version: config.latest, settings: draft }, 'PUT'));
		} catch (err) {
			error = (err as Error).message;
			saving = false;
		}
	}
</script>

{#snippet hint(name: (typeof EDITABLE)[number], text = '')}
	<div id="{name}-hint">
		{#if text}<small>{text}</small>{/if}
		{#if draft[name] !== start[name]}<small class="before">Sekarang: {valueText(name, start[name])}</small>{/if}
	</div>
{/snippet}

{#snippet stage(kind: 'vlm' | 'ocr', url: string)}
	{#if servers && servers.length > 1}
		<div class="field">
			<label for="{kind}_base_url">{NAMES[`${kind}_base_url`]}</label>
			<select id="{kind}_base_url" aria-describedby="{kind}_base_url-hint" value={url} onchange={(e) => pickServer(kind, e.currentTarget.value)}>
				{#each servers as s (s.url)}<option value={s.url}>{s.url}{s.models ? '' : ' (tidak menjawab)'}</option>{/each}
			</select>
			{@render hint(`${kind}_base_url`)}
		</div>
	{/if}
	<div class="field">
		<label for="{kind}_model">{NAMES[`${kind}_model`]}</label>
		<select id="{kind}_model" aria-describedby="{kind}_model-hint" bind:value={draft[`${kind}_model`]} required>
			{#if !draft[`${kind}_model`]}<option value="">Pilih model</option>{/if}
			{#each models(url, draft[`${kind}_model`]) as m (m)}<option>{m}</option>{/each}
		</select>
		{@render hint(`${kind}_model`, servers && !offered(url) ? 'Server ini tidak menjawab, jadi daftar modelnya tidak bisa diambil.' : '')}
	</div>
{/snippet}

{#snippet number(name: 'img_max_side' | 'ocr_max_side' | 'ocr_word_conf', min: number, max: number, step: number, text = '')}
	<div class="field">
		<label for={name}>{NAMES[name]}</label>
		<input id={name} aria-describedby="{name}-hint" type="number" {min} {max} {step} required bind:value={draft[name]} />
		{@render hint(name, text)}
	</div>
{/snippet}

<form bind:this={form} onsubmit={save}>
	<fieldset>
		<legend>{NAMES.pipeline_mode}</legend>
		{#each Object.entries(PATTERNS) as [value, name] (value)}
			<label class="radio"><input type="radio" name="pipeline_mode" {value} bind:group={draft.pipeline_mode} /> {name}</label>
		{/each}
	</fieldset>
	<fieldset class="grid">
		<legend>Model VLM</legend>
		{@render stage('vlm', draft.vlm_base_url)}
		{@render number('img_max_side', 512, 4096, 1)}
	</fieldset>
	<fieldset class="grid">
		<legend>Model OCR, hanya dipakai di Pola 2</legend>
		{@render stage('ocr', draft.ocr_base_url)}
		{@render number('ocr_max_side', 512, 4096, 1)}
		{@render number('ocr_word_conf', 0, 1, 0.01, '0 sampai 1. Isian dengan kata di bawah batas ini ditandai untuk dicek.')}
	</fieldset>
	{#if serversError}
		<p class="error" role="alert">
			Daftar model tidak bisa diambil: {serversError} <button type="button" class="link" onclick={loadServers}>Coba lagi</button>
		</p>
	{/if}

	{#if changed.length}
		<ConfigTest settings={draft} valid={() => form.reportValidity()} ontested={(s) => (tested = s)} />
		<div class="save">
			<button class="btn primary" disabled={saving}>{saving ? 'Menyimpan...' : 'Simpan dan pakai'}</button>
			<button type="button" class="btn" disabled={saving} onclick={() => Object.assign(draft, start)}>Batalkan perubahan</button>
			<p>
				{changed.length} pengaturan berubah{untested ? ' dan belum diuji' : ', sudah diuji'}. Berlaku mulai halaman berikutnya, tanpa menjalankan
				ulang worker.
			</p>
		</div>
		{#if error}
			<p class="error" role="alert">{error} <button type="button" class="link" onclick={onreload}>Muat ulang pengaturan</button></p>
		{/if}
	{/if}
</form>

<style>
	form {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 20px;
	}
	fieldset {
		margin: 0;
		padding: 0;
		border: 0;
		min-width: 0;
	}
	legend {
		padding: 0;
		margin-bottom: 8px;
		font-weight: 700;
	}
	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr));
		gap: 14px 20px;
		align-items: start;
	}
	.field {
		display: grid;
		gap: 4px;
		min-width: 0;
		font-size: 0.9rem;
	}
	.field :is(input, select) {
		font-size: 1rem;
	}
	.radio {
		display: flex;
		align-items: center;
		gap: 10px;
		min-height: 44px;
		font-size: 1rem;
	}
	.radio input {
		width: 20px;
		min-height: 20px;
		margin: 0;
		accent-color: var(--accent);
	}
	small {
		display: block;
		color: var(--muted);
		overflow-wrap: anywhere;
	}
	.before {
		color: var(--yellow);
		font-weight: 600;
	}
	.save {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 10px;
	}
	.save p {
		flex: 1 1 280px;
	}
</style>
