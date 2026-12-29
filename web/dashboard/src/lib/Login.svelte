<script lang="ts">
	import type { ApiError } from './api';
	import Icon from './Icon.svelte';
	import { session } from './session.svelte';

	let username = $state('');
	let password = $state('');
	let shown = $state(false);
	let error = $state('');
	let refused = $state(false);
	let busy = $state(false);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		error = '';
		refused = false;
		try {
			await session.login(username, password);
		} catch (err) {
			error = (err as Error).message;
			refused = (err as ApiError).status === 401;
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>Masuk - OCR-VLM System</title></svelte:head>

<main class="login">
	<div class="login-box">
		<section class="login-story" aria-label="Tentang sistem ini">
			<h2>Dari tulisan tangan menjadi data yang rapi</h2>
			<p>Foto halamannya, biarkan sistem membaca, lalu cek yang diragukan saja.</p>
			<svg viewBox="0 0 440 230" aria-hidden="true">
				<path fill="#fff" d="M10 12h130l36 36v170H10z" /><path fill="#c9d8fb" d="M140 12v36h36z" />
				<g fill="none" stroke="#c9d3e8" stroke-width="1.500"><path d="M28 82h130M28 118h130M28 154h130M28 190h130" /></g>
				<g fill="none" stroke="#1d3277" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M30 76c5-18 10-16 8-3s9-17 12-5 6 8 9-2 6-11 8 1 8 4 11-5 7-4 8 4 9 0 12-6" /><path d="M30 112c8-22 12-12 7-1s12-13 14-2 8 4 10-7 8-2 8 6 9-1 12-6 7 0 8 5 8-2 10-8 7 1 9 7 9-3 13-7" /><path d="M30 148c3-14 11-15 9-3s8-10 12-3 7 0 9-12 6 4 7 12 9-3 13-8" /><path d="M30 184c6-20 13-14 9-3s9-9 12-1 9-1 11-9 8 0 9 8 9-4 12-7 6 2 8 6" /></g>
				<path fill="none" stroke="#fff" stroke-width="2.500" stroke-dasharray="5 6" stroke-linecap="round" d="M190 115h44" /><path fill="none" stroke="#fff" stroke-width="2.500" stroke-linecap="round" stroke-linejoin="round" d="m229 107 8 8-8 8" />
				<g font-family="Plus Jakarta Sans, sans-serif"><rect x="252" y="12" width="178" height="60" rx="12" fill="#fff" /><rect x="252" y="85" width="178" height="60" rx="12" fill="#fff" /><rect x="252" y="158" width="178" height="60" rx="12" fill="#fff" /></g>
				<g style="font-size:12px"><text class="small" x="268" y="36" style="text-anchor:start">Jam</text><text class="small" x="268" y="109" style="text-anchor:start">Catatan</text><text class="small" x="268" y="182" style="text-anchor:start">Kondisi</text></g>
				<g style="font-size:16px"><text x="268" y="58" style="text-anchor:start;letter-spacing:0">08:15</text><text x="268" y="131" style="text-anchor:start;letter-spacing:0">Mesin lancar</text><text x="268" y="204" style="text-anchor:start;letter-spacing:0">Aman dipakai</text></g>
				<g color="#2f9a60"><use href="#m-green" x="396" y="30" width="20" height="23" /><use href="#m-green" x="396" y="176" width="20" height="23" /></g><g color="#e39a2d"><use href="#m-yellow" x="396" y="103" width="20" height="23" /></g>
			</svg>
		</section>
		<form onsubmit={submit}>
			<p class="brand">OCR-VLM <span>System</span></p>
			<div>
				<h1>Selamat datang</h1>
				<p class="muted">Masuk dengan akun dari admin Anda.</p>
			</div>
			{#if session.me}
				<p class="notice">Sesi Anda sudah berakhir. Masuk lagi untuk melanjutkan.</p>
			{:else if session.left && !error}
				<p class="notice good" role="status">Anda sudah keluar.</p>
			{/if}
			<div class="field">
				<label for="username">Nama pengguna</label>
				<input
					id="username"
					bind:value={username}
					autocomplete="username"
					autocapitalize="none"
					maxlength="64"
					required
					aria-invalid={refused ? 'true' : undefined}
					aria-describedby="login-error"
				/>
			</div>
			<div class="field">
				<label for="password">Password</label>
				<div class="password">
					<input
						id="password"
						type={shown ? 'text' : 'password'}
						bind:value={password}
						autocomplete="current-password"
						maxlength="256"
						required
						aria-invalid={refused ? 'true' : undefined}
						aria-describedby="login-error"
					/>
					<button
						type="button"
						class="btn square bare"
						title={shown ? 'Sembunyikan password' : 'Tampilkan password'}
						onclick={() => (shown = !shown)}
					>
						<Icon name={shown ? 'mata-tutup' : 'mata'} />
						<span class="visually-hidden">{shown ? 'Sembunyikan' : 'Tampilkan'} password</span>
					</button>
				</div>
			</div>
			<p class="error" id="login-error" role="alert">{error}</p>
			<button class="btn primary" disabled={busy}>{busy ? 'Memeriksa...' : 'Masuk'}</button>
			<p class="muted">Lupa password? Minta admin menggantinya.</p>
		</form>
	</div>
</main>

<style>
	.error:empty {
		display: none;
	}
</style>
