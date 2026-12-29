import { untrack } from 'svelte';
import { api } from './api';
import { live } from './live.svelte';
import type { Stats } from './types';

const EVERY_MS = 3000;

/** The figures of the last 7 days, loaded again when pages change. Call while a component is created. */
export function followStats() {
	let data = $state.raw<Stats>();
	let error = $state('');
	let timer: ReturnType<typeof setTimeout> | undefined;
	let gone = false;

	async function load() {
		try {
			const now = await api<Stats>('/v1/admin/stats');
			if (gone) return;
			data = now;
			error = '';
		} catch (e) {
			error = (e as Error).message;
		}
	}

	$effect(() => {
		if (!live.loadedAt) return;
		untrack(() => {
			timer ??= setTimeout(
				async () => {
					await load();
					timer = undefined;
				},
				data ? EVERY_MS : 0
			);
		});
	});
	$effect(() => () => {
		gone = true;
		clearTimeout(timer);
	});

	return {
		get data() {
			return data;
		},
		get error() {
			return error;
		},
		load
	};
}
