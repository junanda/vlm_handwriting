<script lang="ts">
	import { resolve } from '$app/paths';
	import { session } from './session.svelte';
	import Tag from './Tag.svelte';
	import { dateTimeSeconds, LEVELS, seconds, STAGES } from './text';
	import type { PageEvent } from './types';

	/** pages: also show which page each event belongs to. */
	let { events, pages = false }: { events: PageEvent[]; pages?: boolean } = $props();
</script>

<div class="scroll">
	<table class="stack-table">
		<thead>
			<tr><th>Waktu</th><th>{pages ? 'Tahap dan halaman' : 'Tahap'}</th><th>Keterangan</th><th>Lama</th></tr>
		</thead>
		<tbody>
			{#each events as e (e.id)}
				<tr>
					<td class="num nowrap">{dateTimeSeconds(e.at)}</td>
					<td>
						{STAGES[e.stage] ?? e.stage}
						{#if pages && e.page_id}
							<a class="num" href={resolve('/data/[id]', { id: e.page_id })}>{e.page_id.slice(0, 8)}</a>
							<span class="muted">{e.profile ? session.projectName(e.profile) : ''}</span>
						{/if}
					</td>
					<td>
						{#if e.level !== 'info'}<Tag tone={e.level === 'error' ? 'red' : 'yellow'} text={LEVELS[e.level]} />{/if}
						{e.message}
						{#if e.attempt && e.attempt > 1}<span class="muted">(percobaan ke-{e.attempt})</span>{/if}
					</td>
					<td class="num nowrap">{e.duration_s === null ? '' : seconds(e.duration_s)}</td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.nowrap {
		white-space: nowrap;
	}
	td {
		overflow-wrap: anywhere;
	}
	@media (max-width: 640px) {
		td:nth-child(3) {
			grid-column: 1 / -1;
		}
		td:nth-child(4) {
			text-align: right;
		}
	}
</style>
