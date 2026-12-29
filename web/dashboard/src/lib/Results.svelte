<script lang="ts">
	import { resolve } from '$app/paths';
	import Mark from './Mark.svelte';
	import { count, GATES, MEANING, query, wholePercent } from './text';
	import { tip } from './tip.svelte';
	import type { Gate } from './types';

	/** since: the first day counted, for the links to Data. */
	let { gates, since }: { gates: Record<Gate, number>; since: string } = $props();

	const ORDER = ['green', 'yellow', 'red'] as const;
	const BRIEF = { green: 'Selesai tanpa dicek', yellow: 'Ada isian diragukan', red: 'Melanggar aturan' };
	const total = $derived(gates.green + gates.yellow + gates.red);
	const arcs = $derived.by(() => {
		let start = 0;
		return ORDER.filter((g) => gates[g]).map((g) => {
			const arc = { gate: g, start, length: gates[g] };
			start += gates[g];
			return arc;
		});
	});
	const explain = (g: Gate) => () => ({
		title: `${GATES[g]}: ${count(gates[g])} dari ${count(total)} halaman (${wholePercent(gates[g], total)})`,
		text: MEANING[g]
	});
</script>

<section class="card side-by-side w4" aria-labelledby="results-title">
	<div class="card-head"><h2 id="results-title">Hasil baca</h2></div>
	{#if total}
		<div class="donut">
			<svg viewBox="0 0 120 120" role="img" aria-label="{total} halaman: {gates.green} hijau, {gates.yellow} kuning, {gates.red} merah">
				<g transform="rotate(-90 60 60)">
					{#each arcs as a (a.gate)}
						{const gap = $derived(arcs.length > 1 ? Math.min(total * 0.008, a.length / 2) : 0)}
						<circle
							class="fill-{a.gate}"
							data-gate={a.gate}
							cx="60"
							cy="60"
							r="50"
							pathLength={total}
							stroke-dasharray="{a.length - gap} {total - a.length + gap}"
							stroke-dashoffset={-a.start}
							{@attach tip(explain(a.gate))}
						/>
					{/each}
				</g>
				<text x="60" y="63" font-size={total < 10_000 ? 25 : 19}>{count(total)}</text>
				<text class="small" x="60" y="77" font-size="10.5">halaman</text>
			</svg>
			<ul class="links legend-links num">
				{#each ORDER as g (g)}
					<li>
						<a href="{resolve('/data')}?{query({ gate: g, dari: since })}" data-gate={g} {@attach tip(explain(g))}>
							<Mark tone={g} />
							<span>{GATES[g]}<span class="muted">{BRIEF[g]}</span></span>
							<span><b>{count(gates[g])}</b><span class="muted">{wholePercent(gates[g], total)}</span></span>
						</a>
					</li>
				{/each}
			</ul>
		</div>
	{:else}
		<p class="muted">Belum ada halaman yang dibaca dalam 7 hari terakhir.</p>
	{/if}
</section>
