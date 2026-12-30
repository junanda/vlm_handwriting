<script lang="ts">
	import { resolve } from '$app/paths';
	import Icon from '#lib/Icon.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Nothing from '#lib/Nothing.svelte';
	import Reading from '#lib/Reading.svelte';
	import { session } from '#lib/session.svelte.ts';
	import Tag from '#lib/Tag.svelte';
	import { count, fileSize, pageLabel, shortName } from '#lib/text.ts';
	import { uploads } from '#lib/uploads.svelte.ts';

	const profiles = $derived(session.me?.profiles.filter((p) => p.active !== false) ?? []);
	let chosen = $state('');
	// With several kinds of book there is no default: a photo read with the wrong schema is useless.
	const profile = $derived(profiles.length === 1 ? profiles[0].name : chosen);
	let over = $state(false);
	let problem = $state('');
	let select = $state<HTMLSelectElement>();
	let input = $state<HTMLInputElement>();

	function ready(): boolean {
		problem = profile ? '' : 'Pilih jenis buku dulu.';
		if (problem) select?.focus();
		return !problem;
	}

	function drop(e: DragEvent) {
		e.preventDefault();
		over = false;
		const files = e.dataTransfer?.files;
		if (files?.length && ready()) uploads.add(files, profile);
	}

	function picked() {
		if (input?.files?.length) uploads.add(input.files, profile);
		if (input) input.value = ''; // the same file can be picked again
	}

	const retryable = $derived(uploads.items.filter((u) => u.step === 'failed' && u.canRetry).length);
	const newestFirst = $derived(uploads.items.toReversed());
	const summary = $derived(
		[
			uploads.active && `${count(uploads.active)} sedang dikirim`,
			uploads.sent && `${count(uploads.sent)} terkirim`,
			uploads.failed && `${count(uploads.failed)} gagal`
		]
			.filter(Boolean)
			.join(', ')
	);
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Unggah - OCR-VLM System</title></svelte:head>

<!-- A photo dropped next to the box would otherwise replace the whole page. -->
<svelte:window ondragover={(e) => e.preventDefault()} ondrop={(e) => e.preventDefault()} />

<div class="page-head">
	<div>
		<h1>Unggah foto</h1>
		<p>Foto langsung dikirim dan masuk antrean baca.</p>
	</div>
</div>

{#if !profiles.length}
	<p class="notice">Akun Anda belum punya jenis buku. Minta admin menambahkannya lewat <code>ocr-admin users</code>.</p>
{:else}
	<div class="board">
		<div class="grid">
			<section class="card w8" aria-label="Kirim foto">
				<div class="field profile">
					<label for="profile">Jenis buku</label>
					{#if profiles.length === 1}
						<input id="profile" value={shortName(profiles[0].project_name)} readonly />
					{:else}
						<select
							id="profile"
							bind:this={select}
							bind:value={chosen}
							onchange={() => (problem = '')}
							aria-invalid={problem ? 'true' : undefined}
							aria-describedby="profile-problem"
						>
							<option value="" disabled>Pilih jenis buku</option>
							{#each profiles as p (p.name)}<option value={p.name}>{shortName(p.project_name)}</option>{/each}
						</select>
					{/if}
					<p id="profile-problem" class="error" role="alert">{problem}</p>
				</div>

				<div
					class={['drop', { over }]}
					role="group"
					aria-label="Tempat menaruh foto"
					ondragenter={(e) => {
						e.preventDefault();
						over = true;
					}}
					ondragover={(e) => {
						e.preventDefault();
						over = true;
					}}
					ondragleave={(e) => {
						if (!e.currentTarget.contains(e.relatedTarget as Node | null)) over = false;
					}}
					ondrop={drop}
				>
					<Icon name="unggah" />
					<strong>{over ? 'Lepaskan untuk mengirim' : 'Seret foto ke sini'}</strong>
					<button class="btn primary" onclick={() => ready() && input?.click()}>Pilih foto</button>
					<p class="muted">JPEG, PNG, HEIC, atau WebP, maksimal 25 MB</p>
					<input
						bind:this={input}
						type="file"
						accept="image/jpeg,image/png,image/heic,image/heif,image/webp,.heic,.heif"
						multiple
						hidden
						onchange={picked}
					/>
				</div>
			</section>
			<section class="card w4" aria-labelledby="tips-title">
				<h2 id="tips-title">Supaya mudah dibaca</h2>
				<dl class="tips">
					<dt>Satu halaman per foto</dt>
					<dd class="muted">Dua halaman sekaligus membuat tulisannya kecil.</dd>
					<dt>Tegak lurus dari atas</dt>
					<dd class="muted">Seluruh tepi kertas terlihat.</dd>
					<dt>Terang, tanpa bayangan</dt>
					<dd class="muted">Bayangan tangan menutupi tulisan.</dd>
				</dl>
			</section>
			<section class="card w6" aria-labelledby="list-title">
				<div class="card-head">
					<h2 id="list-title">Foto dari tab ini</h2>
					<p role="status" data-testid="summary">{summary}</p>
					{#if retryable > 1}<button class="link" onclick={() => uploads.retryAll()}>Ulangi {count(retryable)} yang gagal</button>{/if}
					{#if uploads.sent}<button class="link" onclick={() => uploads.clearSent()}>Bersihkan yang terkirim</button>{/if}
				</div>
				{#if uploads.items.length}
				<ul class="files">
					{#each newestFirst as u (u.key)}
						<li>
							<span class="name">{u.file.name}<span class="muted num">{session.projectName(u.profile)}, {fileSize(u.file.size)}</span></span>
							<div class="actions-row">
								{#if u.step === 'waiting'}
									<span class="muted">Menunggu dikirim</span>
								{:else if u.step === 'sending'}
									<progress value={u.progress} aria-label="Mengirim {u.file.name}"></progress>
									<span class="muted num">{u.progress < 1 ? `${Math.floor(u.progress * 100)}%` : 'Disimpan...'}</span>
								{:else if u.step === 'failed'}
									<span class="error">{u.error}</span>
									{#if u.canRetry}
										<button class="btn" onclick={() => uploads.retry(u)}>Ulangi<span class="visually-hidden"> {u.file.name}</span></button>
									{/if}
								{:else if u.page}
									{#if u.duplicate}<span>Sudah pernah dikirim.</span>{/if}
									<Tag {...pageLabel(u.page)} />
									{#if u.page.status === 'done' || u.page.status === 'failed'}
										<a href={resolve('/data/[id]', { id: u.page.page_id })}>
											{u.duplicate ? 'Buka halaman lama' : 'Buka hasil'}<span class="visually-hidden"> {u.file.name}</span>
										</a>
									{/if}
								{/if}
							</div>
						</li>
					{/each}
				</ul>
				{:else}
					<Nothing
						icon="foto"
						title="Belum ada foto yang dikirim"
						text="Foto yang Anda kirim dari tab ini muncul di sini, dari pengiriman sampai hasil bacanya."
					/>
				{/if}
			</section>
			<Reading />
		</div>
	</div>
{/if}

<style>
	.profile {
		max-width: 420px;
		margin-bottom: 16px;
	}
	.tips {
		margin-top: 14px;
	}
	dt {
		font-weight: 700;
	}
	dd {
		margin-bottom: 14px;
	}
</style>
