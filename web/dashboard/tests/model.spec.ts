import { expect, test, type Page } from '@playwright/test';
import { failOnPageErrors, login, readPage } from './helpers.ts';

// The last test makes the page fail on purpose, the way an API without `history` does.
failOnPageErrors(/reading 'find'/);

const SERVER = 'http://127.0.0.1:18201/v1';
const history = (page: Page) => page.getByRole('region', { name: 'Riwayat' });
const vlm = (page: Page) => page.getByRole('group', { name: 'Model VLM' });

async function chooseNewModel(page: Page) {
	await vlm(page).getByLabel('Server model VLM').selectOption(SERVER);
	await vlm(page).getByLabel('Model VLM', { exact: true }).selectOption('model-baru');
}

test('model: uji pada satu foto, simpan, lalu kembali ke pengaturan server', async ({ page }) => {
	await login(page, 'kepala');
	const before = await readPage(page, 'model-1.jpg', 200);
	await page.getByRole('link', { name: 'Model', exact: true }).click();
	await expect(page.getByText('belum pernah diubah dari dashboard')).toBeVisible();
	await expect(page.getByRole('button', { name: 'Simpan dan pakai' })).toHaveCount(0); // nothing changed yet

	await vlm(page).getByLabel('Server model VLM').selectOption(SERVER);
	await page.getByRole('button', { name: 'Uji pengaturan ini' }).click();
	await expect(vlm(page).getByLabel('Model VLM', { exact: true })).toBeFocused(); // a model must be chosen first
	await chooseNewModel(page);
	await expect(page.getByText('dan belum diuji')).toBeVisible();
	await page.getByLabel('Halaman', { exact: true }).selectOption(before);
	await page.getByRole('button', { name: 'Uji pengaturan ini' }).click();
	const difference = page.getByRole('row', { name: /Baris 2: Aktivitas atau temuan/ });
	await expect(difference).toContainText('Cek olie', { timeout: 15_000 });
	await expect(page.getByText(/^\d+ dari \d+ isian sama dengan hasil baca sekarang\.$/)).toBeVisible();
	await expect(page.getByText('sudah diuji')).toBeVisible();
	await vlm(page).getByLabel(/Sisi terpanjang/).fill('1200');
	await expect(page.getByText('dan belum diuji')).toBeVisible();
	await expect(page.getByText('memakai pengaturan sebelum perubahan terakhir')).toBeVisible();

	await page.getByRole('button', { name: 'Simpan dan pakai' }).click();
	await expect(page.getByText('Versi 1 disimpan')).toBeVisible();
	await expect(history(page)).toContainText('model-baru');
	await expect(history(page)).toContainText('kepala');
	const after = await readPage(page, 'model-2.jpg', 200);
	await page.goto(`/admin/data/${after}`);
	await expect(page.getByText('(versi 1)')).toBeVisible();
	await expect(page.getByText('Cek olie')).toBeVisible();
	await page.goto(`/admin/data/${before}`);
	await expect(page.getByText('(pengaturan server)')).toBeVisible();
	await expect(page.getByText('memakai halaman ini untuk menguji')).toBeVisible();
	await expect(page.getByText('Cek olie')).toHaveCount(0); // the trial left the page alone

	await page.goto('/admin/model');
	await page.getByRole('button', { name: 'Pakai lagi pengaturan server' }).click();
	await page.getByRole('button', { name: 'Ya, pakai pengaturan server' }).click();
	await expect(page.getByText('Versi 2 disimpan')).toBeVisible();
	await expect(page.getByText('mengikuti pengaturan server').first()).toBeVisible();
	await expect(vlm(page).getByLabel('Server model VLM')).toHaveValue('http://127.0.0.1:9/v1');
	await expect(history(page).getByRole('button', { name: 'Pakai lagi versi 1' })).toBeVisible();
});

test('model: dua admin mengubah bersamaan, yang kedua diberi tahu', async ({ page }) => {
	await login(page, 'kepala', '/admin/model');
	await vlm(page).getByLabel(/Sisi terpanjang/).fill('1500');
	const config = await (await page.request.get('/v1/admin/config')).json();
	const put = (data: object) => page.request.put('/v1/admin/config', { data });
	const old = Object.fromEntries(
		['pipeline_mode', 'vlm_base_url', 'vlm_model', 'img_max_side', 'ocr_base_url', 'ocr_model', 'ocr_max_side', 'ocr_word_conf'].map((k) => [
			k,
			config.settings[k].value
		])
	);
	expect((await put({ base_version: config.latest, settings: { ...old, img_max_side: 1100 } })).status()).toBe(200);
	await page.getByRole('button', { name: 'Simpan dan pakai' }).click();
	await expect(page.getByText('baru saja diubah oleh kepala')).toBeVisible();
	await expect(vlm(page).getByLabel(/Sisi terpanjang/)).toHaveValue('1500'); // what was typed is still there
	await page.getByRole('alert').getByRole('button', { name: 'Muat ulang pengaturan' }).click();
	await expect(vlm(page).getByLabel(/Sisi terpanjang/)).toHaveValue('1100');
	expect((await put({ base_version: config.latest + 1, restore: 0 })).status()).toBe(200);
});

test('model: layar HP dan peringatan worker lama', async ({ page }) => {
	await page.setViewportSize({ width: 375, height: 800 });
	await page.route('/v1/admin/config', async (r) => {
		const res = await r.fetch();
		const body = await res.json();
		delete body.workers[0].config.config_version;
		await r.fulfill({ response: res, json: body });
	});
	await login(page, 'kepala', '/admin/model');
	await expect(page.getByText('mengabaikan pengaturan dari dashboard')).toBeVisible();
	await chooseNewModel(page);
	await expect(page.getByRole('button', { name: 'Simpan dan pakai' })).toBeVisible();
	expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test('halaman yang gagal tampil menjelaskan apa yang harus dilakukan', async ({ page }) => {
	await page.route('/v1/admin/config', (r) => r.fulfill({ json: { settings: {}, profiles: [], workers: [] } }));
	await login(page, 'kepala', '/admin/model');
	await expect(page.getByRole('heading', { name: 'Halaman ini gagal ditampilkan' })).toBeVisible();
	await expect(page.getByText('Jalankan ulang keduanya')).toBeVisible();
	await page.goto('/admin/tidak-ada');
	await expect(page.getByRole('heading', { name: 'Menu tidak ditemukan' })).toBeVisible();
});
