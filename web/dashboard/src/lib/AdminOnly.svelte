<script lang="ts">
	import type { Snippet } from 'svelte';
	import { session } from './session.svelte';

	let { title, intro, children }: { title: string; intro: string; children: Snippet } = $props();
	const admin = $derived(session.me?.role === 'admin');
</script>

<div class="page-head">
	<div>
		<h1>{title}</h1>
		<p>{admin ? intro : 'Menu ini hanya untuk admin.'}</p>
	</div>
</div>
{#if admin}
	<div class="board"><div class="grid">{@render children()}</div></div>
{/if}
