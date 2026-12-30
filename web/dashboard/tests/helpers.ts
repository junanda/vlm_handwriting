import { expect, test, type Page } from '@playwright/test';

export const PASSWORD = 'kata-sandi-e2e';

export async function login(page: Page, name: string, path = '/admin/') {
	await page.goto(path);
	await page.getByLabel('Nama pengguna').fill(name);
	await page.getByLabel('Password').fill(PASSWORD);
	await page.getByRole('button', { name: 'Masuk' }).click();
	await expect(page.getByRole('navigation').first()).toBeVisible();
}

/** A real JPEG drawn in the browser; `shade` picks the gate (see tests/e2e_server.py). */
export async function photo(page: Page, name: string, shade: number) {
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

export const chooser = (page: Page) => page.locator('input[type=file]');
export const row = (page: Page, name: string) => page.getByRole('listitem').filter({ hasText: name });

/** Uploads one photo and returns the ID of its page once it has been read. */
export async function readPage(page: Page, name: string, shade: number): Promise<string> {
	await page.goto('/admin/unggah');
	await page.getByLabel('Jenis dokumen').waitFor();
	if (await page.locator('select#profile').count()) await page.getByLabel('Jenis dokumen').selectOption('logbook_operasional');
	await chooser(page).setInputFiles(await photo(page, name, shade));
	const href = await row(page, name).getByRole('link', { name: /Buka hasil/ }).getAttribute('href');
	return href!.split('/').pop()!;
}

/** Fails a test on any error in the page; a resource blocked by the CSP is one too. */
export function failOnPageErrors(except?: RegExp) {
	let errors: string[];
	test.beforeEach(({ page }) => {
		errors = [];
		page.on('pageerror', (e) => errors.push(String(e)));
		page.on('console', (m) => {
			if (m.type() === 'error' && !m.text().startsWith('Failed to load resource') && !except?.test(m.text())) errors.push(m.text());
		});
	});
	test.afterEach(() => expect(errors).toEqual([]));
}
