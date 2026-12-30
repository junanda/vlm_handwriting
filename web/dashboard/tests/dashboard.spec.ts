import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { chooser, failOnPageErrors, login, PASSWORD, photo, readPage, row } from './helpers.ts';

failOnPageErrors();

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
	await expect(page.getByLabel('Jenis dokumen')).toHaveValue(/logbook/i); // only one project: nothing to choose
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
	await page.getByRole('link', { name: 'Dashboard' }).click();
	await expect(page.getByTestId('todo')).toHaveText('2');
	await expect(page.getByText('Kondisi sistem')).toHaveCount(0); // admins only
	await page.getByRole('link', { name: 'Unggah', exact: true }).click();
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

test('admin harus memilih jenis dokumen, dan melihat kesehatan sistem', async ({ page }) => {
	await login(page, 'kepala');
	const health = page.getByRole('region', { name: 'Kondisi sistem' });
	await expect(health.getByText('Tidak menjawab')).toBeVisible(); // no model server in this test
	await expect(health.locator('dt').first()).toHaveText('Server model VLM'); // problems first
	await page.getByRole('link', { name: 'Proses' }).click();
	await expect(health).toContainText('1 berjalan');
	await page.getByRole('link', { name: 'Unggah', exact: true }).click();
	await page.getByRole('button', { name: 'Pilih foto' }).click();
	await expect(page.getByRole('alert')).toHaveText('Pilih jenis dokumen dulu.');
	await expect(page.getByLabel('Jenis dokumen')).toBeFocused();
	await page.getByLabel('Jenis dokumen').selectOption({ index: 1 });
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
	await other.getByLabel('Jenis dokumen').selectOption('logbook_operasional');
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
	// Menus that do not fit in the bottom bar, and signing out, are in the drawer.
	await page.getByRole('button', { name: 'Menu', exact: true }).click();
	const drawer = page.getByRole('dialog', { name: 'Menu' });
	await expect(drawer.getByRole('button', { name: 'Keluar' })).toBeInViewport({ ratio: 1 });
	await drawer.getByRole('link', { name: 'Model' }).click();
	await expect(drawer).toBeHidden();
	await expect(page).toHaveURL(/model$/);
	for (const path of ['/admin/', '/admin/unggah', '/admin/data', '/admin/proses', '/admin/model', '/admin/audit']) {
		await page.goto(path);
		await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
		expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
	}
});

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

