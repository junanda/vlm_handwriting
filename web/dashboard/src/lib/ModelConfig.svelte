<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from './api';
	import ModelForm from './ModelForm.svelte';
	import { EDITABLE, NAMES, PATTERNS, valueText, versionName } from './settings';
	import Tag from './Tag.svelte';
	import { dateTime, shortName } from './text';
	import type { Config } from './types';

	const EVERY_MS = 10_000;

	let config = $state.raw<Config>();
	let error = $state('');
	let saved = $state('');
	let asking = $state<number>();
	let restoring = $state(false);
	let restoreError = $state('');

	async function load() {
		try {
			config = await api<Config>('/v1/admin/config');
			error = '';
		} catch (e) {
			error = (e as Error).message;
		}
	}

	/** Which settings each worker uses; the form keeps what is being typed in it. */
	async function refreshWorkers() {
		if (document.hidden || !config) return;
		const now = await api<Config>('/v1/admin/config').catch(() => undefined);
		if (now && config) config = now.latest === config.latest ? now : { ...config, workers: now.workers, history: now.history };
		newest = now?.latest ?? newest;
	}
	let newest = $state(0);

	onMount(() => {
		load();
		const timer = setInterval(refreshWorkers, EVERY_MS);
		return () => clearInterval(timer);
	});

	function use(c: Config) {
		config = c;
		newest = c.latest;
		asking = undefined;
		saved = `Versi ${c.latest} disimpan dan dipakai mulai halaman berikutnya.`;
	}

	async function restore(version: number) {
		restoring = true;
		restoreError = '';
		try {
			use(await api<Config>('/v1/admin/config', { base_version: config!.latest, restore: version }, 'PUT'));
		} catch (e) {
			restoreError = (e as Error).message;
		} finally {
			restoring = false;
		}
	}

	const current = $derived(config?.history.find((h) => h.version === config!.version));
	const online = $derived(config?.workers.filter((w) => w.online) ?? []);
	const old = $derived(online.filter((w) => w.config.config_version === undefined));
	// Comparing makes sense only once a worker has seen the version shown here.
	const others = (name: string) =>
		online.filter((w) => w.config.config_version === config!.version && name in w.config && w.config[name] !== config!.settings[name].value);
	const differs = $derived(config ? Object.keys(config.settings).filter((n) => others(n).length) : []);
	const fixed = $derived(config ? Object.entries(config.settings).filter(([n]) => !(EDITABLE as readonly string[]).includes(n)) : []);
	const ownPattern = $derived(config?.profiles.filter((p) => p.pipeline_source === 'profile') ?? []);
</script>

