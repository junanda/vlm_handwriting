<script lang="ts">
	import AdminOnly from '#lib/AdminOnly.svelte';
	import { live } from '#lib/live.svelte.ts';
	import ModelConfig from '#lib/ModelConfig.svelte';
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Model - Dashboard OCR</title></svelte:head>

<AdminOnly title="Model"><ModelConfig /></AdminOnly>