test('data: ekspor mengikuti saringan, dan CSV perlu satu jenis dokumen', async ({ page }) => {
	await login(page, 'kepala');
	const id = await readPage(page, 'ekspor.jpg', 220);
	await page.goto('/admin/data?gate=green');
	const csv = page.getByRole('button', { name: 'Unduh CSV' });
	await expect(csv).toBeDisabled();
	await expect(page.getByText('pilih satu jenis dokumen dulu')).toBeVisible();
	await page.getByLabel('Jenis dokumen').selectOption('logbook_operasional');

	const [file] = await Promise.all([page.waitForEvent('download'), csv.click()]);
	expect(file.suggestedFilename()).toMatch(/^ekspor-logbook_operasional-\d{8}-\d{4}\.csv$/);
	const text = readFileSync(await file.path(), 'utf8');
	expect(text).toContain('ID halaman;Diunggah;Warna');
	expect(text).toContain(id);
	expect(text).not.toContain(';Kuning;');
	await expect(page.getByText(/^Berkas berisi \d+ halaman\.$/)).toBeVisible();

	const [json] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Unduh JSON' }).click()]);
	const data = JSON.parse(readFileSync(await json.path(), 'utf8'));
	expect(data.filters).toEqual({ gate: 'green', profiles: ['logbook_operasional'] });
	expect(data.pages.map((p: { page_id: string }) => p.page_id)).toContain(id);

	// A refusal is told on the page, and is gone once the list is another one.
	await page.route('**/v1/admin/export*', (r) => r.fulfill({ status: 422, json: { detail: 'lebih dari 5000 halaman' } }));
	await csv.click();
	await expect(page.getByRole('alert')).toHaveText('Ekspor gagal: lebih dari 5000 halaman');
	await page.getByLabel('Warna').selectOption('red');
	await expect(page.getByRole('alert')).toHaveCount(0);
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
	await expect(page.getByRole('row', { name: /Batas waktu satu halaman/ })).toContainText('PAGE_TIMEOUT_S');
	await expect(page.getByRole('row', { name: /Catatan Kesehatan/i })).toContainText('Ya');
	await page.getByRole('button', { name: 'Keluar' }).click();
	await login(page, 'rina', '/admin/proses');
	await expect(page.getByText('Menu ini hanya untuk admin.')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Model' })).toHaveCount(0);
});

test('gagal dibaca: admin mengantrekan ulang satu halaman atau semuanya', async ({ page }) => {
	test.setTimeout(90_000); // each photo fails three times first
	const again = page.getByRole('button', { name: /^Antrekan ulang/ });
	await login(page, 'rina');
	await page.goto('/admin/unggah');
	const ids: string[] = [];
	for (const name of ['gagal-1.jpg', 'gagal-2.jpg']) {
		await chooser(page).setInputFiles(await photo(page, name, 0));
		await expect(row(page, name)).toContainText('Gagal dibaca', { timeout: 30_000 });
		ids.push((await row(page, name).getByRole('link').getAttribute('href'))!.split('/').pop()!);
	}
	await page.goto('/admin/data/' + ids[0]);
	await expect(page.getByText('foto tidak bisa dibuka').first()).toBeVisible();
	await expect(again).toHaveCount(0); // for admins
	await page.getByRole('button', { name: 'Keluar' }).click();

	await login(page, 'kepala', '/admin/data/' + ids[0]);
	await again.click();
	await expect(page.getByText('Kuning: perlu dicek')).toBeVisible({ timeout: 15_000 });
	await expect(again).toHaveCount(0);
	await expect(page.getByRole('region', { name: 'Riwayat pengguna' })).toContainText('kepala mengantrekan ulang halaman');

	await page.goto('/admin/proses');
	const card = page.getByRole('region', { name: 'Gagal dibaca' });
	await expect(card.getByRole('link', { name: ids[1].slice(0, 8) })).toBeVisible();
	await expect(card.getByRole('link', { name: ids[0].slice(0, 8) })).toHaveCount(0);
	await card.getByRole('button').click();
	await expect(card).toContainText(/\d+ halaman masuk antrean lagi\./);
	await expect(card.getByRole('button')).toHaveCount(0);
	await page.goto('/admin/data/' + ids[1]);
	await expect(page.getByText('Kuning: perlu dicek')).toBeVisible({ timeout: 15_000 });
});

test('audit: admin menyaring catatan dan mengecek keutuhannya, validator tidak', async ({ page }) => {
	await login(page, 'rina');
	const id = await readPage(page, 'audit.jpg', 200);
	await page.goto('/admin/data/' + id);
	await expect(page.getByRole('region', { name: 'Riwayat pengguna' })).toContainText('rina membuka halaman');
	await page.goto('/admin/audit');
	await expect(page.getByText('Menu ini hanya untuk admin.')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Audit' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Keluar' }).click();

	await login(page, 'kepala');
	await page.request.get('/v1/admin/export?format=json&gate=green&profile=logbook_operasional');
	await page.getByRole('link', { name: 'Audit' }).click();
	const rows = page.getByRole('region', { name: 'Catatan', exact: true }).locator('tbody tr');
	await expect(rows.first()).toContainText('Mengekspor data');
	await expect(rows.first()).toContainText(String(new Date().getFullYear())); // the log is kept for good
	await expect(rows.first()).toContainText(/JSON, \d+ halaman; saringan: Logbook Operasional, hijau/);

	await page.getByLabel('ID halaman').fill('salah');
	await page.getByLabel('ID halaman').press('Enter');
	await expect(page.getByText('Tempel ID halaman lengkap')).toBeVisible();
	await page.getByLabel('ID halaman').fill(id);
	await page.getByLabel('ID halaman').press('Enter');
	await expect(rows).toHaveCount(2);
	await page.getByLabel('Pengguna').selectOption('rina');
	await page.getByLabel('Tindakan').selectOption('Mengunggah');
	await expect(rows).toHaveCount(1);
	await expect(page).toHaveURL(/pengguna=rina&tindakan=upload/);
	await expect(rows.getByRole('link')).toHaveAttribute('href', '/admin/data/' + id);
	await page.getByLabel('Tindakan').selectOption('Mengekspor data');
	await expect(page.getByText('Tidak ada catatan yang sesuai saringan.')).toBeVisible();
	await page.getByRole('link', { name: 'Hapus saringan' }).click();

	// 15 at a time, so the page stays short.
	for (let i = 0; i < 16; i++) await page.request.get('/v1/admin/export?format=json&gate=red');
	await page.getByLabel('Tindakan').selectOption('Mengekspor data');
	const pager = page.getByRole('navigation', { name: 'Pindah daftar' });
	await expect(rows).toHaveCount(15);
	await expect(pager.getByRole('button', { name: 'Lebih baru' })).toBeDisabled();
	await pager.getByRole('button', { name: 'Lebih lama' }).click();
	await expect(page).toHaveURL(/tindakan=export&mulai=15/);
	await expect(pager).toContainText(/16-\d+ dari \d+/);
	await page.getByLabel('Pengguna').selectOption('kepala'); // another filter starts at the newest again
	await expect(page).not.toHaveURL(/mulai/);
	await expect(rows).toHaveCount(15);

	// On a phone: who and when on the first line, then what they did.
	await page.setViewportSize({ width: 375, height: 760 });
	const top = async (n: number) => (await rows.first().locator('td').nth(n).boundingBox())!.y;
	expect(Math.abs((await top(0)) - (await top(1)))).toBeLessThan(8);
	expect(await top(2)).toBeGreaterThan(await top(1));
	expect(await top(3)).toBeGreaterThan(await top(2));

	const check = page.getByRole('button', { name: 'Cek keutuhan' });
	await check.click();
	await expect(page.getByText(/^\s*Utuh\s*[\d.]+ catatan diperiksa, semuanya cocok\./)).toBeVisible();
	await page.route('**/v1/admin/audit/verify', (r) => r.fulfill({ json: { ok: false, broken_id: 1, checked: 1 } }));
	await check.click();
	await expect(page.getByText('Catatan nomor 1 tidak cocok')).toBeVisible();
});

