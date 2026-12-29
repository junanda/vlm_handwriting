import { api, fail, type ApiError } from './api';
import { live } from './live.svelte';
import type { Change, PageState } from './types';

const PARALLEL = 3;
const IDS_PER_REQUEST = 50;

export class Upload {
	step = $state<'waiting' | 'sending' | 'sent' | 'failed'>('waiting');
	progress = $state(0); // 0..1
	error = $state('');
	canRetry = $state(false);
	duplicate = $state(false);
	page = $state.raw<PageState>();
	xhr?: XMLHttpRequest;

	constructor(
		readonly key: number,
		readonly file: File,
		readonly profile: string
	) {}
}

/** Photos sent from this tab. They live outside the page component so changing menu does not stop them. */
class Uploads {
	items = $state.raw<Upload[]>([]);
	active = $derived(this.items.filter((u) => u.step === 'waiting' || u.step === 'sending').length);
	sent = $derived(this.items.filter((u) => u.step === 'sent').length);
	failed = $derived(this.items.filter((u) => u.step === 'failed').length);

	#key = 0;
	#early = new Map<string, Change>(); // changes that arrived before the upload's own response

	add(files: Iterable<File>, profile: string) {
		this.items = [...this.items, ...Array.from(files, (f) => new Upload(this.#key++, f, profile))];
		this.#next();
	}

	retry(u: Upload) {
		u.step = 'waiting';
		u.error = '';
		this.#next();
	}

	retryAll() {
		for (const u of this.items) if (u.step === 'failed' && u.canRetry) this.retry(u);
	}

	clearSent() {
		this.items = this.items.filter((u) => u.step !== 'sent');
	}

	/** Another person may use this browser next. */
	reset() {
		const old = this.items;
		this.items = [];
		this.#early.clear();
		for (const u of old) u.xhr?.abort();
	}

	changed(c: Change) {
		const mine = this.items.filter((u) => u.page?.page_id === c.page_id);
		for (const u of mine) u.page = c;
		if (!mine.length && this.active) this.#early.set(c.page_id, c);
	}

	/** After a broken stream: ask for the pages that were still being read. */
	async recheck() {
		const open = this.items.filter((u) => u.page && (u.page.status === 'queued' || u.page.status === 'processing'));
		for (let i = 0; i < open.length; i += IDS_PER_REQUEST) {
			const ids = open.slice(i, i + IDS_PER_REQUEST).map((u) => `page_id=${u.page!.page_id}`);
			try {
				const { items } = await api<{ items: PageState[] }>(`/v1/admin/pages?limit=200&${ids.join('&')}`);
				for (const p of items) for (const u of open) if (u.page?.page_id === p.page_id) u.page = p;
			} catch {
				return; // the next reconnect asks again
			}
		}
	}

	#next() {
		let free = PARALLEL - this.items.filter((u) => u.step === 'sending').length;
		for (const u of this.items) {
			if (free <= 0) break;
			if (u.step !== 'waiting') continue;
			free--;
			this.#send(u);
		}
	}

	#send(u: Upload) {
		u.step = 'sending';
		u.progress = 0;
		const form = new FormData();
		form.append('profile', u.profile);
		form.append('file', u.file);
		// fetch() cannot report upload progress.
		const xhr = (u.xhr = new XMLHttpRequest());
		xhr.open('POST', '/v1/admin/pages');
		xhr.setRequestHeader('X-Requested-With', 'dashboard');
		xhr.responseType = 'json';
		xhr.upload.onprogress = (e) => {
			if (e.lengthComputable) u.progress = e.loaded / e.total;
		};
		xhr.onloadend = () => {
			u.xhr = undefined;
			if (!this.items.includes(u)) return; // reset() while sending
			if (xhr.status === 200 || xhr.status === 202) {
				const body = xhr.response as PageState & { duplicate: boolean };
				u.page = this.#early.get(body.page_id) ?? body;
				u.duplicate = body.duplicate;
				u.step = 'sent';
			} else {
				const e: ApiError = fail(xhr.status, xhr.response);
				u.error = e.status === 401 ? 'Sesi berakhir sebelum foto terkirim.' : e.message;
				u.canRetry = e.status === 0 || e.status === 401 || e.status >= 500; // a refused file stays refused
				u.step = 'failed';
			}
			if (!this.active) this.#early.clear();
			this.#next();
		};
		xhr.send(form);
	}
}

export const uploads = new Uploads();
live.listen({ change: (c) => uploads.changed(c), ready: () => uploads.recheck() });
