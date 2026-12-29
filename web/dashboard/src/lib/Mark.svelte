<script lang="ts">
	import type { Tone } from './text';

	let { tone }: { tone: Tone } = $props();
</script>

<svg class="mark {tone}" aria-hidden="true"><use href="#m-{tone}" /></svg>
