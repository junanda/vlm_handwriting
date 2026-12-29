import { api } from './api';
import { notify } from './notify.svelte';
import type { Health } from './types';

const EVERY_MS = 30_000;

function problemsOf(h: Health): string[] {
	return [
		...h.model_servers.filter((m) => !m.ok).map((m) => `server model ${m.name === 'ocr' ? 'OCR' : 'VLM'} tidak menjawab`),
		...(h.workers.ok ? [] : ['tidak ada worker yang berjalan']),
		...(h.rabbitmq.ok ? [] : ['RabbitMQ tidak menjawab']),
		// Without a worker or RabbitMQ the queue stands still anyway; one message is enough.
		...(h.queue.ok || !h.workers.ok || !h.rabbitmq.ok ? [] : ['antrean tidak bergerak']),
		...(h.disk.ok ? [] : ['penyimpanan foto hampir penuh'])
	];
}

/** Health of the system, checked for admins while the dashboard is open, also in a background tab. */
class System {
	health = $state.raw<Health>();
	error = $state('');
	/** Problems seen in two checks in a row: a server that is busy for a moment is not an alarm. */
	problems = $state.raw<string[]>([]);

	#before: string[] = [];
	#timer?: ReturnType<typeof setInterval>;
	#run = 0;

	start() {
		this.stop();
		this.load();
		this.#timer = setInterval(() => this.load(), EVERY_MS);
	}

	stop() {
		this.#run++;
		clearInterval(this.#timer);
		this.health = undefined;
		this.error = '';
		this.problems = this.#before = [];
	}

	async load() {
		const run = this.#run;
		try {
			const health = await api<Health>('/v1/admin/health');
			if (run !== this.#run) return;
			this.health = health;
			this.error = '';
			const now = problemsOf(health);
			const lasting = now.filter((p) => this.#before.includes(p));
			const added = lasting.filter((p) => !this.problems.includes(p));
			if (added.length && !document.hasFocus()) notify.show('OCR-VLM System: ada masalah', added.join(', '), `ocr-masalah-${added.join()}`);
			this.#before = now;
			this.problems = lasting;
		} catch (e) {
			if (run === this.#run) this.error = (e as Error).message;
		}
	}
}

export const system = new System();
