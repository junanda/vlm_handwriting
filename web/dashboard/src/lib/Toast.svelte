<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { notify } from './notify.svelte';
	import { count } from './text';
</script>

<!-- Always present, so screen readers announce the text when it appears. -->
<div role="status">
	<!-- The review screen follows its queue itself, and this would cover its buttons. -->
	{#if notify.message && !page.route.id?.startsWith('/tinjau')}
		<div class="toast">
			<p>
				<strong>{count(notify.message.total)} halaman baru perlu dicek</strong>
				{#if notify.message.books}<span class="muted">{notify.message.books}</span>{/if}
			</p>
			<div class="actions-row">
				<a class="btn primary" href={resolve('/tinjau/[[id]]', {})}>Mulai mengecek</a>
				<button class="btn" onclick={() => notify.close()}>Tutup</button>
			</div>
		</div>
	{/if}
</div>

<style>
	p {
		display: grid;
		gap: 2px;
	}
</style>
