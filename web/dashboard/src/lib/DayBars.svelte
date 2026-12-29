<script lang="ts">
	import Mark from './Mark.svelte';
	import { count, GATES, MEANING, wholePercent } from './text';
	import { tip, type TipContent } from './tip.svelte';
	import type { Gate, Stats } from './types';

	let { days, gates }: { days: Stats['processed']['by_day']; gates: Record<Gate, number> } = $props();

	const ORDER = ['green', 'yellow', 'red'] as const;
	const short = new Intl.DateTimeFormat('id-ID', { weekday: 'short' });
	const long = new Intl.DateTimeFormat('id-ID', { weekday: 'long', day: 'numeric', month: 'long' });
	const local = (day: string) => new Date(`${day}T00:00`);
	const sum = (d: Record<Gate, number>) => d.green + d.yellow + d.red;
	const most = $derived(Math.max(1, ...days.map(sum)));

	function explain(d: Stats['processed']['by_day'][number], hot?: Gate): TipContent {
		const all = sum(d);
		if (!all) return { title: long.format(local(d.date)), text: 'Tidak ada halaman yang dibaca.' };
		return {
			title: `${long.format(local(d.date))}: ${count(all)} halaman dibaca`,
			rows: ORDER.map((g) => ({
				tone: g,
				name: GATES[g],
				value: `${count(d[g])} (${wholePercent(d[g], all)})`,
				text: hot === g ? MEANING[g] : undefined,
				dim: !!hot && hot !== g
			})),
			foot: hot ? undefined : 'Arahkan ke satu warna untuk melihat artinya.'
		};
	}
</script>

<section class="card chart w5" aria-labelledby="days-title">
	<div class="card-head">
		<h2 id="days-title">Halaman dibaca per hari</h2>
		<p class="key">
			{#each ORDER as g (g)}
				<span
					data-gate={g}
					{@attach tip(() => ({ title: `${GATES[g]}: ${count(gates[g])} halaman (${wholePercent(gates[g], sum(gates))})`, text: MEANING[g] }))}
				>
					<Mark tone={g} />{GATES[g]}
				</span>
			{/each}
		</p>
	</div>
	<ul class="bars num">
		{#each days as d (d.date)}
			<li>
				<button
					aria-label="{long.format(local(d.date))}, {count(sum(d))} halaman: {d.green} hijau, {d.yellow} kuning, {d.red} merah"
					{@attach tip((hot) => explain(d, hot), true)}
				>
					<b>{count(sum(d))}</b>
					<span class="stack">
						{#each ORDER.toReversed() as g (g)}
							{#if d[g]}<i class="fill-{g}" data-gate={g} style:height="{(d[g] / most) * 100}%"></i>{/if}
						{/each}
					</span>
					<span>{short.format(local(d.date))}</span>
				</button>
			</li>
		{/each}
	</ul>
</section>
