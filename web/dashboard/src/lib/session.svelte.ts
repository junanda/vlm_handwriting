import { api, ApiError, setOnExpired } from './api';
import { kept } from './draft.svelte';
import { live } from './live.svelte';
import { notify } from './notify.svelte';
import { system } from './system.svelte';
import type { Me } from './types';
import { uploads } from './uploads.svelte';

class Session {
	me = $state.raw<Me>();
	state = $state<'loading' | 'unreachable' | 'login' | 'ready'>('loading');
	error = $state('');
	/** The user signed out here, as opposed to never having signed in. */
	left = $state(false);
	#last = '';

	constructor() {
		setOnExpired(() => {
			this.#stop();
			this.state = 'login';
		});
	}

	#stop() {
		live.stop();
		system.stop();
		notify.reset();
	}

	async load() {
		try {
			const me = await api<Me>('/v1/review/me');
			if (this.#last !== me.username) {
				// After an expired session the same person keeps the list and the unsaved edits.
				uploads.reset();
				kept.clear();
			}
			this.#last = me.username;
			this.me = me;
			this.state = 'ready';
			this.left = false;
			notify.start(me);
			live.start();
			if (me.role === 'admin') system.start();
		} catch (e) {
			if ((e as ApiError).status === 401) return;
			this.error = (e as Error).message;
			this.state = 'unreachable';
		}
	}

	/** After the document types changed: the lists to choose from follow without signing in again. */
	async refresh() {
		this.me = await api<Me>('/v1/review/me');
	}

	async login(username: string, password: string) {
		await api('/v1/review/login', { username, password });
		await this.load();
	}

	async logout() {
		await api('/v1/review/logout', undefined, 'POST');
		this.#stop();
		uploads.reset();
		kept.clear();
		this.#last = '';
		this.me = undefined;
		this.left = true;
		this.state = 'login';
	}

	projectName(profile: string): string {
		return this.me?.profiles.find((p) => p.name === profile)?.project_name.split(' / ')[0] ?? profile;
	}
}

export const session = new Session();
