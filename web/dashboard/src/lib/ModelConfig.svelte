<script lang="ts">
	import { onMount } from 'svelte';
	import { api } from './api';
	import { shortName } from './text';
	import type { Config } from './types';

	const NAMES: Record<string, string> = {
		pipeline_mode: 'Cara baca bawaan',
		vlm_base_url: 'Alamat server model VLM',
		vlm_model: 'Model VLM',
		vlm_max_tokens: 'Panjang jawaban maksimal (token)',
		vlm_timeout_s: 'Batas waktu satu panggilan (detik)',
		img_max_side: 'Sisi terpanjang gambar untuk VLM (piksel)',
		ocr_base_url: 'Alamat server model OCR (Pola 2)',
		ocr_model: 'Model OCR (Pola 2)',
		ocr_max_side: 'Sisi terpanjang gambar untuk OCR (piksel)',
		ocr_word_conf: 'Batas keyakinan kata OCR',
		worker_max_jobs: 'Halaman dibaca sekaligus per worker',
		page_timeout_s: 'Batas waktu satu halaman (detik)'
	};
	const PATTERNS = { pola1: 'Pola 1: foto langsung ke skema', pola2: 'Pola 2: OCR dulu, lalu isi skema' };
	const text = (name: string, value: string | number) =>
		name === 'pipeline_mode' ? (PATTERNS[value as keyof typeof PATTERNS] ?? value) : typeof value === 'number' ? value.toLocaleString('id-ID') : value;

	let config = $state.raw<Config>();
	let error = $state('');

	async function load() {
		try {
			config = await api<Config>('/v1/admin/config');
			error = '';
		} catch (e) {
			error = (e as Error).message;
		}
	}
	onMount(() => {
		load();
	});

	const online = $derived(config?.workers.filter((w) => w.online) ?? []);
	// The worker is what reads pages, so a value it does not share with the API is the one in effect.
	const others = (name: string) => online.filter((w) => name in w.config && w.config[name] !== config!.settings[name].value);
	const differs = $derived(config ? Object.keys(config.settings).some((n) => others(n).length) : false);
</script>

<p class="intro">
	Pengaturan yang sedang berlaku. Untuk mengubahnya, sunting <code>/etc/ocr/ocr.env</code> di server, lalu jalankan ulang API dan worker.
</p>

{#if error}
	<p class="notice bad" role="alert">{error}</p>
	<button class="btn" onclick={load}>Coba lagi</button>
{:else if !config}
	<p class="muted">Memuat pengaturan...</p>
{:else}
	{#if differs}
		<p class="notice">Ada worker yang memakai nilai berbeda dari API. Jalankan ulang keduanya supaya sama; halaman dibaca dengan nilai milik worker.</p>
	{:else if !online.length}
		<p class="notice">Tidak ada worker yang berjalan, jadi nilai di bawah hanya milik API.</p>
	{/if}
	<div class="scroll">
		<table>
			<thead><tr><th>Pengaturan</th><th>Nilai</th><th>Asal</th></tr></thead>
			<tbody>
				{#each Object.entries(config.settings) as [name, s] (name)}
					<tr>
						<th scope="row">{NAMES[name] ?? name}</th>
						<td>
							{text(name, s.value)}
							{#each others(name) as w (w.worker_id)}<p class="other">{w.worker_id}: {text(name, w.config[name])}</p>{/each}
						</td>
						<td>{s.source === 'environment' ? 'Diatur lewat' : 'Bawaan, bisa diatur lewat'} <code>{s.env}</code></td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>

	<section aria-labelledby="book-title">
		<h2 id="book-title">Per jenis buku</h2>
		<div class="scroll">
			<table>
				<thead><tr><th>Jenis buku</th><th>Cara baca</th><th>Dibaca dua kali</th></tr></thead>
				<tbody>
					{#each config.profiles as p (p.name)}
						<tr>
							<th scope="row">{shortName(p.project_name)}</th>
							<td>{PATTERNS[p.pipeline]}{p.pipeline_source === 'profile' ? ', diatur di skemanya' : ''}</td>
							<td>{p.self_consistency ? 'Ya, untuk menemukan isian yang meragukan' : 'Tidak'}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>
{/if}

<style>
	.intro,
	.notice {
		margin-bottom: 16px;
	}
	tbody th {
		font-weight: 400;
		color: var(--ink);
		font-size: 1rem;
	}
	td {
		overflow-wrap: anywhere;
	}
	.other {
		color: var(--yellow);
		font-weight: 600;
	}
	section {
		margin-top: 36px;
	}
</style>
