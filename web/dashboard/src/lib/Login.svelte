<script lang="ts">
	import { session } from './session.svelte';

	let username = $state('');
	let password = $state('');
	let error = $state('');
	let busy = $state(false);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		error = '';
		try {
			await session.login(username, password);
		} catch (err) {
			error = (err as Error).message;
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Masuk - Dashboard OCR</title></svelte:head>

<main>
	<form onsubmit={submit}>
		<h1>Dashboard OCR</h1>
		{#if session.me}<p class="muted">Sesi Anda sudah berakhir. Masuk lagi untuk melanjutkan.</p>{/if}
		<label for="username">Nama pengguna</label>
		<input id="username" bind:value={username} autocomplete="username" autocapitalize="none" maxlength="64" required />
		<label for="password">Password</label>
		<input id="password" type="password" bind:value={password} autocomplete="current-password" maxlength="256" required />
		<p class="error" role="alert">{error}</p>
		<button class="btn primary" disabled={busy}>{busy ? 'Memeriksa...' : 'Masuk'}</button>
	</form>
</main>

<style>
	main {
		min-height: 100dvh;
		display: grid;
		place-items: center;
		padding: 16px;
	}
	form {
		width: min(360px, 100%);
		display: grid;
		gap: 6px;
		padding: 24px;
		background: var(--card);
		border: 1px solid var(--line);
		border-radius: 8px;
	}
	label {
		font-weight: 600;
		margin-top: 10px;
	}
	.btn {
		margin-top: 8px;
	}
	.error:empty {
		display: none;
	}
</style>
