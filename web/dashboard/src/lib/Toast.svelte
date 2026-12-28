<script lang="ts">
	import { notify } from './notify.svelte';
	import { count } from './text';
</script>

<!-- Always present, so screen readers announce the text when it appears. -->
<div class="toast" role="status">
	{#if notify.message}
		<div class="box">
			<p>
				<strong>{count(notify.message.total)} halaman baru perlu dicek</strong>
				{#if notify.message.books}<span class="muted">{notify.message.books}</span>{/if}
			</p>
			<div class="actions">
				<a class="btn primary" href="/review/" data-sveltekit-reload>Mulai mengecek</a>
				<button class="btn" onclick={() => notify.close()}>Tutup</button>
			</div>
		</div>
	{/if}
</div>

<style>
	.toast {
		position: fixed;
		right: 20px;
		bottom: 20px;
		z-index: 10;
		width: min(360px, calc(100vw - 28px));
	}
	.box {
		display: grid;
		gap: 12px;
		padding: 16px;
		background: var(--card);
		border: 2px solid var(--ink);
		border-radius: 8px;
		box-shadow: 0 6px 20px rgb(28 34 48 / 0.18); /* it floats over the page */
	}
	p {
		display: grid;
		gap: 2px;
	}
	.actions {
		display: flex;
		gap: 8px;
	}
	@media (max-width: 700px) {
		.toast {
			right: 14px;
			bottom: 14px;
		}
	}
</style>
