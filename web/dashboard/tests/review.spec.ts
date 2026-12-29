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
	// Neither the photo nor the buttons cover the field in use.
	await page.keyboard.press('F8');
	const hour = check(page).getByLabel('Jam').nth(1);
	await expect(hour).toBeFocused();
	await expect
		.poll(async () => {
			const [field, photo, bar] = await Promise.all(
				[hour, page.getByRole('region', { name: 'Foto' }), page.locator('.decide')].map(async (l) => (await l.boundingBox())!)
			);
			return field.y >= photo.y + photo.height && field.y + field.height <= bar.y;
		})
		.toBe(true);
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

test('tinjau: kotak menandai isian ragu, dan berpindah bersama fokus', async ({ page }) => {
	await login(page, 'rina');
	const id = await readPage(page, 'kotak.jpg', 20);
	await expect(row(page, 'kotak.jpg').getByText('Kuning: perlu dicek')).toBeVisible();
	await page.goto('/admin/tinjau/' + id);
	const photo = page.getByRole('region', { name: 'Foto' });
	const viewer = photo.getByRole('group', { name: /Foto halaman/ });
	const boxes = photo.getByRole('button', { name: /^Buka isian/ });
	const doubted = photo.getByRole('button', { name: 'Buka isian Jam, baris 2' });
	await expect(doubted).toBeVisible(); // may come after the page itself
	await expect(boxes).toHaveCount(1);
	await expect(photo.getByText('Ragu', { exact: true })).toBeVisible();

	// The box stays on the same part of the photo: x 10-20%, y 50-55%. The line is drawn 4 px outside it.
	const lies = async (part: { left: number; top: number; width: number; height: number }) => {
		const [img, box] = [(await photo.getByRole('img').boundingBox())!, (await doubted.boundingBox())!];
		expect(box.x + 4 - img.x).toBeCloseTo(part.left * img.width, 0);
		expect(box.y + 4 - img.y).toBeCloseTo(part.top * img.height, 0);
		expect(box.width - 8).toBeCloseTo(part.width * img.width, 0);
		expect(box.height - 8).toBeCloseTo(part.height * img.height, 0);
		return box;
	};
	const small = await lies({ left: 0.1, top: 0.5, width: 0.1, height: 0.05 });

	// Keyboard only: to the doubted field, and the photo follows.
	await page.keyboard.press('F8');
	const hour = check(page).getByLabel('Jam').nth(1);
	await expect(hour).toBeFocused();
	const large = await lies({ left: 0.1, top: 0.5, width: 0.1, height: 0.05 });
	expect(large.width).toBeGreaterThan(small.width * 1.5);
	const stage = (await viewer.boundingBox())!;
	expect(large.x).toBeGreaterThanOrEqual(stage.x);
	expect(large.y + large.height).toBeLessThanOrEqual(stage.y + stage.height);
	await photo.getByRole('button', { name: 'Putar' }).click();
	await lies({ left: 0.45, top: 0.1, width: 0.05, height: 0.1 }); // a quarter turn to the right

	// A click on a box opens its field, also when the photo can be dragged.
	await photo.getByRole('button', { name: 'Semua kotak' }).click();
	await expect(boxes).toHaveCount(7);
	await photo.getByRole('button', { name: 'Pas layar' }).click();
	await photo.getByRole('button', { name: 'Buka isian Aktivitas atau temuan, baris 3' }).click();
	await expect(check(page).getByLabel('Aktivitas atau temuan').nth(2)).toBeFocused();

	// A signature has no text to look for: its row is shown, not a made-up box.
	await check(page).getByLabel('Paraf').nth(2).focus();
	await expect(photo.getByText('Paraf, baris 3: letak persis tidak ditemukan')).toBeVisible();
	await expect(boxes).toHaveCount(7);

	// Removing a row leaves the boxes of the others where they were.
	await check(page).getByRole('button', { name: 'Hapus baris 1' }).click();
	await expect(boxes).toHaveCount(5);
	await expect(photo.getByRole('button', { name: 'Buka isian Jam, baris 1' })).toHaveClass(/doubt/);

	// No box is made up for a field that was not found.
	const date = check(page).getByLabel('Tanggal');
	await date.fill('kemarin');
	await expect(date).toHaveAccessibleDescription(/Letak di foto tidak ditemukan/);
	await check(page).getByLabel('Jam').nth(1).fill('99:99');
	await expect(photo.getByRole('button', { name: 'Buka isian Jam, baris 2' })).toHaveClass(/wrong/);
	await expect(photo.getByText('Melanggar aturan')).toBeVisible();

	// Decided on, with the first row removed: boxes stay with the rows they were read from.
	await date.fill('2026-03-02');
	await check(page).getByLabel('Jam').nth(1).fill('13:15');
	await check(page).getByRole('button', { name: 'Setujui', exact: true }).click();
	await expect(page.getByText('Disetujui.')).toBeVisible();
	await page.goto('/admin/tinjau/' + id);
	await expect(boxes).toHaveCount(5); // nothing is in doubt any more, so all are shown
	const [img, first] = [(await photo.getByRole('img').boundingBox())!, (await photo.getByRole('button', { name: 'Buka isian Jam, baris 1' }).boundingBox())!];
	expect(first.y + 4 - img.y).toBeCloseTo(0.5 * img.height, 0); // the second row on paper
});

