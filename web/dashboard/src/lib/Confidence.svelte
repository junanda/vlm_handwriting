<script lang="ts">
	import { count, wholePercent } from './text';
	import { tip } from './tip.svelte';
	import type { Stats } from './types';

	let { ocr }: { ocr: Stats['ocr_confidence'] } = $props();

	// The limit is a short line across the half circle: centre 100,104, radius 80.
	const angle = $derived(Math.PI * (1 - ocr.limit));
	const point = (r: number) => `${100 + r * Math.cos(angle)} ${104 - r * Math.sin(angle)}`;
	const limit = () => ({
		title: `Batas ragu: ${wholePercent(ocr.limit)}`,
		text: 'Isian yang memuat kata di bawah batas ini ditandai kuning. Admin mengaturnya di halaman Model.'
	});
</script>

<section class="card side-by-side w3 gauge" aria-labelledby="sure-title">
	<div class="card-head"><h2 id="sure-title">Keyakinan OCR</h2></div>
	{#if ocr.mean === null}
		<p>Belum ada data.</p>
		<p class="muted">Angkanya muncul setelah ada halaman yang dibaca dengan Pola 2 (OCR dulu).</p>
	{:else}
		<svg viewBox="0 0 200 118" role="img" aria-label="Rata-rata keyakinan {wholePercent(ocr.mean)}, batas ragu {wholePercent(ocr.limit)}">
			<path class="track" d="M20 104a80 80 0 0 1 160 0" />
			<path
				class="value"
				d="M20 104a80 80 0 0 1 160 0"
				pathLength="100"
				stroke-dasharray="{ocr.mean * 100} 200"
				{@attach tip(() => ({
					title: `Rata-rata keyakinan: ${wholePercent(ocr.mean!)}`,
					text: 'Seberapa yakin model OCR pada setiap kata yang dibacanya. Ini bukan akurasi: model bisa yakin tetapi salah.'
				}))}
			/>
			<path class="limit" d="M{point(68)} L{point(92)}" {@attach tip(limit)} />
			<text x="100" y="92" font-size="34">{wholePercent(ocr.mean)}</text>
			<text class="small" x="100" y="111" font-size="12">rata-rata per kata</text>
		</svg>
		<dl class="rows num">
			<div {@attach tip(limit)}><dt>Batas ragu (garis hitam)</dt><dd>{wholePercent(ocr.limit)}</dd></div>
			<div><dt>Halaman dengan kata ragu</dt><dd>{count(ocr.doubtful_pages)} dari {count(ocr.pages)}</dd></div>
		</dl>
	{/if}
</section>
