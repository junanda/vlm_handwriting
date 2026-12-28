<script lang="ts">
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Log from '#lib/Log.svelte';
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Proses - Dashboard OCR</title></svelte:head>

<AdminOnly title="Log proses"><Log /></AdminOnly>
