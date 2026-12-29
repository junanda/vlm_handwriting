<script lang="ts">
	import type { Snippet } from 'svelte';
	import Icon from './Icon.svelte';

	/** What a list shows when it is empty: that it is, and what fills it. */
	let { icon, title, text, children }: { icon: string; title: string; text: string; children?: Snippet } = $props();
</script>

<div class="nothing">
	<span class="badge"><Icon name={icon} /></span>
	<strong>{title}</strong>
	<p class="muted">{text}</p>
	{@render children?.()}
</div>
