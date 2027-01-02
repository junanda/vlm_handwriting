import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { chooser, failOnPageErrors, login, photo, row } from './helpers.ts';

// Runs last: the types made here stay in the lists of the other screens.
failOnPageErrors();

const API = '/v1/admin/document-types';
const region = (page: Page, name: string) => page.getByRole('region', { name, exact: true });
const item = (page: Page, part: string, n: number) => region(page, part).getByRole('listitem').nth(n);
const save = (page: Page) => page.getByRole('button', { name: /^Simpan/ });
const fits = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);

test('jenis dokumen: buat invoice, unggah, tinjau nominalnya, ekspor, lalu ubah', async ({ page }) => {
	await login(page, 'kepala');
	await page.getByRole('link', { name: 'Jenis dokumen', exact: true }).click();
	await expect(page.getByRole('heading', { level: 2 }).filter({ hasText: 'Logbook Operasional' })).toBeVisible();
	await page.getByRole('link', { name: 'Tambah jenis dokumen' }).click();
	await expect(save(page)).toBeDisabled();
	await page.getByLabel('Mulai dari').selectOption('Contoh: Invoice');
	await expect(region(page, 'Pratinjau lembar')).toContainText('Rp950.000');

	// A mistake is shown at its field and gets the focus.
	await region(page, 'Kolom tabel').getByRole('button', { name: 'Tambah kolom' }).click();
	await page.keyboard.type('Kode barang');
	await item(page, 'Kolom tabel', 5).getByLabel('Jenis isian').selectOption('Kode berpola');
	await save(page).click();
	await expect(item(page, 'Kolom tabel', 5).getByLabel('Pola')).toBeFocused();
	await expect(item(page, 'Kolom tabel', 5).getByLabel('Pola')).toHaveAccessibleDescription(/Tulis pola dengan 9/);
	await item(page, 'Kolom tabel', 5).getByRole('button', { name: 'Hapus Kode barang' }).click();
	await expect(page.getByText('Kode barang dihapus.')).toBeVisible();
	await page.getByLabel('rina').check();

	// Tried on a photo before it is saved.
	const trial = region(page, 'Uji dengan satu foto');
	await trial.locator('input[type=file]').setInputFiles({ name: 'surat.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') });
	await trial.getByRole('button', { name: 'Uji', exact: true }).click();
	await expect(trial.getByRole('alert')).toContainText('bukan gambar');
	await trial.locator('input[type=file]').setInputFiles(await photo(page, 'uji.jpg', 200));
	await trial.getByRole('button', { name: 'Uji', exact: true }).click();
	await expect(trial.getByText('2 baris tabel')).toBeVisible({ timeout: 15_000 });
	await expect(trial.getByRole('cell', { name: /^Rp840\.000/ })).toContainText('tetapi tertulis 840.000');
	await expect(trial.getByRole('img', { name: 'Foto yang diuji' })).toBeVisible();
	await page.screenshot({ path: test.info().outputPath('uji.png'), fullPage: true });
	await page.getByLabel(/Petunjuk untuk model/).fill('Invoice dari penjual.');
	await expect(trial.getByText('sebelum perubahan terakhir')).toBeVisible();
	expect((await (await page.request.get('/v1/admin/pages?profile=invoice')).json()).total).toBe(0);
	await save(page).click();
	await expect(page.getByText('Invoice disimpan. Sudah bisa dipilih di Unggah.')).toBeVisible();

	await page.getByRole('link', { name: 'Unggah', exact: true }).click();
	await page.getByLabel('Jenis dokumen').selectOption('invoice');
	await chooser(page).setInputFiles(await photo(page, 'invoice-1.jpg', 200));
	await row(page, 'invoice-1.jpg').getByRole('link', { name: /Buka hasil/ }).click();
	await expect(page.getByRole('cell', { name: /^Rp840\.000/ })).toBeVisible();
	await page.getByRole('link', { name: 'Tinjau dan koreksi' }).click();
	const check = region(page, 'Invoice');
	const total = check.getByLabel('Total baris').nth(1);
	await expect(total).toHaveValue('840.000');
	await total.fill('340.00');
	await expect(total).toHaveAttribute('aria-invalid', 'true');
	await total.fill('340000');
	await total.blur();
	await expect(total).toHaveValue('340.000');
	await expect(total).not.toHaveAttribute('aria-invalid', 'true');
	const id = page.url().split('/').pop()!;
	await check.getByRole('button', { name: 'Setujui', exact: true }).click();
	await expect(page.getByText('Disetujui.')).toBeVisible();
	const d = await (await page.request.get(`/v1/review/pages/${id}`)).json();
	expect(d.reviewed.extracted_records[1].total_baris).toBe(340000);

	// Version 2: another name for one field, its key and type stay; the page keeps the names it was read with.
	await page.getByRole('link', { name: 'Jenis dokumen', exact: true }).click();
	await page.getByRole('link', { name: 'Ubah Invoice' }).click();
	await expect(page.getByLabel('rina')).toBeChecked();
	await expect(item(page, 'Kolom tabel', 3).getByLabel('Jenis isian')).toBeDisabled();
	await item(page, 'Kolom tabel', 3).getByLabel('Nama isian').fill('Harga per buah');
	await item(page, 'Kolom tabel', 3).getByRole('button', { name: 'Naikkan Harga per buah' }).click();
	await expect(item(page, 'Kolom tabel', 2).getByRole('button', { name: 'Naikkan Harga per buah' })).toBeFocused();
	await page.getByRole('button', { name: 'Simpan versi 2' }).click();
	await expect(page.getByText('Invoice disimpan.')).toBeVisible();
	await page.goto(`/admin/data/${id}`);
	await expect(page.getByText('Harga satuan').first()).toBeVisible();
	await page.goto('/admin/data?profile=invoice');
	const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Unduh CSV' }).click()]);
	const lines = readFileSync(await file.path(), 'utf8').split('\r\n');
	expect(lines[0]).toContain('Jumlah;Harga per buah;Satuan;Total baris');
	expect(lines[2]).toContain('Tinta printer;4;85000;;340000');

	// The first version can be brought back.
	await page.goto('/admin/jenis-dokumen/ubah/invoice');
	await page.getByRole('button', { name: 'Muat isinya versi 1' }).click();
	await expect(item(page, 'Kolom tabel', 3).getByLabel('Nama isian')).toHaveValue('Harga satuan');
	await page.getByRole('button', { name: 'Simpan versi 3' }).click();
	await expect(page.getByText('Invoice disimpan.')).toBeVisible();
	const now = await (await page.request.get(`${API}/invoice`)).json();
	expect(now.definition.rows.map((f: { key: string }) => f.key)).toEqual(['nama_barang', 'jumlah', 'satuan', 'harga_satuan', 'total_baris']);
	expect(now.definition.checks).toHaveLength(4);
});

