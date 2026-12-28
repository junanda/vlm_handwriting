<script lang="ts">
	import { resolve } from '$app/paths';
	import { session } from './session.svelte';
	import { dateTimeSeconds, LEVELS, seconds, STAGES } from './text';
	import type { PageEvent } from './types';

	/** pages: also show which page each event belongs to. */
	let { events, pages = false }: { events: PageEvent[]; pages?: boolean } = $props();
</script>

<div class="scroll">
	<table>
		<thead>
			<tr>
				<th>Waktu</th>
				{#if pages}<th>Halaman</th>{/if}
				<th>Tahap</th><th>Lama</th><th>Percobaan</th><th>Keterangan</th>
			</tr>
		</thead>
		<tbody>
			{#each events as e (e.id)}
				<tr>
					<td class="num nowrap">{dateTimeSeconds(e.at)}</td>
					{#if pages}
						<td>
							{#if e.page_id}
								<a class="num" href={resolve('/data/[id]', { id: e.page_id })}>{e.page_id.slice(0, 8)}</a>
								<span class="muted">{e.profile ? session.projectName(e.profile) : ''}</span>
							{/if}
						</td>
					{/if}
					<td>{STAGES[e.stage] ?? e.stage}</td>
					<td class="num nowrap">{e.duration_s === null ? '' : seconds(e.duration_s)}</td>
					<td class="num">{e.attempt === null ? '' : `ke-${e.attempt}`}</td>
					<td>
						{#if e.level !== 'info'}<strong class={e.level}>{LEVELS[e.level]}</strong>{/if}
						{e.message}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.nowrap {
		white-space: nowrap;
	}
	.warning {
		color: var(--yellow);
	}
	.error {
		color: var(--red);
	}
</style>
