<script lang="ts">
	import Mark from './Mark.svelte';
	import { tips } from './tip.svelte';

	const EDGE = 10;
	let box = $state<HTMLDivElement>();
	let at = $state({ x: 0, y: 0 });
	const content = $derived(tips.shown?.content(tips.shown.hot));

	$effect(() => {
		// Quiets the other colours in every chart (theme.css).
		if (tips.shown?.hot) document.body.dataset.hot = tips.shown.hot;
		return () => delete document.body.dataset.hot;
	});

	function place() {
		if (!tips.shown || !box || !content) return;
		const r = tips.shown.el.getBoundingClientRect();
		if (r.bottom < 0 || r.top > innerHeight) return tips.hide();
		const [w, h] = [box.offsetWidth, box.offsetHeight];
		if (tips.shown.beside && innerWidth >= 768) {
			at = {
				x: r.right + w + 2 * EDGE < innerWidth ? r.right + EDGE : r.left - w - EDGE,
				y: Math.max(EDGE, Math.min(innerHeight - h - EDGE, r.top + r.height / 2 - h / 2))
			};
		} else {
			at = {
				x: Math.max(EDGE, Math.min(innerWidth - w - EDGE, r.left + r.width / 2 - w / 2)),
				y: r.top - h - EDGE > 8 ? r.top - h - EDGE : Math.min(innerHeight - h - EDGE, r.bottom + EDGE)
			};
		}
	}
	$effect(place);
</script>

<svelte:window
	onscroll={place}
	onresize={place}
	onkeydown={(e) => e.key === 'Escape' && tips.hide()}
	onpointerdown={(e) => {
		if (!tips.shown?.el.contains(e.target as Node)) tips.hide();
	}}
/>

{#if content}
	<div class="tip" bind:this={box} style:left="{at.x}px" style:top="{at.y}px">
		<strong>{content.title}</strong>
		{content.text ?? ''}
		{#if content.rows}
			<ul>
				{#each content.rows as r (r.tone)}
					<li class={{ dim: r.dim }}>
						<Mark tone={r.tone} /><b>{r.name}</b><b>{r.value}</b>
						{#if r.text}<span>{r.text}</span>{/if}
					</li>
				{/each}
			</ul>
		{/if}
		{#if content.foot}<p>{content.foot}</p>{/if}
	</div>
{/if}

<style>
	p {
		margin-top: 8px;
		color: #cdd5e6;
	}
</style>
