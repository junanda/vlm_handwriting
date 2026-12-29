<script lang="ts">
	import { resolve } from '$app/paths';
	import Bell from '#lib/Bell.svelte';
	import Confidence from '#lib/Confidence.svelte';
	import DayBars from '#lib/DayBars.svelte';
	import Health from '#lib/Health.svelte';
	import Icon from '#lib/Icon.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Mark from '#lib/Mark.svelte';
	import Newest from '#lib/Newest.svelte';
	import Results from '#lib/Results.svelte';
	import { session } from '#lib/session.svelte.ts';
	import { followStats } from '#lib/stats.svelte.ts';
	import { count, dayClock, percent, query, wholePercent } from '#lib/text.ts';
	import { tip } from '#lib/tip.svelte.ts';

	const hour = new Date().getHours();
	const greeting = hour < 4 ? 'Selamat malam' : hour < 11 ? 'Selamat pagi' : hour < 15 ? 'Selamat siang' : hour < 18 ? 'Selamat sore' : 'Selamat malam';

	const stats = followStats();
	const s = $derived(stats.data);
	const o = $derived(live.overview);
	const queued = $derived(o?.pages.queued ?? 0);
	const firstDay = $derived(s?.processed.by_day[0].date ?? '');
	const dayTotals = $derived(s?.processed.by_day.map((d) => d.green + d.yellow + d.red) ?? []);
	const most = $derived(Math.max(1, ...dayTotals));
	const wrong = $derived(s ? s.accuracy.fields - s.accuracy.correct : 0);

	const waiting = $derived(
		[
			o?.todo.red && `${count(o.todo.red)} merah`,
			o?.todo.yellow && `${count(o.todo.yellow)} kuning`,
			o?.todo.green && `${count(o.todo.green)} sampel hijau`
		]
			.filter(Boolean)
			.join(', ')
	);
	const attention = $derived(
		s
			? ([
					['yellow', 'Isian diragukan', 'Cocokkan dengan foto', s.exceptions.doubtful, { gate: 'yellow', status: 'done', review: 'none' }],
					['red', 'Melanggar aturan', 'Periksa seluruh halaman', s.exceptions.broken_rules, { gate: 'red', status: 'done', review: 'none' }],
					['red', 'Gagal dibaca', 'Isi dari foto, atau minta foto ulang', s.exceptions.unread, { gate: 'red', review: 'none' }],
					['wait', 'Foto ulang', 'Menunggu foto baru dari petugas', s.exceptions.rephoto, { review: 'rephoto' }]
				] as const)
			: []
	);
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Dashboard - OCR-VLM System</title></svelte:head>

<div class="page-head">
	<div>
		<h1>{greeting}, {session.me?.username}</h1>
		<p>Ini kabar halaman tulisan tangan Anda dalam 7 hari terakhir.</p>
	</div>
	<div class="actions">
		<Bell />
		<a class="btn" href={resolve('/unggah')}>Unggah foto</a>
	</div>
</div>

