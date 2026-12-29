import { expect, test, type Page } from '@playwright/test';
import { chooser, failOnPageErrors, login, PASSWORD, photo } from './helpers.ts';

failOnPageErrors();

const toast = (page: Page) => page.getByRole('status').locator('.toast').filter({ hasText: 'baru perlu dicek' });

/** Sends photos as `name` without opening the dashboard; `shade` 20 needs a check, 200 does not. */
async function send(page: Page, name: string, files: [string, number][], profile = 'logbook_operasional') {
	const other = await page.context().browser()!.newContext({ baseURL: new URL(page.url()).origin });
	await other.request.post('/v1/review/login', { data: { username: name, password: PASSWORD } });
	const ids: string[] = [];
	for (const [file, shade] of files) {
		const r = await other.request.post('/v1/admin/pages', {
			headers: { 'X-Requested-With': 'dashboard' },
			multipart: { profile, file: await photo(page, file, shade) }
		});
		expect(r.status()).toBe(202);
		ids.push((await r.json()).page_id);
	}
	return { ids, request: other.request, close: () => other.close() };
}

/** Records browser notifications instead of showing them, with the window in the background. */
async function recordNotifications(page: Page) {
	await page.addInitScript(() => {
		const shown: { title: string; body: string }[] = [];
		class Fake {
			static permission = 'default';
			static async requestPermission() {
				return (Fake.permission = 'granted');
			}
			onclick = null;
			constructor(title: string, options: { body: string }) {
				shown.push({ title, body: options.body });
			}
			close() {}
		}
		Object.assign(window, { Notification: Fake, shown });
		document.hasFocus = () => false;
	});
	return () => page.evaluate(() => (window as unknown as { shown: { title: string; body: string }[] }).shown);
}

test('halaman baru digabung menjadi satu pemberitahuan, hanya dari proyek sendiri', async ({ page }) => {
	await login(page, 'rina');
	const health = await send(page, 'kepala', [['kesehatan-n1.jpg', 20]], 'catatan_kesehatan');
	const log = await send(page, 'kepala', [['n1.jpg', 20], ['n2.jpg', 20], ['n3.jpg', 200]]);
	await expect(toast(page)).toContainText('2 halaman baru perlu dicek', { timeout: 10_000 });
	await expect(toast(page)).toContainText('2 Logbook Operasional');
	await expect(page.getByText('Kesehatan')).toHaveCount(0);

	// Once someone else decides on a page it is no longer announced.
	const d = await (await log.request.get(`/v1/review/pages/${log.ids[0]}`)).json();
	await log.request.post(`/v1/review/pages/${log.ids[0]}`, {
		data: { decision: 'rephoto', note: 'buram', version: d.page.version }
	});
	await expect(toast(page)).toContainText('1 halaman baru perlu dicek');
	await page.getByRole('button', { name: 'Tutup' }).click();
	await expect(toast(page)).toHaveCount(0);

	// The next message starts from zero.
	const more = await send(page, 'kepala', [['n4.jpg', 20]]);
	await expect(toast(page)).toContainText('1 halaman baru perlu dicek', { timeout: 10_000 });
	for (const c of [health, log, more]) await c.close();
});

test('halaman yang masuk saat koneksi putus tetap diberitahukan', async ({ page }) => {
	await page.addInitScript(() => {
		const Real = window.EventSource;
		window.EventSource = class extends Real {
			constructor(url: string) {
				super(url);
				Object.assign(window, { stream: this });
			}
		};
	});
	await login(page, 'rina');
	await expect(page.getByTestId('todo')).toBeVisible();
	await page.route('/v1/admin/stream', (r) => r.fulfill({ status: 502 }));
	await page.evaluate(() => {
		const { stream } = window as unknown as { stream: EventSource };
		stream.close();
		stream.dispatchEvent(new Event('error'));
	});
	await expect(page.getByText('Sambungan ke server terputus')).toBeVisible({ timeout: 10_000 });
	const sent = await send(page, 'kepala', [['putus-1.jpg', 20], ['putus-2.jpg', 20]]);
	await page.waitForTimeout(1500);
	await page.unroute('/v1/admin/stream');
	await expect(toast(page)).toContainText('2 halaman baru perlu dicek', { timeout: 25_000 });
	await sent.close();
});

