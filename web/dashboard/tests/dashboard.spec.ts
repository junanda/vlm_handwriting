import { expect, test, type Page } from '@playwright/test';

const PASSWORD = 'kata-sandi-e2e';

async function login(page: Page, name: string, path = '/admin/') {
	await page.goto(path);
	await page.getByLabel('Nama pengguna').fill(name);
	await page.getByLabel('Password').fill(PASSWORD);
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(page.getByRole('navigation')).toBeVisible();
}

/** A real JPEG drawn in the browser; `shade` picks the gate (see tests/e2e_server.py). */
async function photo(page: Page, name: string, shade: number) {
	const b64 = await page.evaluate((v) => {
		const c = document.createElement('canvas');
		c.width = 64;
		c.height = 48;
		const g = c.getContext('2d')!;
		g.fillStyle = `rgb(${v},${v},${v})`;
		g.fillRect(0, 0, 64, 48);
		return c.toDataURL('image/jpeg').split(',')[1];
	}, shade);
	// Bytes after the end of the JPEG make each file unique, so tests do not collide as duplicates.
	return { name, mimeType: 'image/jpeg', buffer: Buffer.concat([Buffer.from(b64, 'base64'), Buffer.from(name)]) };
}

const chooser = (page: Page) => page.locator('input[type=file]');
const row = (page: Page, name: string) => page.getByRole('listitem').filter({ hasText: name });

let errors: string[];
test.beforeEach(({ page }) => {
	errors = [];
	page.on('pageerror', (e) => errors.push(String(e)));
	page.on('console', (m) => {
		if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) errors.push(m.text());
	});
});
test.afterEach(() => expect(errors).toEqual([])); // a blocked resource (CSP) is an error too

test('masuk: password salah ditolak, lalu halaman yang dituju terbuka', async ({ page }) => {
	await page.goto('/admin/unggah');
	await page.getByLabel('Nama pengguna').fill('rina');
	await page.getByLabel('Password').fill('salah-sekali');
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(page.getByRole('alert')).not.toBeEmpty();
	await page.getByLabel('Password').fill(PASSWORD);
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(page.getByRole('heading', { name: 'Unggah foto' })).toBeVisible();
	await page.getByRole('button', { name: 'Keluar' }).click();
	await expect(page.getByLabel('Password')).toBeVisible();
});

test('20 berkas: 19 selesai dibaca, PDF ditolak dengan alasan', async ({ page }) => {
	await login(page, 'rina', '/admin/unggah');
	await expect(page.getByLabel('Jenis buku')).toHaveValue(/logbook/i); // only one project: nothing to choose
	const files = [];
	for (let i = 0; i < 19; i++) files.push(await photo(page, `foto-${i}-.jpg`, i < 2 ? 20 : 200));
	files.push({ name: 'surat.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 bukan foto') });
	await chooser(page).setInputFiles(files);
	await expect(page.getByTestId('summary')).toHaveText('19 terkirim, 1 gagal');
	await expect(row(page, 'surat.pdf').locator('.error')).not.toBeEmpty();
	await expect(row(page, 'surat.pdf').getByRole('button')).toHaveCount(0); // retrying cannot help
	await expect(page.getByText('Hijau: selesai')).toHaveCount(17, { timeout: 20_000 }); // no reload
	await expect(page.getByText('Kuning: perlu dicek')).toHaveCount(2);
	await expect(page.getByRole('link', { name: /Tinjau/ })).toContainText('2');
	await expect(page).toHaveTitle(/^\(2\) /);

	// Changing menu keeps the list.
	await page.getByRole('link', { name: 'Ringkasan' }).click();
	await expect(page.getByTestId('todo')).toHaveText('2');
	await expect(page.getByText('Kesehatan sistem')).toHaveCount(0); // admins only
	await page.getByRole('link', { name: 'Unggah' }).click();
	await expect(row(page, 'surat.pdf')).toBeVisible();
});

test('foto yang sama ditandai dan ditautkan ke halaman lama', async ({ page }) => {
	await login(page, 'rina', '/admin/unggah');
	const same = await photo(page, 'kembar.jpg', 200);
	await chooser(page).setInputFiles(same);
	await expect(row(page, 'kembar.jpg').getByText('Hijau: selesai')).toBeVisible();
	const first = await row(page, 'kembar.jpg').getByRole('link').getAttribute('href');
	await chooser(page).setInputFiles(same);
	const again = row(page, 'kembar.jpg').first();
	await expect(again).toContainText('Sudah pernah dikirim');
	await expect(again.getByRole('link', { name: /Buka halaman lama/ })).toHaveAttribute('href', first!);
});

test('gagal karena jaringan bisa diulang per berkas', async ({ page }) => {
	await login(page, 'rina', '/admin/unggah');
	await page.route('/v1/admin/pages', (r) => r.abort(), { times: 1 });
	await chooser(page).setInputFiles(await photo(page, 'putus.jpg', 200));
	await expect(row(page, 'putus.jpg')).toContainText('tidak bisa dihubungi');
	await row(page, 'putus.jpg').getByRole('button', { name: 'Ulangi' }).click();
	await expect(row(page, 'putus.jpg').getByText('Hijau: selesai')).toBeVisible();
});