test('dashboard: angka 7 hari, penjelasan warna grafik, dan data yang belum ada', async ({ page }) => {
	await login(page, 'rina');
	await readPage(page, 'grafik.jpg', 20);
	await page.getByRole('link', { name: 'Dashboard' }).click();
	const today = page.getByRole('region', { name: 'Halaman dibaca per hari' }).getByRole('button').last();
	await expect(today).toHaveAccessibleName(/[1-9]\d* kuning/);
	// The bars grow at first, which moves the colours under a pointer that stands still.
	await page.evaluate(() => Promise.all(document.getAnimations().map((x) => x.finished)));
	await today.locator('[data-gate=yellow]').hover();
	await expect(page.locator('.tip')).toContainText('Ada isian yang diragukan');
	await page.keyboard.press('Escape');
	await expect(page.locator('.tip')).toHaveCount(0);
	// The stand-in model does not report how sure OCR was; that must not look like 0%.
	await expect(page.getByRole('region', { name: 'Keyakinan OCR' })).toContainText('Belum ada data');
	await page.getByRole('region', { name: 'Hasil baca' }).getByRole('link', { name: /Kuning/ }).click();
	await expect(page).toHaveURL(/gate=yellow&dari=\d{4}-\d\d-\d\d$/);
	await expect(page.getByText('Kuning: perlu dicek').first()).toBeVisible();
});

test('keluar dari menu, lalu halaman masuk menjelaskan', async ({ page }) => {
	await login(page, 'rina');
	await page.getByRole('button', { name: 'Keluar' }).click();
	await expect(page.getByText('Anda sudah keluar.')).toBeVisible();
	await page.getByLabel('Password').fill('salah');
	await page.getByRole('button', { name: /Tampilkan/ }).click();
	await expect(page.getByLabel('Password')).toHaveAttribute('type', 'text');
	await page.getByLabel('Nama pengguna').fill('rina');
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(page.getByRole('alert')).not.toBeEmpty();
	await expect(page.getByLabel('Password')).toHaveAttribute('aria-invalid', 'true');
});