test('notifikasi browser: dinyalakan pengguna, tanpa isi halaman, bisa dimatikan', async ({ page }) => {
	const shown = await recordNotifications(page);
	await login(page, 'rina');
	const first = await send(page, 'kepala', [['b1.jpg', 20]]);
	await expect(toast(page)).toBeVisible({ timeout: 10_000 });
	expect(await shown()).toEqual([]); // not asked for
	await page.getByRole('button', { name: 'Tutup' }).click();

	await page.getByRole('button', { name: /^Pemberitahuan/ }).click();
	await page.getByRole('button', { name: 'Nyalakan notifikasi' }).click();
	await expect(page.getByText('Notifikasi browser aktif')).toBeVisible();
	const second = await send(page, 'kepala', [['b2.jpg', 20], ['b3.jpg', 20]]);
	await expect.poll(shown, { timeout: 10_000 }).toEqual([
		{ title: 'Notifikasi aktif', body: expect.any(String) },
		{ title: '2 halaman perlu dicek', body: '2 Logbook Operasional' }
	]);
	// More pages within a minute change the message in the page, but do not ring again.
	const third = await send(page, 'kepala', [['b4.jpg', 20]]);
	await expect(toast(page)).toContainText('3 halaman baru', { timeout: 10_000 });
	expect(await shown()).toHaveLength(2);
	await page.getByRole('button', { name: 'Matikan' }).click();
	await expect(page.getByRole('button', { name: 'Nyalakan notifikasi' })).toBeVisible();
	for (const c of [first, second, third]) await c.close();
});

test('masalah sistem diperingatkan ke admin setelah dua kali terlihat, dan hilang saat pulih', async ({ page }) => {
	const shown = await recordNotifications(page);
	await page.clock.install();
	let ok = false;
	await page.route('/v1/admin/health', async (r) => {
		const res = await r.fetch();
		const body = await res.json();
		body.model_servers[0].ok = ok;
		if (!ok) body.queue = { ok: false, queued: 4, idle_s: 1200 };
		await r.fulfill({ response: res, json: body });
	});
	await login(page, 'kepala');
	await page.getByRole('button', { name: /^Pemberitahuan/ }).click();
	await page.getByRole('button', { name: 'Nyalakan notifikasi' }).click();
	const warning = page.getByText('Ada masalah: server model VLM tidak menjawab, antrean tidak bergerak.');
	await expect(warning).toHaveCount(0); // seen once: may be a moment
	await page.clock.runFor(31_000);
	await expect(warning).toBeVisible();
	await page.clock.runFor(31_000);
	const alarms = (await shown()).filter((n) => n.title.includes('masalah'));
	expect(alarms).toHaveLength(1); // not repeated while it lasts
	await page.getByRole('link', { name: 'Proses' }).click();
	await expect(page.getByText('4 halaman menunggu')).toBeVisible();
	await page.getByRole('link', { name: 'Data', exact: true }).click();
	await expect(page.getByRole('link', { name: 'Lihat kondisi sistem' })).toBeVisible();
	ok = true;
	await page.clock.runFor(31_000);
	await expect(page.getByText('Ada masalah')).toHaveCount(0);
});

test('UI review: antrean dan judul berubah sendiri, fokus tidak hilang', async ({ page }) => {
	await login(page, 'rina');
	const first = await send(page, 'kepala', [['r1.jpg', 20]]);
	await expect(toast(page)).toBeVisible({ timeout: 10_000 });
	await page.goto('/review/');
	const items = page.locator('#items button');
	await expect(items.first()).toBeVisible();
	const before = await items.count();
	await items.first().focus();
	const second = await send(page, 'kepala', [['r2.jpg', 20]]);
	await expect(items).toHaveCount(before + 1, { timeout: 5000 });
	await expect(items.first()).toBeFocused();
	await expect(page).toHaveTitle(`(${before + 1}) Review hasil OCR`);
	await first.close();
	await second.close();
});
