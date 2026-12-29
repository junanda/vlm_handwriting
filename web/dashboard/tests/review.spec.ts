import { expect, test, type Page } from '@playwright/test';
import { failOnPageErrors, login, PASSWORD, readPage, row } from './helpers.ts';

failOnPageErrors();

const queue = (page: Page) => page.getByRole('region', { name: 'Antrean' });
const check = (page: Page) => page.getByRole('region', { name: 'Logbook Operasional' });
const saved = async (page: Page, id: string) => (await page.request.get(`/v1/review/pages/${id}`)).json();

test('tinjau: isian diragukan disorot, dikoreksi, lalu halaman berikutnya terbuka', async ({ page }) => {
	await login(page, 'rina');
	const first = await readPage(page, 'tinjau-1.jpg', 20);
	const second = await readPage(page, 'tinjau-2.jpg', 20);
	await expect(row(page, 'tinjau-2.jpg').getByText('Kuning: perlu dicek')).toBeVisible();
	await page.goto('/admin/data/' + first);
	await page.getByRole('link', { name: 'Tinjau dan koreksi' }).click();
	await expect(page).toHaveURL(new RegExp(`/admin/tinjau/${first}$`));
	await expect(page.getByRole('img', { name: /Foto halaman/ })).toBeVisible();

	const hour = check(page).getByLabel('Jam').nth(1);
	await expect(hour).toHaveValue('09:30');
	await expect(hour).toHaveAccessibleDescription("OCR ragu membaca '9'");
	await hour.fill('08:30');
	await expect(hour).toHaveAccessibleDescription('');
	await check(page).getByRole('button', { name: 'Hapus baris 3' }).click();
	await check(page).getByRole('button', { name: 'Tambah baris' }).click();
	await expect(check(page).getByLabel('Jam').nth(2)).toBeFocused();
	await page.keyboard.type('14:00');
	await check(page).getByLabel('Aktivitas atau temuan').nth(2).fill('Cek ulang panel');
	await check(page).getByLabel('Paraf').nth(2).selectOption('Ya');
	await page.keyboard.press('Control+Enter');

	await expect(page.getByText('Disetujui.')).toBeVisible();
	await expect(page).not.toHaveURL(new RegExp(first));
	await expect(queue(page).locator(`a[href$="${first}"]`)).toHaveCount(0);
	await expect(queue(page).locator(`a[href$="${second}"]`)).toBeVisible();
	const d = await saved(page, first);
	expect(d.page.review_status).toBe('approved');
	expect(d.reviewed.extracted_records.map((r: { jam: string }) => r.jam)).toEqual(['07:00', '08:30', '14:00']);
	expect(d.reviewed.extracted_records[2].paraf).toBe(true);

	await queue(page).getByRole('button', { name: 'Sudah dicek' }).click();
	await expect(queue(page).locator(`a[href$="${first}"]`)).toContainText('Disetujui oleh rina');
});

test('tinjau: isian yang melanggar aturan butuh konfirmasi, foto ulang butuh alasan', async ({ page }) => {
	await login(page, 'rina');
	const broken = await readPage(page, 'aturan.jpg', 20);
	const blurry = await readPage(page, 'buram.jpg', 20);
	await expect(row(page, 'buram.jpg').getByText('Kuning: perlu dicek')).toBeVisible();

	await page.goto('/admin/tinjau/' + broken);
	await check(page).getByLabel('Jam').first().fill('99:99');
	await expect(check(page).getByLabel('Jam').first()).toHaveAttribute('aria-invalid', 'true');
	await check(page).getByRole('button', { name: 'Setujui', exact: true }).click();
	await expect(check(page).getByRole('alert')).toContainText('melanggar aturan');
	expect((await saved(page, broken)).page.review_status).toBeNull();
	await check(page).getByRole('button', { name: 'Sudah sesuai foto, setujui' }).click();
	await expect(page.getByText('Disetujui.')).toBeVisible();

	await page.goto('/admin/tinjau/' + blurry);
	await check(page).getByRole('button', { name: 'Minta foto ulang' }).click();
	const reason = check(page).getByLabel('Alasan foto ulang');
	await expect(reason).toBeFocused();
	await check(page).getByRole('button', { name: 'Kirim permintaan' }).click();
	await expect(check(page).getByRole('alert')).toContainText('Tulis alasannya');
	await reason.fill('Bagian bawah buram');
	await check(page).getByRole('button', { name: 'Kirim permintaan' }).click();
	await expect(page.getByText('Permintaan foto ulang terkirim.')).toBeVisible();
	expect((await saved(page, blurry)).page).toMatchObject({ review_status: 'rephoto', review_note: 'Bagian bawah buram' });
});

