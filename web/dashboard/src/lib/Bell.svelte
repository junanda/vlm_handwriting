<script lang="ts">
	import { resolve } from '$app/paths';
	import BrowserNotice from './BrowserNotice.svelte';
	import Icon from './Icon.svelte';
	import Mark from './Mark.svelte';
	import { notify } from './notify.svelte';
	import { system } from './system.svelte';
	import { count } from './text';

	let open = $state(false);
	let bell = $state<HTMLDivElement>();
	let button = $state<HTMLButtonElement>();
	const total = $derived(system.problems.length + (notify.message ? 1 : 0));

	function key(e: KeyboardEvent) {
		if (e.key !== 'Escape' || !open) return;
		open = false;
		button?.focus();
	}
</script>

<svelte:window
	onkeydown={key}
	onclick={(e) => {
		if (!e.composedPath().includes(bell!)) open = false;
	}}
/>

<div class="bell" bind:this={bell}>
	<button
		class="btn square"
		bind:this={button}
		aria-expanded={open}
		aria-label="Pemberitahuan{total ? `, ${total}` : ''}"
		onclick={() => (open = !open)}
	>
		<Icon name="lonceng" />
		{#if total}<span class="count num" aria-hidden="true">{total}</span>{/if}
	</button>
	{#if open}
		<div class="panel">
			<h2>Pemberitahuan</h2>
			{#if total}
				<ul>
					{#if notify.message}
						<li>
							<Mark tone="yellow" />
							<span>
								<a href={resolve('/tinjau/[[id]]', {})}>{count(notify.message.total)} halaman menunggu Anda</a><br />
								<span class="muted">{notify.message.books}</span>
							</span>
						</li>
					{/if}
					{#each system.problems as p (p)}<li><Mark tone="red" /><span class="problem">{p}</span></li>{/each}
				</ul>
			{:else}
				<p class="muted">Belum ada yang baru.</p>
			{/if}
			<BrowserNotice />
		</div>
	{/if}
</div>

<style>
	.problem::first-letter {
		text-transform: uppercase;
	}
	.problem {
		display: block;
	}
</style>
