<script lang="ts">
	import '../theme.css';
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import Icon from '#lib/Icon.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Login from '#lib/Login.svelte';
	import { session } from '#lib/session.svelte.ts';
	import { system } from '#lib/system.svelte.ts';
	import Side from '#lib/Side.svelte';
	import Sprite from '#lib/Sprite.svelte';
	import { clock, count } from '#lib/text.ts';
	import Tooltip from '#lib/Tooltip.svelte';
	import Toast from '#lib/Toast.svelte';
	import { uploads } from '#lib/uploads.svelte.ts';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
	let logoutError = $state('');
	let disconnected = $state(false);
	let drawer = $state<HTMLDialogElement>();
	let menu = $state(false);

	onMount(() => {
		session.load();
	});

	// A reconnect usually takes a moment; only mention an interruption that lasts.
	$effect(() => {
		if (live.connected || session.state !== 'ready') {
			disconnected = false;
			return;
		}
		const timer = setTimeout(() => (disconnected = true), 4000);
		return () => clearTimeout(timer);
	});

	function keepUploads(e: BeforeUnloadEvent) {
		if (uploads.active) e.preventDefault();
	}

	async function logout() {
		drawer?.close();
		if (uploads.active && !confirm('Foto yang belum terkirim akan dibatalkan. Tetap keluar?')) return;
		logoutError = '';
		try {
			await session.logout();
		} catch (e) {
			logoutError = (e as Error).message;
		}
	}
</script>

<svelte:window onbeforeunload={keepUploads} />

<Sprite />
{#if session.state === 'login'}
	<Login />
{:else if session.state === 'unreachable'}
	<main class="center">
		<p role="alert">{session.error}</p>
		<button class="btn" onclick={() => session.load()}>Coba lagi</button>
	</main>
{:else if session.state === 'loading' || !session.me}
	<main class="center"><p class="muted">Memuat dashboard...</p></main>
{:else}
	<div class="shell">
		<div class="side"><Side onlogout={logout} /></div>
		<div>
			<header class="topbar"><p class="brand">OCR-VLM <span>System</span></p></header>
			<main>
				<div class="notices" role="status">
					{#if disconnected}
						<p class="notice">
							Sambungan ke server terputus dan sedang dicoba lagi.
							{#if live.loadedAt}Angka terakhir dari pukul {clock(live.loadedAt)}.{/if}
						</p>
					{/if}
					{#if system.problems.length}
						<p class="notice bad">
							Ada masalah: {system.problems.join(', ')}.
							{#if page.route.id !== '/proses'}<a href={resolve('/proses')}>Lihat kondisi sistem</a>{/if}
						</p>
					{/if}
					{#if session.me.clock.synced === false}
						<p class="notice">Jam server belum tersinkron ({session.me.clock.detail}). Waktu yang tercatat bisa tidak tepat.</p>
					{/if}
					{#if logoutError}<p class="notice bad">{logoutError}</p>{/if}
				</div>
				{@render children()}
			</main>
		</div>
		<nav class="tabs" aria-label="Menu utama">
			<a href={resolve('/')} aria-current={page.route.id === '/' ? 'page' : undefined}><Icon name="dashboard" />Dashboard</a>
			<a href={resolve('/tinjau/[[id]]', {})} aria-current={page.route.id?.startsWith('/tinjau') ? 'page' : undefined}>
				<Icon name="tinjau" />Tinjau
				{#if live.todo}<span class="count num">{count(live.todo)}<span class="visually-hidden"> menunggu dicek</span></span>{/if}
			</a>
			<a href={resolve('/data')} aria-current={page.route.id?.startsWith('/data') ? 'page' : undefined}><Icon name="data" />Data</a>
			<a href={resolve('/unggah')} aria-current={page.route.id === '/unggah' ? 'page' : undefined}><Icon name="unggah" />Unggah</a>
			<button
				aria-haspopup="dialog"
				onclick={() => {
					menu = true;
					drawer?.showModal();
				}}><Icon name="menu" />Menu</button
			>
		</nav>
	</div>
	<!-- The backdrop belongs to the dialog itself; Escape and the button close it without a mouse. -->
	<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
	<dialog
		class="drawer"
		aria-label="Menu"
		bind:this={drawer}
		onclose={() => (menu = false)}
		onclick={(e) => {
			if (e.target === drawer || (e.target as Element).closest('a')) drawer?.close();
		}}
	>
		{#if menu}
			<div class="side">
				<button class="btn square bare close" aria-label="Tutup menu" onclick={() => drawer?.close()}><Icon name="tutup" /></button>
				<Side onlogout={logout} />
			</div>
		{/if}
	</dialog>
	<Toast />
	<Tooltip />
{/if}

<style>
	.center {
		min-height: 100dvh;
		display: grid;
		place-content: center;
		justify-items: center;
		gap: 12px;
		text-align: center;
	}
	.notices {
		display: grid;
		gap: 8px;
	}
	.notices:has(p) {
		margin-bottom: 20px;
	}
</style>