test('admin harus memilih jenis buku, dan melihat kesehatan sistem', async ({ page }) => {
	await login(page, 'kepala');
	const health = page.getByRole('region', { name: 'Kesehatan sistem' });
	await expect(health.getByText('Tidak menjawab')).toBeVisible(); // no model server in this test
	await expect(health.locator('dt').first()).toHaveText('Server model VLM'); // problems first
	await expect(health).toContainText('1 berjalan');
	await page.getByRole('link', { name: 'Unggah' }).click();
	await page.getByRole('button', { name: 'Pilih foto' }).click();
	await expect(page.getByRole('alert')).toHaveText('Pilih jenis buku dulu.');
	await expect(page.getByLabel('Jenis buku')).toBeFocused();
	await page.getByLabel('Jenis buku').selectOption({ index: 1 });
	const opened = page.waitForEvent('filechooser');
	await page.getByRole('button', { name: 'Pilih foto' }).click();
	await (await opened).setFiles(await photo(page, 'admin.jpg', 200));
	await expect(row(page, 'admin.jpg').getByText('Hijau: selesai')).toBeVisible();
});

test('angka berubah di tab lain dalam 5 detik, dan pulih setelah koneksi putus', async ({ page, context }) => {
	await login(page, 'kepala');
	const todo = page.getByTestId('todo');
	const before = Number(await todo.textContent());
	const other = await context.newPage();
	await other.goto('/admin/unggah');
	await other.getByLabel('Jenis buku').selectOption('logbook_operasional');
	await chooser(other).setInputFiles(await photo(other, 'langsung.jpg', 20));
	await expect(other.getByText('Kuning: perlu dicek')).toBeVisible();
	await expect(todo).toHaveText(String(before + 1), { timeout: 5000 });

	await page.route('/v1/admin/stream', (r) => r.fulfill({ status: 502 })); // proxy up, API restarting
	await page.reload();
	await expect(page.getByText('Sambungan ke server terputus')).toBeVisible({ timeout: 10_000 });
	await page.unroute('/v1/admin/stream');
	await expect(page.getByText('Sambungan ke server terputus')).toBeHidden({ timeout: 25_000 });
	await expect(todo).toHaveText(String(before + 1));
});

test('sesi yang berakhir meminta masuk lagi dan daftar unggahan tetap ada', async ({ page, context }) => {
	await login(page, 'rina', '/admin/unggah');
	await chooser(page).setInputFiles(await photo(page, 'sebelum.jpg', 200));
	await expect(row(page, 'sebelum.jpg').getByText('Hijau: selesai')).toBeVisible();
	await context.clearCookies();
	await chooser(page).setInputFiles(await photo(page, 'sesudah.jpg', 200));
	await expect(page.getByText('Sesi Anda sudah berakhir')).toBeVisible();
	await page.getByLabel('Nama pengguna').fill('rina');
	await page.getByLabel('Password').fill(PASSWORD);
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(row(page, 'sebelum.jpg')).toBeVisible();
	await row(page, 'sesudah.jpg').getByRole('button', { name: 'Ulangi' }).click();
	await expect(row(page, 'sesudah.jpg').getByText('Hijau: selesai')).toBeVisible();
});

