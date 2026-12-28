<script lang="ts">
	import type { Snippet } from 'svelte';
	import { session } from './session.svelte';

	let { title, children }: { title: string; children: Snippet } = $props();
</script>

<h1>{title}</h1>
{#if session.me?.role === 'admin'}
	{@render children()}
{:else}
	<p>Menu ini hanya untuk admin.</p>
{/if}

<style>
	h1 {
		margin-bottom: 16px;
	}
</style>
