<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
</script>

<svelte:head><title>{page.status === 404 ? 'Menu tidak ditemukan' : 'Gagal ditampilkan'} - OCR-VLM System</title></svelte:head>

{#if page.status === 404}
	<h1>Menu tidak ditemukan</h1>
	<p>Alamat ini tidak ada di dashboard. <a href={resolve('/')}>Buka Dashboard</a></p>
{:else}
	<h1>Halaman ini gagal ditampilkan</h1>
	<p>Bila dashboard baru saja diperbarui, API dan worker mungkin masih versi lama. Jalankan ulang keduanya, lalu muat ulang halaman.</p>
	<button class="btn" onclick={() => location.reload()}>Muat ulang</button>
{/if}

<style>
	p {
		margin: 10px 0 16px;
	}
</style>
