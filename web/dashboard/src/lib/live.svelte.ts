import { api } from './api';
import type { Change, Overview } from './types';

const REFRESH_MS = 1000;
const RETRY_MS = [2000, 5000, 15000];

/** The event stream and the overview numbers that follow it. */
class Live {
	overview = $state.raw<Overview>();
	loadedAt = $state.raw<Date>();
	error = $state('');
	connected = $state(false);
	todo = $derived.by(() => {
		const t = this.overview?.todo;
		return t ? t.red + t.yellow + t.green : 0;
	});

	#listeners = new Set<(c: Change) => void>();
	/** The stream (re)started: changes since the last one were missed. */
	onReady: () => void = () => {};

	#source?: EventSource;
	#retry?: ReturnType<typeof setTimeout>;
	#failures = 0;
	#refresh?: ReturnType<typeof setTimeout>;
	#run = 0; // raised by stop(), so answers for the previous user are dropped

	/** Calls fn for every page change; returns the function that stops it. */
	listen(fn: (c: Change) => void): () => void {
		this.#listeners.add(fn);
		return () => this.#listeners.delete(fn);
	}

	start() {
		this.stop();
		this.#connect();
		this.refresh();
	}

	stop() {
		this.#run++;
		this.#source?.close();
		clearTimeout(this.#retry);
		clearTimeout(this.#refresh);
		this.#refresh = undefined;
		this.#failures = 0;
		this.connected = false;
		this.overview = this.loadedAt = undefined;
		this.error = '';
	}

	#connect() {
		const source = (this.#source = new EventSource('/v1/admin/stream'));
		source.addEventListener('ready', () => {
			this.connected = true;
			this.#failures = 0;
			this.#soon();
			this.onReady();
		});
		source.addEventListener('page', (e) => {
			const change: Change = JSON.parse(e.data);
			for (const fn of this.#listeners) fn(change);
			this.#soon();
		});
		source.onerror = () => {
			this.connected = false;
			// The browser reconnects a dropped stream itself, but gives up when it gets an HTTP error.
			if (source.readyState !== EventSource.CLOSED) return;
			this.#retry = setTimeout(
				async () => {
					const run = this.#run;
					await this.refresh(); // shows the login form when the session has ended
					if (run === this.#run) this.#connect();
				},
				RETRY_MS[Math.min(this.#failures++, RETRY_MS.length - 1)]
			);
		};
	}

	/** Many pages can change at once; load the numbers at most once per REFRESH_MS. */
	#soon() {
		this.#refresh ??= setTimeout(async () => {
			const run = this.#run;
			await this.refresh();
			if (run === this.#run) this.#refresh = undefined;
		}, REFRESH_MS);
	}

	async refresh() {
		const run = this.#run;
		try {
			const overview = await api<Overview>('/v1/admin/overview');
			if (run !== this.#run) return;
			this.overview = overview;
			this.loadedAt = new Date();
			this.error = '';
		} catch (e) {
			if (run === this.#run) this.error = (e as Error).message;
		}
	}
}

export const live = new Live();