test('tinjau: validator lain lebih dulu, dan perubahan tidak hilang tanpa peringatan', async ({ page, context }) => {
	await login(page, 'rina');
	const id = await readPage(page, 'rebutan.jpg', 20);
	await expect(row(page, 'rebutan.jpg').getByText('Kuning: perlu dicek')).toBeVisible();
	await page.goto('/admin/tinjau/' + id);
	const place = check(page).getByLabel('Lokasi atau unit');
	await place.fill('Gardu 5');

	// Leaving asks first; staying keeps the edits.
	page.once('dialog', (d) => d.dismiss());
	await page.getByRole('link', { name: 'Data', exact: true }).click();
	await expect(place).toHaveValue('Gardu 5');

	// The session ends halfway; after signing in the edits are still there.
	await context.clearCookies();
	await check(page).getByRole('button', { name: 'Setujui', exact: true }).click();
	await page.getByLabel('Nama pengguna').fill('rina');
	await page.getByLabel('Password').fill(PASSWORD);
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(place).toHaveValue('Gardu 5');

	const d = await saved(page, id);
	await page.request.post(`/v1/review/pages/${id}`, { data: { decision: 'approve', version: d.page.version, data: d.model.data } });
	await check(page).getByRole('button', { name: 'Setujui', exact: true }).click();
	await expect(check(page).getByRole('alert')).toContainText('baru saja direview oleh rina');
	await check(page).getByRole('button', { name: 'Muat ulang halaman' }).click();
	await expect(place).toHaveValue('Gardu 4');
	await expect(check(page)).toContainText('Disetujui oleh rina');
});

test('tinjau: di HP antrean dan halaman bergantian, foto tetap terlihat', async ({ page }) => {
	await page.setViewportSize({ width: 375, height: 760 });
	await login(page, 'rina');
	const id = await readPage(page, 'hp.jpg', 20);
	await expect(row(page, 'hp.jpg').getByText('Kuning: perlu dicek')).toBeVisible();
	await page.getByRole('link', { name: /Tinjau/ }).click();
	await queue(page).locator(`a[href$="${id}"]`).click();
	await expect(queue(page)).toBeHidden();
	const last = check(page).getByLabel('Status').last();
	await last.focus();
	await expect(last).toBeInViewport({ ratio: 1 });
	await expect(page.getByRole('region', { name: 'Foto' })).toBeInViewport({ ratio: 0.9 });
	expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
	await check(page).getByRole('link', { name: 'Kembali ke antrean' }).click();
	await expect(queue(page)).toBeVisible();
	await page.goto('/admin/tinjau/00000000-0000-4000-8000-000000000000');
	await expect(page.getByRole('alert')).toContainText('tidak ada');
});

test('unggah: tanpa proses halaman tetap menjelaskan keadaannya', async ({ page }) => {
	await login(page, 'rina', '/admin/unggah');
	await expect(page.getByText('Belum ada foto yang dikirim')).toBeVisible();
	await expect(page.getByText('Tidak ada dokumen yang diproses saat ini')).toBeVisible();
});