{#snippet restoreButton(version: number)}
	{#if asking === version}
		<div class="ask">
			<button class="btn primary" disabled={restoring} onclick={() => restore(version)}>Ya, pakai {versionName(version)}</button>
			<button class="btn" disabled={restoring} onclick={() => (asking = undefined)}>Batal</button>
		</div>
		{#if restoreError}<p class="error" role="alert">{restoreError}</p>{/if}
	{:else}
		<button
			class="link"
			onclick={() => {
				asking = version;
				restoreError = '';
			}}>Pakai lagi<span class="visually-hidden"> {versionName(version)}</span></button
		>
	{/if}
{/snippet}

{#if error}
	<p class="notice bad" role="alert">{error}</p>
	<button class="btn" onclick={load}>Coba lagi</button>
{:else if !config}
	<p class="muted">Memuat pengaturan...</p>
{:else}
	<div class="intro">
	<p>
		{#if current && !config.problem}
			Yang berlaku sekarang: <strong>versi {current.version}</strong>, disimpan {current.by} pada {dateTime(current.at)}{current.environment
				? ', mengikuti pengaturan server'
				: ''}.
		{:else}
			Yang berlaku sekarang: <strong>pengaturan server</strong>{config.problem ? '' : ', belum pernah diubah dari dashboard'}.
		{/if}
	</p>
	<div role="status">
		{#if saved}<p class="saved">{saved}</p>{/if}
		{#if newest > config.latest}
			<p class="notice">Admin lain baru saja menyimpan versi {newest}. <button class="link" onclick={load}>Muat ulang pengaturan</button></p>
		{/if}
		{#if config.problem}<p class="notice bad">{config.problem} Halaman dibaca dengan pengaturan server.</p>{/if}
		{#each old as w (w.worker_id)}
			<p class="notice bad">Worker {w.worker_id} masih versi lama dan mengabaikan pengaturan dari dashboard. Jalankan ulang worker itu.</p>
		{/each}
		{#if differs.length}
			<p class="notice">
				Ada worker yang memakai nilai berbeda dari API untuk: {differs.map((n) => NAMES[n] ?? n).join(', ')}. Samakan
				<code>/etc/ocr/ocr.env</code> keduanya, lalu jalankan ulang.
			</p>
		{/if}
		{#if !online.length}<p class="notice">Tidak ada worker yang berjalan, jadi halaman tidak dibaca dan pengaturan tidak bisa diuji.</p>{/if}
	</div>

	</div>

	{#key config.latest}
		<ModelForm
			{config}
			onsaved={use}
			onreload={() => {
				config = undefined;
				load();
			}}
		/>
	{/key}

	<section class="card w4" aria-labelledby="history-title">
		<h2 id="history-title">Riwayat</h2>
		{#if config.history.length}
			<ol class="history">
				{#each config.history as h (h.version)}
					<li>
						<strong>Versi {h.version}</strong>
						{#if h.environment}<p>Kembali mengikuti pengaturan server</p>{:else if h.restored_from}<p>Kembali ke versi {h.restored_from}</p>{/if}
						{#each Object.entries(h.changes) as [name, [from, to]] (name)}
							<p>{NAMES[name] ?? name}: {valueText(name, from)} menjadi <strong>{valueText(name, to)}</strong></p>
						{/each}
						<p class="muted">{h.by}, {dateTime(h.at)}</p>
						{#if h.version === config.version}
							<Tag tone="green" text="Berlaku sekarang" />
						{:else if !h.environment}
							{@render restoreButton(h.version)}
						{/if}
					</li>
				{/each}
				{#if !current?.environment}
					<li>
						<strong>Pengaturan bawaan server</strong>
						<p class="muted"><code>/etc/ocr/ocr.env</code></p>
						{@render restoreButton(0)}
					</li>
				{/if}
			</ol>
		{:else}
			<p class="muted">Belum ada perubahan dari dashboard. Setiap perubahan yang disimpan tercatat di sini dan bisa dipakai lagi.</p>
		{/if}
	</section>

	<section class="card w5" aria-labelledby="book-title">
		<h2 id="book-title">Per jenis dokumen</h2>
		{#if ownPattern.length}<p class="muted">Cara baca yang diatur di jenis dokumennya sendiri tidak ikut berubah dari sini.</p>{/if}
		<div class="scroll">
			<table>
				<thead><tr><th>Jenis dokumen</th><th>Cara baca</th><th>Dibaca dua kali</th></tr></thead>
				<tbody>
					{#each config.profiles as p (p.name)}
						<tr>
							<th scope="row">{shortName(p.project_name)}</th>
							<td>{PATTERNS[p.pipeline]}{p.pipeline_source === 'profile' ? ', diatur di jenis dokumennya' : ''}</td>
							<td>{p.self_consistency ? 'Ya, untuk menemukan isian yang meragukan' : 'Tidak'}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	<section class="card w7" aria-labelledby="fixed-title">
		<h2 id="fixed-title">Hanya bisa diubah di server</h2>
		<p class="muted">Sunting <code>/etc/ocr/ocr.env</code>, lalu jalankan ulang API dan worker.</p>
		<div class="scroll">
			<table>
				<thead><tr><th>Pengaturan</th><th>Nilai</th><th>Asal</th></tr></thead>
				<tbody>
					{#each fixed as [name, s] (name)}
						<tr>
							<th scope="row">{NAMES[name] ?? name}</th>
							<td>
								{valueText(name, s.value)}
								{#each others(name) as w (w.worker_id)}<p class="other">{w.worker_id}: {valueText(name, w.config[name])}</p>{/each}
							</td>
							<td>{s.source === 'environment' ? 'Diatur lewat' : 'Bawaan, bisa diatur lewat'} <code>{s.env}</code></td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>
{/if}

<style>
	.intro,
	[role='status'] {
		display: grid;
		gap: 10px;
	}
	[role='status']:not(:has(p)) {
		display: none;
	}
	.saved {
		color: var(--green);
		font-weight: 600;
	}
	h2 {
		margin-bottom: 12px;
	}
	li {
		overflow-wrap: anywhere;
	}
	/* Names of settings stay in one piece; the table scrolls when they do not fit. */
	td code {
		overflow-wrap: normal;
	}
	tbody th {
		font-weight: 400;
		color: var(--ink);
		font-size: 1rem;
	}
	tbody :is(th, td) {
		vertical-align: top;
	}
	.ask {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
	}
	.other {
		color: var(--yellow);
		font-weight: 600;
	}
</style>