test('jenis dokumen: dua admin, perubahan yang belum disimpan, dan arsip', async ({ page }) => {
	await login(page, 'kepala', '/admin/jenis-dokumen/ubah/notulensi_rapat');
	const hint = page.getByLabel(/Petunjuk untuk model/);
	await hint.fill('Punya saya');
	page.once('dialog', (d) => d.dismiss());
	await page.getByRole('button', { name: 'Batal', exact: true }).click();
	await expect(hint).toHaveValue('Punya saya');

	const { definition } = await (await page.request.get(`${API}/notulensi_rapat`)).json();
	const other = await page.request.post(`${API}/notulensi_rapat/versions`, { data: { base_version: 1, definition: { ...definition, hint: 'Punya admin lain' } } });
	expect(other.status()).toBe(200);
	await save(page).click();
	await expect(page.getByText('baru saja diubah oleh kepala')).toBeVisible();
	await expect(hint).toHaveValue('Punya saya');
	await page.getByRole('button', { name: 'Muat ulang' }).click();
	await expect(hint).toHaveValue('Punya admin lain');

	await region(page, 'Arsipkan').getByRole('button', { name: 'Arsipkan' }).click();
	await page.getByRole('button', { name: 'Ya, arsipkan' }).click();
	await expect(page.getByText('diarsipkan.', { exact: false }).first()).toBeVisible();
	await expect(page.getByText('Tidak muncul di Unggah.')).toBeVisible();
	await page.getByRole('link', { name: 'Unggah', exact: true }).click();
	await expect(page.getByLabel('Jenis dokumen').locator('option[value=notulensi_rapat]')).toHaveCount(0);
	await page.goto('/admin/jenis-dokumen/ubah/notulensi_rapat');
	await page.getByRole('button', { name: 'Pakai lagi' }).click();
	await expect(page.getByText('dipakai lagi.')).toBeVisible();
	await expect(page.getByText('Tidak muncul di Unggah.')).toHaveCount(0);
});