test('tinjau: kotak yang datang belakangan tidak menghapus ketikan', async ({ page }) => {
	await login(page, 'rina');
	let ready = false;
	// Gives the test the stream, so the moment the boxes arrive is known.
	await page.addInitScript(() => {
		const streams: EventSource[] = [];
		Object.assign(window, { streams });
		window.EventSource = class extends EventSource {
			constructor(url: string) {
				super(url);
				streams.push(this);
			}
		};
	});
	await page.route('**/v1/review/pages/*', async (route) => {
		if (route.request().method() !== 'GET') return route.continue();
		const answer = await route.fetch();
		await route.fulfill({ response: answer, json: { ...(await answer.json()), locations: null } });
	});
	await page.route('**/locations', (route) => (ready ? route.continue() : route.fulfill({ json: null })));
	const id = await readPage(page, 'susulan.jpg', 20);
	await expect(row(page, 'susulan.jpg').getByText('Kuning: perlu dicek')).toBeVisible();
	await page.goto('/admin/tinjau/' + id);
	const photo = page.getByRole('region', { name: 'Foto' });
	await expect(photo.getByText('Letak isian di foto belum ditandai.')).toBeVisible();
	await check(page).getByLabel('Lokasi atau unit').fill('Gardu 5');
	ready = true;
	await page.evaluate((page_id) => {
		const data = JSON.stringify({ page_id, status: 'done', gate: 'yellow', review_status: null, located: true });
		const { streams } = window as unknown as { streams: EventSource[] };
		streams.at(-1)!.dispatchEvent(new MessageEvent('page', { data }));
	}, id);
	await expect(photo.getByRole('button', { name: 'Buka isian Jam, baris 2' })).toBeVisible();
	await expect(check(page).getByLabel('Lokasi atau unit')).toHaveValue('Gardu 5');
});

test('kotak ada juga untuk halaman hijau, di Tinjau dan di Data', async ({ page }) => {
	await login(page, 'rina');
	const id = await readPage(page, 'hijau-kotak.jpg', 220);
	await page.goto('/admin/data/' + id);
	const photo = page.getByRole('region', { name: 'Foto' });
	const boxes = photo.getByRole('button', { name: /^Buka isian/ });
	await expect(boxes).toHaveCount(7, { timeout: 20_000 }); // found once nothing else is waiting
	await expect(photo.getByText('Letak isian', { exact: true })).toBeVisible();

	// From the photo to the data, and back with the keyboard.
	const data = page.getByRole('region', { name: 'Hasil baca' });
	await photo.getByRole('button', { name: 'Buka isian Aktivitas atau temuan, baris 3' }).click();
	const third = data.getByRole('button', { name: 'Aktivitas atau temuan' }).nth(2);
	await expect(third).toBeFocused();
	await expect(third).toHaveAttribute('aria-pressed', 'true');
	const before = (await photo.getByRole('img').boundingBox())!;
	await photo.getByRole('button', { name: 'Pas layar' }).click();
	expect((await photo.getByRole('img').boundingBox())!.width).toBeLessThan(before.width);
	await data.getByRole('button', { name: 'Paraf' }).first().focus();
	await page.keyboard.press('Enter');
	await expect(photo.getByText('Paraf, baris 1: letak persis tidak ditemukan')).toBeVisible();

	// On a phone the boxes are closer together than a finger is wide: the one under it opens.
	await page.setViewportSize({ width: 375, height: 760 });
	const whole = photo.getByRole('button', { name: 'Pas layar' });
	for (const line of [0, 1, 2]) {
		if (await whole.isEnabled()) await whole.click();
		await photo.getByRole('img').scrollIntoViewIfNeeded();
		const img = (await photo.getByRole('img').boundingBox())!;
		await page.mouse.click(img.x + 0.15 * img.width, img.y + (0.325 + line * 0.2) * img.height);
		await expect(data.getByRole('button', { name: 'Jam' }).nth(line)).toHaveAttribute('aria-pressed', 'true');
	}
	await page.setViewportSize({ width: 1280, height: 720 });

	// Opening a page is logged once, also when its boxes come later.
	const views = (await (await page.request.get(`/v1/review/pages/${id}/audit`)).json()).filter((h: { action: string }) => h.action === 'view');
	expect(views).toHaveLength(1);

	await page.goto('/admin/tinjau/' + id);
	await expect(boxes).toHaveCount(7);
});
