<script lang="ts">
	import { onMount } from 'svelte';

	let { src, alt }: { src: string; alt: string } = $props();

	let stage = $state<HTMLDivElement>();
	let box = $state({ w: 0, h: 0 });
	let photo = $state({ w: 0, h: 0 });
	let turn = $state(0); // degrees
	let zoom = $state(1); // 1: the whole photo fits
	let pan = $state({ x: 0, y: 0 }); // from the centre
	let problem = $state('');
	let drag: { x: number; y: number } | undefined;

	const fit = $derived.by(() => {
		const [w, h] = turn % 180 ? [photo.h, photo.w] : [photo.w, photo.h];
		return w ? Math.min(box.w / w, box.h / h) : 0;
	});

	onMount(() => {
		const el = stage!;
		const size = new ResizeObserver(() => (box = { w: el.clientWidth, h: el.clientHeight }));
		size.observe(el);
		// Svelte adds wheel listeners as passive, which cannot stop the page from scrolling.
		el.addEventListener('wheel', wheel, { passive: false });
		return () => {
			size.disconnect();
			el.removeEventListener('wheel', wheel);
		};
	});

	function zoomBy(factor: number, x = 0, y = 0) {
		const next = Math.min(12, Math.max(1, zoom * factor));
		const k = next / zoom;
		pan = next === 1 ? { x: 0, y: 0 } : { x: x - (x - pan.x) * k, y: y - (y - pan.y) * k };
		zoom = next;
	}

	function wheel(e: WheelEvent) {
		if (zoom === 1 && e.deltaY > 0) return; // nothing to zoom out: let the page scroll
		e.preventDefault();
		const r = stage!.getBoundingClientRect();
		zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2);
	}

	function reset() {
		zoom = 1;
		pan = { x: 0, y: 0 };
	}

	function down(e: PointerEvent) {
		if (zoom === 1) return;
		drag = { x: e.clientX - pan.x, y: e.clientY - pan.y };
		stage!.setPointerCapture(e.pointerId);
	}

	function key(e: KeyboardEvent) {
		const step = 60;
		const moves: Record<string, [number, number]> = {
			ArrowLeft: [step, 0],
			ArrowRight: [-step, 0],
			ArrowUp: [0, step],
			ArrowDown: [0, -step]
		};
		const move = moves[e.key];
		if (e.key === '+' || e.key === '=') zoomBy(1.4);
		else if (e.key === '-') zoomBy(1 / 1.4);
		else if (move && zoom > 1) pan = { x: pan.x + move[0], y: pan.y + move[1] };
		else return;
		e.preventDefault();
	}
</script>

<div class="tools">
	<button class="btn" onclick={() => zoomBy(1.4)} disabled={!!problem}>Perbesar</button>
	<button class="btn" onclick={() => zoomBy(1 / 1.4)} disabled={zoom === 1}>Perkecil</button>
	<button class="btn" onclick={() => ((turn = (turn + 90) % 360), reset())} disabled={!!problem}>Putar</button>
	<button class="btn" onclick={reset} disabled={zoom === 1}>Pas layar</button>
</div>
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
	class={['stage', { zoomed: zoom > 1 }]}
	bind:this={stage}
	role="group"
	aria-label="Foto halaman. Tombol plus dan minus untuk zoom, panah untuk menggeser."
	tabindex="0"
	onpointerdown={down}
	onpointermove={(e) => drag && (pan = { x: e.clientX - drag.x, y: e.clientY - drag.y })}
	onpointerup={() => (drag = undefined)}
	onpointercancel={() => (drag = undefined)}
	onkeydown={key}
>
	{#if problem}
		<p>{problem}</p>
	{:else}
		<img
			{src}
			{alt}
			draggable="false"
			onload={(e) => {
				const img = e.currentTarget as HTMLImageElement;
				photo = { w: img.naturalWidth, h: img.naturalHeight };
			}}
			onerror={() => (problem = 'Foto tidak bisa dimuat dari server.')}
			style:transform="translate(-50%, -50%) translate({pan.x}px, {pan.y}px) scale({fit * zoom}) rotate({turn}deg)"
			style:visibility={fit ? 'visible' : 'hidden'}
		/>
	{/if}
</div>

<style>
	.tools {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-bottom: 8px;
	}
	.tools .btn {
		min-height: 40px;
		padding: 4px 12px;
		font-size: 0.9rem;
		font-weight: 500;
	}
	.stage {
		position: relative;
		flex: 1;
		min-height: 320px;
		overflow: hidden;
		background: #e6e1d5;
		border-radius: 6px;
		touch-action: pan-y;
	}
	.zoomed {
		cursor: grab;
		touch-action: none;
	}
	.zoomed:active {
		cursor: grabbing;
	}
	img {
		position: absolute;
		left: 50%;
		top: 50%;
		max-width: none;
		user-select: none;
	}
	p {
		position: absolute;
		inset: 0;
		margin: auto;
		height: fit-content;
		padding: 16px;
		text-align: center;
	}
</style>
