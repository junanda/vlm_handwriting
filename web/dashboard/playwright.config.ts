import { defineConfig } from '@playwright/test';

const port = 18200;

export default defineConfig({
	testDir: 'tests',
	workers: 1, // one server and one database schema for all tests
	reporter: 'list',
	use: { baseURL: `http://127.0.0.1:${port}`, channel: 'chrome', locale: 'id-ID' },
	webServer: {
		// The real API, PostgreSQL and RabbitMQ with a stand-in for the models.
		command: `uv run python -m tests.e2e_server ${port}`,
		cwd: '../..',
		url: `http://127.0.0.1:${port}/healthz`,
		gracefulShutdown: { signal: 'SIGTERM', timeout: 15_000 }
	}
});
