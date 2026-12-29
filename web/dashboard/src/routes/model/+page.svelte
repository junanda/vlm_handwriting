<script lang="ts">
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { live } from '#lib/live.svelte.ts';
	import ModelConfig from '#lib/ModelConfig.svelte';
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Model - OCR-VLM System</title></svelte:head>

<AdminOnly title="Model" intro="Model yang membaca foto dan caranya membaca. Perubahan berlaku mulai halaman berikutnya."><ModelConfig /></AdminOnly>
