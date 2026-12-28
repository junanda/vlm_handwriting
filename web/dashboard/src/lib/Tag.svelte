<script lang="ts">
	import type { Tone } from './text';

	let { text, tone }: { text: string; tone: Tone } = $props();
</script>

<span class={tone}>{text}</span>

<style>
	span {
		font-weight: 600;
		font-size: 0.9rem;
	}
	/* The dot repeats the gate colour that the text names. */
	span:not(.plain)::before {
		content: '';
		display: inline-block;
		width: 9px;
		height: 9px;
		margin-right: 6px;
		border-radius: 50%;
		background: currentColor;
	}
	.plain {
		color: var(--muted);
	}
	.green {
		color: var(--green);
	}
	.yellow {
		color: var(--yellow);
	}
	.red {
		color: var(--red);
	}
</style>
