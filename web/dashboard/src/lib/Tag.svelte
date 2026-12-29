<script lang="ts">
	import Mark from './Mark.svelte';
	import type { Tone } from './text';

	let { text, tone }: { text: string; tone: Tone } = $props();
</script>

<span class="tag {tone}"><Mark {tone} />{text}</span>
