<script lang="ts">
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import Icon from './Icon.svelte';
	import { live } from './live.svelte';
	import { session } from './session.svelte';
	import { count } from './text';

	let { onlogout }: { onlogout: () => void } = $props();
	const admin = $derived(session.me?.role === 'admin');
	const here = (route: string) => (page.route.id === route || (route !== '/' && page.route.id?.startsWith(route)) ? 'page' : undefined);
</script>

<p class="brand">OCR-VLM <span>System</span></p>
<nav class="nav" aria-label="Pekerjaan">
	<a href={resolve('/')} aria-current={here('/')}><Icon name="dashboard" />Dashboard</a>
	<a href={resolve('/tinjau/[[id]]', {})} aria-current={here('/tinjau')}>
		<Icon name="tinjau" />Tinjau
		{#if live.todo}<span class="count num">{count(live.todo)}<span class="visually-hidden"> menunggu dicek</span></span>{/if}
	</a>
	<a href={resolve('/data')} aria-current={here('/data')}><Icon name="data" />Data</a>
	<a href={resolve('/unggah')} aria-current={here('/unggah')}><Icon name="unggah" />Unggah</a>
</nav>
{#if admin}
	<nav class="nav" aria-label="Sistem">
		<h2>Sistem</h2>
		<a href={resolve('/proses')} aria-current={here('/proses')}><Icon name="proses" />Proses</a>
		<a href={resolve('/model')} aria-current={here('/model')}><Icon name="model" />Model</a>
		<a href={resolve('/jenis-dokumen')} aria-current={here('/jenis-dokumen')}><Icon name="jenis" />Jenis dokumen</a>
		<a href={resolve('/audit')} aria-current={here('/audit')}><Icon name="audit" />Audit</a>
	</nav>
{/if}
<div class="who">
	<span class="initial" aria-hidden="true">{session.me?.username[0].toUpperCase()}</span>
	<p><strong>{session.me?.username}</strong><span class="muted">{admin ? 'Administrator' : 'Validator'}</span></p>
	<button class="btn" onclick={onlogout}><Icon name="keluar" />Keluar</button>
</div>

<style>
	p {
		min-width: 0;
		overflow-wrap: anywhere;
	}
</style>
