<script lang="ts">
	import { resolve } from '$app/paths';
	import { live } from '#lib/live.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import Tag from '#lib/Tag.svelte';
	import { count, fileSize, pageLabel, shortName } from '#lib/text.ts';
	import { uploads } from '#lib/uploads.svelte.ts';

	const profiles = $derived(session.me?.profiles ?? []);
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

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Unggah - Dashboard OCR</title></svelte:head>

<!-- A photo dropped next to the box would otherwise replace the whole page. -->
<svelte:window ondragover={(e) => e.preventDefault()} ondrop={(e) => e.preventDefault()} />

<h1>Unggah foto</h1>

{#if !profiles.length}
	<p class="notice">Akun Anda belum punya jenis buku. Minta admin menambahkannya lewat <code>ocr-admin users</code>.</p>
{:else}
	<div class="profile">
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
		<p>{over ? 'Lepaskan untuk mengirim' : 'Seret foto ke sini, atau'}</p>
		<button class="btn primary" onclick={() => ready() && input?.click()}>Pilih foto</button>
		<p class="muted">JPEG, PNG, HEIC, atau WebP. Foto langsung dikirim setelah dipilih.</p>
		<input
			bind:this={input}
			type="file"
			accept="image/jpeg,image/png,image/heic,image/heif,image/webp,.heic,.heif"
			multiple
			hidden
			onchange={picked}
		/>
	</div>
{/if}

{#if uploads.items.length}
	<section aria-labelledby="list-title">
		<div class="head">
			<h2 id="list-title">Foto dari tab ini</h2>
			<p role="status" data-testid="summary">{summary}</p>
			{#if retryable > 1}<button class="link" onclick={() => uploads.retryAll()}>Ulangi {count(retryable)} yang gagal</button>{/if}
			{#if uploads.sent}<button class="link" onclick={() => uploads.clearSent()}>Bersihkan yang terkirim</button>{/if}
		</div>
		<ul>
			{#each newestFirst as u (u.key)}
				<li>
					<div class="file">
						<span class="name">{u.file.name}</span>
						<span class="muted">{session.projectName(u.profile)}, {fileSize(u.file.size)}</span>
					</div>
					<div class="state">
						{#if u.step === 'waiting'}
							<span class="muted">Menunggu dikirim</span>
						{:else if u.step === 'sending'}
							<progress value={u.progress} aria-label="Mengirim {u.file.name}"></progress>
							<span class="muted num">{u.progress < 1 ? `${Math.floor(u.progress * 100)}%` : 'Disimpan...'}</span>
						{:else if u.step === 'failed'}
							<span class="error">{u.error}</span>
							{#if u.canRetry}
								<button class="link" onclick={() => uploads.retry(u)}>Ulangi<span class="visually-hidden"> {u.file.name}</span></button>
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
	</section>
{/if}

<style>
	h1 {
		margin-bottom: 20px;
	}
	.profile {
		max-width: 420px;
		margin-bottom: 16px;
	}
	label {
		display: block;
		font-weight: 600;
		margin-bottom: 4px;
	}
	.drop {
		display: grid;
		justify-items: center;
		gap: 10px;
		padding: 36px 16px;
		text-align: center;
		background: var(--card);
		border: 2px dashed var(--field-line);
		border-radius: 8px;
	}
	.drop.over {
		border: 2px solid var(--accent);
	}
	section {
		margin-top: 32px;
	}
	.head {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 4px 16px;
		margin-bottom: 8px;
	}
	.head h2 {
		margin: 0;
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr);
		align-items: center;
		gap: 4px 20px;
		min-height: 52px;
		padding: 6px 0;
		border-top: 1px solid var(--line);
	}
	.file {
		display: grid;
	}
	.name {
		overflow-wrap: anywhere;
	}
	.state {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 2px 12px;
	}
	progress {
		width: 160px;
		accent-color: var(--accent);
	}
	@media (max-width: 600px) {
		li {
			grid-template-columns: 1fr;
		}
	}
</style>
