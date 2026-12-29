<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import type { Spot } from './boxes';
	import Icon from './Icon.svelte';
	import type { Box } from './types';

	let {
		src,
		alt,
		spots = [],
		at,
		near,
		onpick,
		all = false,
		note = ''
	}: {
		src: string;
		alt: string;
		/** Fields to mark on the photo. */
		spots?: Spot[];
		/** The field in use. A new object moves the photo to it, also when the field is the same. */
		at?: { place: string };
		/** Where to look when the field in use has no box. Drawn as a band, not as a box. */
		near?: { box: Box; label: string };
		onpick?: (place: string) => void;
		/** Start with every box, not only those of fields that need a look. */
		all?: boolean;
		/** Shown where the meaning of the lines goes. */
		note?: string;
	} = $props();

	let every = $state(untrack(() => all));
	const shown = $derived(spots.filter((s) => every || s.kind !== 'plain' || s.place === at?.place));

	let stage = $state<HTMLDivElement>();
	let box = $state({ w: 0, h: 0 });
	let photo = $state({ w: 0, h: 0 });
	let turn = $state(0); // degrees
	let zoom = $state(1); // 1: the whole photo fits
	let pan = $state({ x: 0, y: 0 }); // from the centre
	let problem = $state('');
	let drag: { x: number; y: number; moved: boolean } | undefined;

	const fit = $derived.by(() => {
		const [w, h] = turn % 180 ? [photo.h, photo.w] : [photo.w, photo.h];
		return w ? Math.min(box.w / w, box.h / h) : 0;
	});

	// Boxes are placed on the screen instead of being scaled with the photo, so their lines stay equally thick.
	/** Position on the screen, from the middle of the photo. */
	function turned(x: number, y: number, scale: number): [number, number] {
		const [dx, dy] = [(x - 0.5) * photo.w * scale, (y - 0.5) * photo.h * scale];
		return turn === 90 ? [-dy, dx] : turn === 180 ? [-dx, -dy] : turn === 270 ? [dy, -dx] : [dx, dy];
	}
	function place([x1, y1, x2, y2]: Box, scale: number) {
		const [ax, ay] = turned(x1, y1, scale);
		const [bx, by] = turned(x2, y2, scale);
		return { x: Math.min(ax, bx), y: Math.min(ay, by), w: Math.abs(bx - ax), h: Math.abs(by - ay) };
	}

	const target = $derived(at && spots.find((s) => s.place === at?.place)?.box);
	const area = $derived(target ? undefined : near?.box);
	const ready = $derived(fit > 0);
	$effect(() => {
		void [at, turn];
		if (!ready) return;
		if (target) show(target);
		else if (area) show(area, 0.95);
	});
	/** Brings a box to the middle, large enough to read and with some of its surroundings. */
	function show(b: Box, width = 0.6) {
		untrack(() => {
			const full = place(b, fit);
			zoom = Math.min(4, Math.max(1, Math.min((box.w * width) / full.w, (box.h * 0.3) / full.h)));
			const { x, y, w, h } = place(b, fit * zoom);
			const [pw, ph] = turn % 180 ? [photo.h, photo.w] : [photo.w, photo.h];
			const within = (v: number, size: number, room: number) => {
				const most = Math.max(0, (size * fit * zoom - room) / 2);
				return Math.min(most, Math.max(-most, v));
			};
			pan = { x: within(-x - w / 2, pw, box.w), y: within(-y - h / 2, ph, box.h) };
		});
	}

	/** On a small photo the areas that react to a finger overlap; the box closest to it is meant. */
	function nearest(e: MouseEvent): string {
		const edge = stage!.getBoundingClientRect();
		const x = e.clientX - edge.left - box.w / 2 - pan.x;
		const y = e.clientY - edge.top - box.h / 2 - pan.y;
		const away = (s: Spot) => {
			const r = place(s.box, fit * zoom);
			const outside = Math.hypot(Math.max(r.x - x, 0, x - r.x - r.w), Math.max(r.y - y, 0, y - r.y - r.h));
			return outside * 1000 + Math.hypot(r.x + r.w / 2 - x, r.y + r.h / 2 - y); // inside several: the closest middle
		};
		return shown.reduce((a, b) => (away(b) < away(a) ? b : a)).place;
	}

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
		drag = { x: e.clientX - pan.x, y: e.clientY - pan.y, moved: false };
	}

	function move(e: PointerEvent) {
		if (!drag) return;
		const next = { x: e.clientX - drag.x, y: e.clientY - drag.y };
		if (!drag.moved) {
			if (Math.hypot(next.x - pan.x, next.y - pan.y) < 5) return; // still a click, maybe on a box
			drag.moved = true;
			stage!.setPointerCapture(e.pointerId);
		}
		pan = next;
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

{#snippet tool(name: string, icon: string, run: () => void, disabled: boolean)}
	<button class="btn square" title={name} aria-label={name} onclick={run} {disabled}><Icon name={icon} /></button>
{/snippet}

<div class="tools">
	{@render tool('Perbesar', 'tambah', () => zoomBy(1.4), !!problem)}
	{@render tool('Perkecil', 'kurang', () => zoomBy(1 / 1.4), zoom === 1)}
	{@render tool('Putar', 'putar', () => ((turn = (turn + 90) % 360), reset()), !!problem)}
	{@render tool('Pas layar', 'pas', reset, zoom === 1)}
	{#if spots.length}
		<button class="btn all" aria-pressed={every} title="Tampilkan kotak semua isian" onclick={() => (every = !every)}>
			<Icon name="mata" /><span>Semua kotak</span>
		</button>
	{/if}
</div>
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
	class={['viewer', { zoomed: zoom > 1 }]}
	bind:this={stage}
	role="group"
	aria-label="Foto halaman. Tombol plus dan minus untuk zoom, panah untuk menggeser."
	tabindex="0"
	onpointerdown={down}
	onpointermove={move}
	onpointerup={() => (drag = undefined)}
	onpointercancel={() => (drag = undefined)}
	onpointerleave={() => drag && !drag.moved && (drag = undefined)}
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
		{#if ready && near && area}
			{const r = $derived(place([0, area[1], 1, area[3]], fit * zoom))}
			<div
				class="band"
				style:left="{box.w / 2 + pan.x + r.x}px"
				style:top="{box.h / 2 + pan.y + r.y - 6}px"
				style:width="{r.w}px"
				style:height="{r.h + 12}px"
			></div>
			<p class="where">{near.label}</p>
		{/if}
		{#if ready}
			{#each shown as s (s.place)}
				{const r = $derived(place(s.box, fit * zoom))}
				{const here = $derived(s.place === at?.place)}
				<!-- With the keyboard, focusing the field does the same. -->
				<button
					type="button"
					class={['spot', s.kind, { here, low: box.h / 2 + pan.y + r.y < 34 }]}
					tabindex="-1"
					title={s.label}
					aria-label="Buka isian {s.label}"
					onclick={(e) => onpick?.(e.detail ? nearest(e) : s.place)}
					style:left="{box.w / 2 + pan.x + r.x - 4}px"
					style:top="{box.h / 2 + pan.y + r.y - 4}px"
					style:width="{r.w + 8}px"
					style:height="{r.h + 8}px"
				>{#if here}<span>{s.label}</span>{/if}</button>
			{/each}
		{/if}
	{/if}
</div>

<p class="legend">
	{#if shown.some((s) => s.kind === 'doubt')}<span><i class="doubt"></i>Ragu</span>{/if}
	{#if shown.some((s) => s.kind === 'wrong')}<span><i class="wrong"></i>Melanggar aturan</span>{/if}
	{#if every && shown.some((s) => s.kind === 'plain')}<span><i></i>{shown.every((s) => s.kind === 'plain') ? 'Letak isian' : 'Isian lain'}</span>{/if}
	{#if note}<span>{note}</span>{/if}
</p>

<style>
	.tools {
		container: tools / inline-size;
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin-bottom: 8px;
	}
	.viewer {
		position: relative;
		flex: 1;
		min-height: 160px;
		overflow: hidden;
		background: #dfe5f0;
		border-radius: var(--r-control);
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
	@container tools (max-width: 350px) {
		.all {
			width: 44px;
			padding: 0;
		}
		.all span {
			position: absolute;
			width: 1px;
			height: 1px;
			overflow: hidden;
			clip-path: inset(50%);
		}
	}
	.all[aria-pressed='true'] {
		color: var(--accent);
		background: var(--accent-bg);
		border-color: var(--accent);
	}
	.legend {
		display: flex;
		flex-wrap: wrap;
		gap: 4px 16px;
		margin: 8px 2px 0;
		font-size: 0.875rem;
	}
	.legend:not(:has(span)) {
		display: none;
	}
	.legend span {
		display: inline-flex;
		align-items: center;
		gap: 7px;
	}
	.legend i {
		width: 22px;
		height: 14px;
		border: 2px solid var(--muted);
		border-radius: 3px;
	}
	.legend .doubt {
		border: 3px dashed var(--yellow-fill);
	}
	.legend .wrong {
		border: 3px solid var(--red-fill);
	}
	.spot {
		position: absolute;
		padding: 0;
		background: none;
		border: 2px solid var(--muted);
		border-radius: 4px;
		box-shadow: 0 0 0 1.5px #fff; /* keeps the line visible on dark paper */
		cursor: pointer;
	}
	.spot::after {
		content: '';
		position: absolute;
		inset: -7px; /* easier to hit */
	}
	.doubt {
		border: 3px dashed var(--yellow-fill);
	}
	.wrong {
		border: 3px solid var(--red-fill);
	}
	.here {
		z-index: 1;
		box-shadow:
			0 0 0 1.5px #fff,
			0 0 0 4.5px var(--accent);
	}
	.spot span {
		position: absolute;
		left: -5px;
		bottom: calc(100% + 7px);
		padding: 2px 8px;
		font-size: 0.8125rem;
		font-weight: 600;
		line-height: 1.4;
		white-space: nowrap;
		color: #fff;
		background: var(--accent);
		border-radius: 6px;
		pointer-events: none;
	}
	.band {
		position: absolute;
		background: rgb(35 85 224 / 0.14);
		pointer-events: none;
	}
	.low span {
		top: calc(100% + 7px);
		bottom: auto;
	}
	.viewer p {
		position: absolute;
		inset: 0;
		margin: auto;
		height: fit-content;
		padding: 16px;
		text-align: center;
	}
	.viewer .where {
		inset: auto 8px 8px;
		width: fit-content;
		max-width: calc(100% - 16px);
		padding: 4px 10px;
		font-size: 0.875rem;
		color: #fff;
		background: var(--accent);
		border-radius: 6px;
		pointer-events: none;
	}
</style>
