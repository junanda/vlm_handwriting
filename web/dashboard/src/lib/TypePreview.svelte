<script lang="ts">
	import { show } from './diff';
	import { samples, type TypeForm } from './doctype';

	/** A made-up page of the type that is being edited. */
	let { form }: { form: TypeForm } = $props();

	let tab = $state<'sheet' | 'json'>('sheet');
	const head = $derived(samples(form, 'head'));
	const rows = $derived(samples(form, 'rows'));
	const json = $derived(
		JSON.stringify(
			{
				header_context: Object.fromEntries(head.map((f) => [f.key, f.values[0]])),
				extracted_records: rows.length ? [0, 1, 2].map((i) => Object.fromEntries(rows.map((f) => [f.key, f.values[i]]))) : []
			},
			null,
			2
		)
	);
</script>

<section class="card preview" aria-labelledby="preview-title">
	<h2 id="preview-title">Pratinjau</h2>
	<p class="muted">Isinya contoh, dan berubah mengikuti isian yang diatur.</p>
	<div class="seg" role="group" aria-label="Bentuk pratinjau">
		<button type="button" aria-pressed={tab === 'sheet'} onclick={() => (tab = 'sheet')}>Lembar</button>
		<button type="button" aria-pressed={tab === 'json'} onclick={() => (tab = 'json')}>Data tersimpan (JSONB)</button>
	</div>
	<!-- Scrolls by itself, so it must be reachable with the keyboard. -->
	<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
	{#if tab === 'json'}
		<pre tabindex="0" role="region" aria-label="Contoh data JSON">{json}</pre>
	{:else}
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<div class="table-top" tabindex="0" role="region" aria-label="Pratinjau lembar">
			<div class="sheet">
				<h3>{form.title.trim() || 'Tanpa nama'}</h3>
				<dl>
					{#each head as f (f.key)}<div><dt>{f.label}</dt><dd>{show(f.values[0], f.money)}</dd></div>{/each}
				</dl>
				{#if rows.length}
					<table>
						<thead><tr>{#each rows as f (f.key)}<th>{f.label}</th>{/each}</tr></thead>
						<tbody>
							{#each [0, 1, 2] as i (i)}<tr>{#each rows as f (f.key)}<td>{show(f.values[i], f.money)}</td>{/each}</tr>{/each}
						</tbody>
					</table>
				{/if}
			</div>
		</div>
	{/if}
</section>

<style>
	h2 + .muted {
		margin: 2px 0 14px;
	}
	.table-top {
		max-height: 560px;
		margin-top: 14px;
		padding: 16px;
		overflow: auto;
		background: #dfe5f0;
		border-radius: var(--r-control);
	}
	.sheet {
		min-width: min-content; /* many columns scroll, few ones wrap */
		padding: 20px 18px 26px;
		background: #fffefa;
		clip-path: polygon(0 0, calc(100% - 26px) 0, 100% 26px, 100% 100%, 0 100%);
	}
	h3 {
		margin: 0 26px 12px 0;
		overflow-wrap: anywhere;
	}
	dl {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
		gap: 8px 14px;
		margin-bottom: 14px;
	}
	dt {
		font-size: 0.8125rem;
		color: var(--muted);
	}
	dd {
		font-weight: 600;
		overflow-wrap: anywhere;
	}
	th,
	td {
		padding: 7px 10px 7px 0;
		font-size: 0.8125rem;
		vertical-align: top;
	}
	pre {
		margin: 14px 0 0;
		padding: 16px;
		max-height: 560px;
		overflow: auto;
		font-size: 0.8125rem;
		line-height: 1.5;
		background: var(--bg);
		border-radius: var(--r-control);
	}
	@container (min-width: 900px) {
		.preview {
			position: sticky;
			top: 16px;
		}
	}
</style>
