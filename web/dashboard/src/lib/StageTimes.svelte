<script lang="ts">
	import { followStats } from './stats.svelte';
	import { duration, seconds, STAGES } from './text';
	import { tip } from './tip.svelte';

	const EXPLAIN: Record<string, string> = {
		ocr: 'Model OCR mengubah tulisan di foto menjadi teks.',
		map: 'Model VLM memindahkan teks ke isian yang sesuai jenis dokumennya.',
		read: 'Model VLM membaca foto dan langsung mengisi data.',
		compare: 'Dibaca sekali lagi untuk menemukan isian yang hasilnya berbeda.',
		validate: 'Memeriksa format jam, tanggal, dan nilai yang diperbolehkan.',
		locate: 'Mencari letak isian di foto. Dikerjakan sesudah hasilnya tersimpan.'
	};

	const stats = followStats();
	const steps = $derived(stats.data?.stages.filter((s) => s.stage !== 'waiting') ?? []);
	const waiting = $derived(stats.data?.stages.find((s) => s.stage === 'waiting')?.seconds);
	const longest = $derived(Math.max(0.001, ...steps.map((s) => s.seconds)));
</script>

<section class="card w6" aria-labelledby="times-title">
	<div class="card-head">
		<h2 id="times-title">Lama tiap tahap</h2>
		<p class="muted">rata-rata 7 hari</p>
	</div>
	{#if steps.length}
		<div class="durations num">
			{#each steps as s (s.stage)}
				<button {@attach tip(() => ({ title: `${STAGES[s.stage]}: ${seconds(s.seconds)}`, text: EXPLAIN[s.stage] }))}>
					<span>{STAGES[s.stage]}</span><i style:width="{(s.seconds / longest) * 100}%"></i><b>{seconds(s.seconds)}</b>
				</button>
			{/each}
		</div>
	{:else if stats.error}
		<p class="error" role="alert">{stats.error} <button class="link" onclick={stats.load}>Coba lagi</button></p>
	{:else}
		<p class="muted">{stats.data ? 'Belum ada halaman yang dibaca dalam 7 hari terakhir.' : 'Menghitung...'}</p>
	{/if}
	{#if waiting !== undefined}<p class="muted">Sebelum dibaca, halaman menunggu giliran rata-rata {duration(waiting)}.</p>{/if}
</section>

<style>
	.durations + p {
		margin-top: 12px;
	}
</style>
