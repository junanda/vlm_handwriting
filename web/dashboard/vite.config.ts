import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		sveltekit({
			compilerOptions: { runes: ({ filename }) => (filename.split(/[/\\]/).includes('node_modules') ? undefined : true) },
			// One HTML shell for every route; FastAPI serves it from build/ (app/entrypoints/dashboard.py).
			adapter: adapter({ fallback: 'index.html' }),
			paths: { base: '/admin' },
			// The server may have no internet and pages hold health data: nothing is loaded from or sent elsewhere.
			csp: {
				mode: 'hash',
				directives: {
					'default-src': ['self'],
					'script-src': ['self'],
					'style-src': ['self', 'unsafe-inline'],
					'img-src': ['self', 'data:', 'blob:'],
					'object-src': ['none'],
					'base-uri': ['none'],
					'form-action': ['self']
				}
			}
		})
	],
	server: { proxy: { '/v1': 'http://127.0.0.1:8100', '/review': 'http://127.0.0.1:8100' } }
});