test('layar HP: tidak ada yang keluar dari lebar layar', async ({ page }) => {
	await page.setViewportSize({ width: 375, height: 700 });
	await login(page, 'kepala');
	await expect(page.getByText('Penyimpanan foto')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Model' })).toBeInViewport({ ratio: 1 }); // every menu within reach
	for (const path of ['/admin/', '/admin/unggah', '/admin/data', '/admin/proses', '/admin/model']) {
		await page.goto(path);
		await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
		expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
	}
});

/** Uploads one photo and returns the ID of its page once it has been read. */
async function readPage(page: Page, name: string, shade: number): Promise<string> {
	await page.goto('/admin/unggah');
	await page.getByLabel('Jenis buku').waitFor();
	if (await page.locator('select#profile').count()) await page.getByLabel('Jenis buku').selectOption('logbook_operasional');
	await chooser(page).setInputFiles(await photo(page, name, shade));
	const href = await row(page, name).getByRole('link', { name: /Buka hasil/ }).getAttribute('href');
	return href!.split('/').pop()!;
}

test('data: detail menampilkan hasil baca, koreksi validator, dan linimasa', async ({ page }) => {
	await login(page, 'rina');
	const id = await readPage(page, 'detail.jpg', 20);
	await row(page, 'detail.jpg').getByRole('link').click();
	await expect(page.getByRole('heading', { name: 'Logbook Operasional' })).toBeVisible();
	await expect(page.getByRole('img')).toBeVisible();
	const fields = page.getByRole('region', { name: 'Hasil baca' });
	await expect(fields.getByRole('row', { name: /09:30/ })).toContainText("OCR ragu membaca '9'");
	const timeline = page.getByRole('region', { name: 'Linimasa proses' });
	for (const stage of ['Diterima', 'Masuk antrean', 'Mulai dibaca', 'Baca gambar', 'Selesai'])
		await expect(timeline.getByRole('cell', { name: stage, exact: true })).toBeVisible();
	await expect(page.getByRole('region', { name: 'Riwayat pengguna' })).toContainText('rina mengunggah');

	// The reviewer removes the first row and corrects one field; the open page follows by itself.
	const d = await (await page.request.get(`/v1/review/pages/${id}`)).json();
	const data = d.model.data;
	data.extracted_records.shift();
	data.extracted_records[0].jam = '09:50';
	const saved = await page.request.post(`/v1/review/pages/${id}`, {
		data: { decision: 'approve', data, version: d.page.version }
	});
	expect(saved.ok()).toBe(true);
	await expect(page.getByText('Disetujui oleh rina').first()).toBeVisible({ timeout: 5000 });
	await expect(page.getByText('Kuning: perlu dicek')).toHaveCount(0);
	await expect(fields.getByRole('row', { name: /09:30/ })).toContainText('09:50');
	await expect(fields.getByText('Baris 1 (dihapus validator)')).toBeVisible();
	await page.getByLabel('Hanya yang diubah').check();
	await expect(fields.getByText('Bersihkan panel')).toHaveCount(0); // unchanged, although it moved up a row
	await expect(fields.getByText('Kepala halaman')).toHaveCount(0);
});

test('data: foto bisa diperbesar, digeser, dan diputar dengan keyboard', async ({ page }) => {
	await login(page, 'rina');
	await page.goto(`/admin/data/${await readPage(page, 'zoom.jpg', 200)}`);
	const img = page.getByRole('img');
	await expect(img).toBeVisible();
	const before = (await img.boundingBox())!;
	await page.getByRole('group', { name: /Foto halaman/ }).focus();
	await page.keyboard.press('+');
	const zoomed = (await img.boundingBox())!;
	expect(zoomed.width).toBeGreaterThan(before.width * 1.3);
	await page.keyboard.press('ArrowRight');
	expect((await img.boundingBox())!.x).toBeLessThan(zoomed.x);
	await page.getByRole('button', { name: 'Putar' }).click();
	const turned = (await img.boundingBox())!;
	expect(turned.height).toBeGreaterThan(turned.width); // 64x48 on its side
});

test('data: saringan tersimpan di alamat, dan foto yang dihapus dijelaskan', async ({ page }) => {
	await login(page, 'rina');
	const id = await readPage(page, 'saring.jpg', 20);
	await page.getByRole('link', { name: 'Data' }).click();
	await page.getByLabel('Warna').selectOption('yellow');
	await expect(page).toHaveURL(/gate=yellow/);
	await expect(page.getByRole('link', { name: 'Hapus saringan' })).toBeVisible();
	await expect(page.getByText('Hijau: selesai')).toHaveCount(0);
	await page.getByLabel('Sampai').fill('2020-01-01');
	await expect(page.getByText('0 halaman sesuai saringan')).toBeVisible();
	await page.goBack();
	await expect(page.getByLabel('Warna')).toHaveValue('yellow');
	await expect(page.locator(`a[href$="${id}"]`)).toBeVisible();

	await page.route(`/v1/review/pages/${id}`, async (r) => {
		const res = await r.fetch();
		const body = await res.json();
		body.page.photo_deleted_at = '2026-12-01T00:00:00+00:00';
		await r.fulfill({ response: res, json: body });
	});
	await page.locator(`a[href$="${id}"]`).click();
	await expect(page.getByText(/Foto sudah dihapus pada .* sesuai aturan retensi/)).toBeVisible();
	await page.goto('/admin/data/00000000-0000-4000-8000-000000000000');
	await expect(page.getByRole('heading', { name: 'Halaman tidak ditemukan' })).toBeVisible();
});

test('proses dan model: admin melihat, validator tidak', async ({ page }) => {
	await login(page, 'kepala');
	const id = await readPage(page, 'log.jpg', 200);
	await page.getByRole('link', { name: 'Proses' }).click();
	await expect(page.getByRole('cell', { name: 'Baca gambar' }).first()).toBeVisible();
	await page.getByLabel('ID halaman').fill('salah');
	await page.getByLabel('ID halaman').press('Enter');
	await expect(page.getByText('Tempel ID halaman lengkap')).toBeVisible();
	await page.getByLabel('ID halaman').fill(id);
	await page.getByLabel('ID halaman').press('Enter');
	await expect(page.getByRole('cell', { name: 'Diterima' })).toHaveCount(1);
	await page.getByLabel('Tingkat').selectOption('error');
	await expect(page.getByText('Tidak ada kejadian yang sesuai saringan.')).toBeVisible();

	await page.getByRole('link', { name: 'Model' }).click();
	await expect(page.getByRole('row', { name: /Model VLM/ })).toContainText('VLM_MODEL');
	await expect(page.getByRole('row', { name: /Catatan Kesehatan/i })).toContainText('Ya');
	await page.getByRole('button', { name: 'Keluar' }).click();
	await login(page, 'rina', '/admin/proses');
	await expect(page.getByText('Menu ini hanya untuk admin.')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Model' })).toHaveCount(0);
});
