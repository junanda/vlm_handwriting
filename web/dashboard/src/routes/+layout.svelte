<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import { live } from '#lib/live.svelte.ts';
	import Login from '#lib/Login.svelte';
	import { session } from '#lib/session.svelte.ts';
	import { system } from '#lib/system.svelte.ts';
	import { clock, count } from '#lib/text.ts';
	import Toast from '#lib/Toast.svelte';
	import { uploads } from '#lib/uploads.svelte.ts';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
	let logoutError = $state('');
	let disconnected = $state(false);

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
	<header>
		<p class="brand">Dashboard OCR</p>
		<nav aria-label="Menu utama">
			<a href={resolve('/')} aria-current={page.route.id === '/' ? 'page' : undefined}>Ringkasan</a>
			<a href={resolve('/data')} aria-current={page.route.id?.startsWith('/data') ? 'page' : undefined}>Data</a>
			<a href={resolve('/unggah')} aria-current={page.route.id === '/unggah' ? 'page' : undefined}>Unggah</a>
			<a href="/review/" data-sveltekit-reload>
				Tinjau{#if live.todo}<span class="todo num">{count(live.todo)}<span class="visually-hidden"> perlu dicek</span></span>{/if}
			</a>
			{#if session.me.role === 'admin'}
				<a href={resolve('/proses')} aria-current={page.route.id === '/proses' ? 'page' : undefined}>Proses</a>
				<a href={resolve('/model')} aria-current={page.route.id === '/model' ? 'page' : undefined}>Model</a>
			{/if}
		</nav>
		<p class="who">
			<span>{session.me.username} ({session.me.role === 'admin' ? 'admin' : 'validator'})</span>
			<button class="link" onclick={logout}>Keluar</button>
		</p>
	</header>
	<main class={{ wide: page.route.id === '/data/[id]' }}>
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
					{#if page.route.id !== '/'}<a href={resolve('/')}>Lihat kesehatan sistem</a>{/if}
				</p>
			{/if}
			{#if session.me.clock.synced === false}
				<p class="notice">Jam server belum tersinkron ({session.me.clock.detail}). Waktu yang tercatat bisa tidak tepat.</p>
			{/if}
			{#if logoutError}<p class="notice bad">{logoutError}</p>{/if}
		</div>
		{@render children()}
	</main>
	<Toast />
{/if}

<style>
	header {
		display: flex;
		align-items: stretch;
		gap: 8px 32px;
		padding: 0 24px;
		border-bottom: 2px solid var(--ink);
	}
	.brand {
		align-self: center;
		font-weight: 700;
	}
	nav {
		display: flex;
		gap: 4px;
		flex: 1;
	}
	nav a {
		display: flex;
		align-items: center;
		min-height: 52px;
		padding: 0 12px;
		color: var(--ink);
		text-decoration: none;
		border-bottom: 3px solid transparent;
	}
	nav a:hover {
		border-bottom-color: var(--line);
	}
	nav a[aria-current] {
		font-weight: 700;
		border-bottom-color: var(--ink);
	}
	nav a:focus-visible {
		outline-offset: -3px;
	}
	.todo {
		margin-left: 8px;
		padding: 0 7px;
		font-size: 0.85rem;
		font-weight: 700;
		color: #fff;
		background: var(--red);
		border-radius: 6px;
	}
	.who {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: 0.9rem;
	}
	main {
		max-width: 1040px;
		margin: 0 auto;
		padding: 28px 24px 64px;
	}
	.wide {
		max-width: 1600px;
	}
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
	@media (max-width: 700px) {
		header {
			flex-wrap: wrap;
			padding: 8px 12px 0;
		}
		.brand {
			flex: 1;
		}
		nav {
			order: 1;
			flex: 1 0 100%;
			flex-wrap: wrap;
		}
		nav a {
			min-height: 46px;
		}
		main {
			padding: 20px 14px 48px;
		}
	}
</style>
