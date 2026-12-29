<script lang="ts">
	import AdminOnly from '#lib/AdminOnly.svelte';
	import Health from '#lib/Health.svelte';
	import { live } from '#lib/live.svelte.ts';
	import Log from '#lib/Log.svelte';
	import Reading from '#lib/Reading.svelte';
	import StageTimes from '#lib/StageTimes.svelte';
	import Unread from '#lib/Unread.svelte';
</script>

<svelte:head><title>{live.todo ? `(${live.todo}) ` : ''}Proses - OCR-VLM System</title></svelte:head>

<AdminOnly title="Proses" intro="Yang sedang dikerjakan sistem, dan apa yang bermasalah.">
	<Health />
	<Unread />
	<Reading />
	<StageTimes />
	<Log />
</AdminOnly>
