import { live } from './live.svelte';
import { shortName } from './text';
import type { Change, Me } from './types';

const GATHER_MS = 3000; // pages that finish close together become one message
const BROWSER_EVERY_MS = 60_000; // a long queue finishes a page every few seconds
const KEY = 'ocr-notifikasi';

export type BrowserState = 'unavailable' | 'off' | 'on' | 'blocked';

/** Tells the user about pages that started to need a check, in the page and through the browser. */
class Notify {
	/** What the message in the page shows; undefined when there is nothing to say. */
	message = $state.raw<{ total: number; books: string }>();
	browser = $state<BrowserState>('off');
	problem = $state('');

	#names = new Map<string, string>();
	#waiting = new Map<string, string>(); // page -> kind of book, since the message was last closed
	#missed = 0; // pages that came in while the stream was down; their kind is unknown
	#gather?: ReturnType<typeof setTimeout>;
	#lastBrowser = -Infinity;
	#pending?: ReturnType<typeof setTimeout>;
	#shown?: Notification;
	#seen?: number; // the last known number of pages to check
	#lost?: { base: number; since: number };

	constructor() {
		live.listen({
			change: (c) => this.#changed(c),
			lost: () => {
				if (this.#seen !== undefined) this.#lost ??= { base: this.#seen, since: 0 };
			},
			loaded: (todo) => this.#loaded(todo)
		});
	}

	start(me: Me) {
		this.reset();
		this.#names = new Map(me.profiles.map((p) => [p.name, shortName(p.project_name)]));
		this.#readBrowser();
	}

	reset() {
		this.close();
		this.#seen = this.#lost = undefined;
		this.#lastBrowser = -Infinity;
	}

	/** The user has seen it: the next message starts counting from zero. */
	close() {
		clearTimeout(this.#gather);
		clearTimeout(this.#pending);
		this.#gather = this.#pending = undefined;
		this.#waiting.clear();
		this.#missed = 0;
		this.message = undefined;
		this.#shown?.close();
		this.#shown = undefined;
	}

	#changed(c: Change) {
		if (c.located) return; // announced when it was read
		if (c.needs_review) {
			if (this.#waiting.has(c.page_id)) return;
			this.#waiting.set(c.page_id, this.#names.get(c.profile) ?? c.profile);
			if (this.#lost) this.#lost.since++;
			this.#soon();
		} else if (this.#waiting.delete(c.page_id)) {
			// Someone else has already decided on it.
			if (this.message) this.#update();
		}
	}

	#loaded(todo: number) {
		if (this.#lost) {
			if (!live.connected) return; // compare once changes come in again
			const missed = todo - this.#lost.base - this.#lost.since;
			this.#lost = undefined;
			if (missed > 0) {
				this.#missed += missed;
				this.#soon();
			}
		}
		this.#seen = todo;
	}

	#soon() {
		this.#gather ??= setTimeout(() => {
			this.#gather = undefined;
			this.#update();
			if (this.message) this.#tellBrowser();
		}, GATHER_MS);
	}

	#update() {
		const total = this.#waiting.size + this.#missed;
		const perBook = new Map<string, number>();
		for (const name of this.#waiting.values()) perBook.set(name, (perBook.get(name) ?? 0) + 1);
		const books = this.#missed ? '' : [...perBook].map(([name, n]) => `${n} ${name}`).join(', ');
		this.message = total ? { total, books } : undefined;
	}

	// Browser notifications: only while a tab is open, and only a number and the kind of book, because the
	// operating system may show them on a locked screen.

	#readBrowser() {
		this.problem = '';
		if (!('Notification' in window) || !window.isSecureContext) this.browser = 'unavailable';
		else if (Notification.permission === 'denied') this.browser = 'blocked';
		else this.browser = Notification.permission === 'granted' && localStorage.getItem(KEY) === 'on' ? 'on' : 'off';
	}

	async turnOn() {
		this.problem = '';
		const answer = await Notification.requestPermission();
		if (answer !== 'granted') {
			this.browser = answer === 'denied' ? 'blocked' : 'off';
			return;
		}
		try {
			new Notification('Notifikasi aktif', { body: 'Anda akan diberi tahu saat ada halaman yang perlu dicek.' });
		} catch {
			this.problem = 'Browser ini tidak bisa menampilkan notifikasi dari halaman web.'; // Chrome on Android
			return;
		}
		localStorage.setItem(KEY, 'on');
		this.browser = 'on';
	}

	turnOff() {
		localStorage.removeItem(KEY);
		this.browser = 'off';
	}

	#tellBrowser() {
		if (this.#pending || this.browser !== 'on') return;
		const wait = this.#lastBrowser + BROWSER_EVERY_MS - Date.now();
		this.#pending = setTimeout(
			() => {
				this.#pending = undefined;
				const m = this.message;
				if (!m || document.hasFocus()) return; // the message in the page is enough
				this.#shown?.close();
				// The same tag in every open tab, so two tabs do not show it twice.
				const tag = `ocr-${this.#waiting.keys().next().value ?? 'terlewat'}`;
				this.#shown = this.show(`${m.total} halaman perlu dicek`, m.books, tag);
				if (this.#shown) this.#lastBrowser = Date.now();
			},
			Math.max(0, wait)
		);
	}

	show(title: string, body: string, tag: string): Notification | undefined {
		if (this.browser !== 'on') return;
		try {
			const n = new Notification(title, { body, tag });
			n.onclick = () => {
				window.focus();
				n.close();
			};
			return n;
		} catch {
			return;
		}
	}
}

export const notify = new Notify();