test('jenis dokumen: contoh Struk tersimpan dengan cek pajaknya', async ({ page }) => {
	await login(page, 'kepala');
	await page.goto('/admin/jenis-dokumen/baru');
	await page.getByLabel('Mulai dari').selectOption('Contoh: Struk');
	await save(page).click();
	await expect(page.getByText('Struk disimpan. Sudah bisa dipilih di Unggah.')).toBeVisible();
	const { definition } = await (await page.request.get(`${API}/struk`)).json();
	expect(definition.checks[2]).toEqual({ kind: 'total', a: 'subtotal', b: 'diskon', d: 'biaya_layanan', e: 'pajak', c: 'total' });
});

test('jenis dokumen: muat di layar 1440, 820, dan 375, dan hanya untuk admin', async ({ page }, info) => {
	await login(page, 'kepala');
	for (const width of [1440, 820, 375]) {
		await page.setViewportSize({ width, height: 900 });
		await page.goto('/admin/jenis-dokumen');
		await expect(page.getByRole('link', { name: 'Tambah jenis dokumen' })).toBeVisible();
		await fits(page);
		await page.screenshot({ path: info.outputPath(`daftar-${width}.png`), fullPage: true });
		await page.goto('/admin/jenis-dokumen/baru');
		await page.getByLabel('Mulai dari').selectOption('Contoh: Struk');
		await expect(page.getByLabel('Pajak bila belum termasuk, cek 3')).toHaveValue(/[1-9]/);
		await expect(region(page, 'Pratinjau lembar')).toContainText('Biaya layanan');
		await fits(page);
		await region(page, 'Cek hitungan').screenshot({ path: info.outputPath(`struk-${width}.png`) });
		await page.getByLabel('Mulai dari').selectOption('Contoh: Invoice');
		await region(page, 'Kolom tabel').getByRole('button', { name: 'Tambah kolom' }).click();
		await item(page, 'Kolom tabel', 5).getByLabel('Jenis isian').selectOption('Pilihan');
		await save(page).click();
		await expect(item(page, 'Kolom tabel', 5).getByLabel('Nama isian')).toHaveAttribute('aria-invalid', 'true');
		await expect(page.getByLabel('Nama jenis dokumen')).toBeFocused(); // the name exists already, and that field is first
		await fits(page);
		await page.screenshot({ path: info.outputPath(`ubah-${width}.png`) });
		await page.screenshot({ path: info.outputPath(`ubah-penuh-${width}.png`), fullPage: true });
		page.once('dialog', (d) => d.accept());
		await page.goto('/admin/jenis-dokumen');
	}
	await page.context().clearCookies();
	await login(page, 'rina', '/admin/jenis-dokumen');
	await expect(page.getByText('Menu ini hanya untuk admin.')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Jenis dokumen', exact: true })).toHaveCount(0);
});