{#if live.error}<p class="notice bad problem" role="alert">{live.error}</p>{/if}
{#if stats.error}
	<p class="notice bad problem" role="alert">
		Angka 7 hari terakhir tidak bisa dimuat. {stats.error} <button class="link" onclick={stats.load}>Coba lagi</button>
	</p>
{/if}

<div class="board">
	<div class="grid">
		{#if o}
			<section class="card kpi focus" aria-labelledby="todo-title">
				<h2 id="todo-title"><span class="badge"><Icon name="tinjau" /></span>Menunggu dicek</h2>
				<p class="big num" data-testid="todo">{count(live.todo)}</p>
				{#if live.todo}
					<p class="num">{waiting}</p>
					<a class="btn" href={resolve('/tinjau/[[id]]', {})}>Mulai mengecek</a>
				{:else}
					<p>Tidak ada halaman yang menunggu dicek.</p>
				{/if}
			</section>
		{:else if !live.error}
			<p class="muted">Menghitung halaman...</p>
		{/if}
		{#if s}
			<section class="card kpi half" aria-labelledby="read-title">
				<h2 id="read-title"><span class="badge"><Icon name="lembar" /></span>Dokumen diproses</h2>
				<p class="big num">{count(s.processed.total)}</p>
				<div>
					<div class="spark" aria-hidden="true">
						{#each dayTotals as n, i (i)}<i style:height="{(n / most) * 100}%"></i>{/each}
					</div>
					<p class="muted num">
						{#if !s.processed.previous}
							Belum ada pembanding dari 7 hari sebelumnya
						{:else if s.processed.total === s.processed.previous}
							Sama dengan 7 hari sebelumnya
						{:else}
							<span class={{ up: s.processed.total > s.processed.previous }}>
								{s.processed.total > s.processed.previous ? 'Naik' : 'Turun'}
								{percent(Math.abs(s.processed.total - s.processed.previous), s.processed.previous)}
							</span>
							dari {count(s.processed.previous)} pada 7 hari sebelumnya
						{/if}
					</p>
				</div>
			</section>
			<section class="card kpi half quality" aria-labelledby="right-title">
				<h2 id="right-title"><span class="badge"><Icon name="cocok" /></span>Akurasi ekstraksi</h2>
				{#if s.accuracy.fields}
					<p class="big num">{percent(s.accuracy.correct, s.accuracy.fields)}</p>
					<div>
						<div
							class="meter"
							aria-hidden="true"
							{@attach tip(() => ({
								title: `${count(s.accuracy.correct)} dari ${count(s.accuracy.fields)} isian benar`,
								text: `${count(wrong)} isian diubah pengecek, dari ${count(s.accuracy.pages)} halaman yang disetujui.`
							}))}
						>
							<i class="fill-quality" style:flex={s.accuracy.correct}></i>
							{#if wrong}<i class="fill-rest" style:flex={wrong}></i>{/if}
						</div>
						<p class="muted num">{count(s.accuracy.correct)} dari {count(s.accuracy.fields)} isian tidak perlu diubah pengecek</p>
					</div>
				{:else}
					<p>Belum ada data</p>
					<p class="muted">Dihitung setelah ada halaman yang disetujui.</p>
				{/if}
			</section>
			<section class="card kpi done" aria-labelledby="flow-title">
				<h2 id="flow-title"><span class="badge"><Icon name="alur" /></span>Status alur kerja</h2>
				{#if s.workflow.received}
					<p class="big num">{wholePercent(s.workflow.done, s.workflow.received)}</p>
					<div>
						<div class="meter" aria-hidden="true">
							{#if s.workflow.done}
								<i
									class="fill-green"
									style:flex={s.workflow.done}
									{@attach tip(() => ({
										title: `${count(s.workflow.done)} halaman selesai`,
										text: `${count(s.pipeline.accepted)} lolos otomatis dan ${count(s.pipeline.approved)} disetujui pengecek.`
									}))}
								></i>
							{/if}
							{#if s.workflow.running}
								<i
									class="fill-run"
									style:flex={s.workflow.running}
									{@attach tip(() => ({
										title: `${count(s.workflow.running)} halaman berjalan`,
										text: `${count(s.pipeline.reading)} antre atau sedang dibaca, ${count(s.pipeline.review)} menunggu dicek.`
									}))}
								></i>
							{/if}
							{#if s.workflow.stuck}
								<i
									class="fill-red"
									style:flex={s.workflow.stuck}
									{@attach tip(() => ({
										title: `${count(s.workflow.stuck)} halaman terkendala`,
										text: `${count(s.exceptions.unread)} gagal dibaca, ${count(s.exceptions.rephoto)} menunggu foto ulang.`
									}))}
								></i>
							{/if}
						</div>
						<p class="muted num">
							{count(s.workflow.done)} selesai, {count(s.workflow.running)} berjalan, {count(s.workflow.stuck)} terkendala
						</p>
					</div>
				{:else}
					<p>Belum ada data</p>
					<p class="muted">Belum ada halaman yang masuk dalam 7 hari terakhir.</p>
				{/if}
			</section>

			<DayBars days={s.processed.by_day} gates={s.processed.gates} />
			<Results gates={s.processed.gates} since={firstDay} />
			<Confidence ocr={s.ocr_confidence} />

			<section class="card w5" aria-labelledby="path-title">
				<div class="card-head"><h2 id="path-title">Alur persetujuan</h2></div>
				<ol class="path num">
					<li><span class="step"><Icon name="lembar" /></span><b>{count(s.pipeline.reading)}</b>Antre dan dibaca</li>
					<li class="now"><span class="step"><Icon name="tinjau" /></span><b>{count(s.pipeline.review)}</b>Menunggu dicek</li>
					<li><span class="step"><Icon name="cocok" /></span><b>{count(s.pipeline.approved)}</b>Disetujui</li>
					<li class="end"><span class="step"><Icon name="selesai" /></span><b>{count(s.workflow.done)}</b>Selesai</li>
				</ol>
				<p class="muted below">
					{#if s.workflow.done}
						Dari {count(s.workflow.done)} yang selesai, {count(s.pipeline.accepted)} lolos otomatis dan {count(s.pipeline.approved)} disetujui pengecek.
					{/if}
					{#if queued}{count(queued)} halaman menunggu giliran dibaca.{/if}
					{#if o?.schedule_window}
						Jadwal proses {o.schedule_window}{#if !o.processing_now_allowed && o.next_window_start}, mulai lagi {dayClock(
								o.next_window_start
							)}{/if}.
					{/if}
				</p>
			</section>
			<Newest />
			<section class="card side-by-side w3" aria-labelledby="attention-title">
				<div class="card-head"><h2 id="attention-title">Perlu perhatian</h2></div>
				{#if attention.some((a) => a[3])}
					<ul class="links">
						{#each attention.filter((a) => a[3]) as [tone, name, todo, n, filter] (name)}
							<li>
								<a href="{resolve('/data')}?{query({ ...filter, dari: firstDay })}">
									<Mark {tone} />
									<span>{name}<span class="muted">{todo}</span></span>
									<b class="num">{count(n)}</b>
								</a>
							</li>
						{/each}
					</ul>
				{:else}
					<p class="muted">Tidak ada yang perlu ditangani dari 7 hari terakhir.</p>
				{/if}
			</section>
		{/if}
		{#if session.me?.role === 'admin'}<Health brief />{/if}
	</div>
</div>

<style>
	.problem {
		margin-bottom: 16px;
	}
	.below {
		margin-top: 18px;
	}
</style>
