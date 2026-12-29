<script lang="ts">
	import { notify } from './notify.svelte';
</script>

<div class="row">
	{#if notify.browser === 'on'}
		<p>Notifikasi browser aktif selama dashboard terbuka di sebuah tab.</p>
		<button class="link" onclick={() => notify.turnOff()}>Matikan</button>
	{:else if notify.browser === 'off'}
		<p>Beri tahu saya lewat notifikasi browser saat tab lain sedang dibuka.</p>
		<button class="btn" onclick={() => notify.turnOn()}>Nyalakan notifikasi</button>
	{:else if notify.browser === 'blocked'}
		<p class="muted">Notifikasi diblokir untuk situs ini. Izinkan lewat pengaturan situs di browser, lalu muat ulang halaman.</p>
	{:else}
		<p class="muted">Notifikasi browser butuh alamat HTTPS dan browser yang mendukungnya.</p>
	{/if}
	{#if notify.problem}<p class="error" role="alert">{notify.problem}</p>{/if}
</div>

<style>
	.row {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 4px 16px;
		margin-top: 12px;
		padding-top: 12px;
		font-size: 0.93rem;
		border-top: 1px solid var(--line);
	}
</style>
