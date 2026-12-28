import { api, ApiError, setOnExpired } from './api';
import { live } from './live.svelte';
import type { Me } from './types';
import { uploads } from './uploads.svelte';

class Session {
	me = $state.raw<Me>();
	state = $state<'loading' | 'unreachable' | 'login' | 'ready'>('loading');
	error = $state('');
	#last = '';

	constructor() {
		setOnExpired(() => {
			live.stop();
			this.state = 'login';
		});
	}

	async load() {
		try {
			const me = await api<Me>('/v1/review/me');
			if (this.#last !== me.username) uploads.reset(); // after an expired session the same person keeps the list
			this.#last = me.username;
			this.me = me;
			this.state = 'ready';
			live.start();
		} catch (e) {
			if ((e as ApiError).status === 401) return;
			this.error = (e as Error).message;
			this.state = 'unreachable';
		}
	}

	async login(username: string, password: string) {
		await api('/v1/review/login', { username, password });
		await this.load();
	}

	async logout() {
		await api('/v1/review/logout', undefined, 'POST');
		live.stop();
		uploads.reset();
		this.#last = '';
		this.me = undefined;
		this.state = 'login';
	}

	projectName(profile: string): string {
		return this.me?.profiles.find((p) => p.name === profile)?.project_name.split(' / ')[0] ?? profile;
	}
}

export const session = new Session();
