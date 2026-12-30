import type { Issue, TypeError } from './types';

export class ApiError extends Error {
	constructor(
		readonly status: number, // 0: the server was not reached
		message: string,
		/** Fields that break a rule, when the server refused a decision because of them. */
		readonly issues?: Issue[],
		/** What is wrong with a document type, per field of its form. */
		readonly errors?: TypeError[]
	) {
		super(message);
	}
}

const UNREACHABLE = 'Server tidak bisa dihubungi. Periksa jaringan, lalu coba lagi.';

let onExpired = () => {};
/** Called when a request finds the session gone. */
export const setOnExpired = (fn: () => void) => (onExpired = fn);

export function errorFrom(status: number, body: unknown): ApiError {
	const detail = (body as { detail?: unknown } | null)?.detail;
	if (typeof detail === 'string') return new ApiError(status, detail);
	const rich = detail as { message?: unknown; issues?: Issue[]; errors?: TypeError[] } | undefined;
	if (typeof rich?.message === 'string') return new ApiError(status, rich.message, rich.issues, rich.errors);
	if (status === 0) return new ApiError(0, UNREACHABLE);
	return new ApiError(status, `Server menjawab dengan kesalahan (HTTP ${status}).`);
}

export function fail(status: number, body: unknown): ApiError {
	if (status === 401) onExpired();
	return errorFrom(status, body);
}

export async function api<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
	let res: Response;
	try {
		res = await fetch(path, {
			method,
			// A form carries a file; the server takes it only with this header, which another site cannot send.
			headers: body === undefined ? {} : body instanceof FormData ? { 'X-Requested-With': 'dashboard' } : { 'Content-Type': 'application/json' },
			body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body)
		});
	} catch {
		throw errorFrom(0, null);
	}
	const data = await res.json().catch(() => null);
	if (!res.ok) throw path === '/v1/review/login' ? errorFrom(res.status, data) : fail(res.status, data);
	return data as T;
}

/** Fetches a file and hands it to the browser to save. Unlike a plain link, a refusal can be shown on the page. */
export async function download(path: string): Promise<Headers> {
	let res: Response, file: Blob;
	try {
		res = await fetch(path);
		if (!res.ok) throw fail(res.status, await res.json().catch(() => null));
		file = await res.blob();
	} catch (e) {
		throw e instanceof ApiError ? e : errorFrom(0, null);
	}
	const a = document.createElement('a');
	a.href = URL.createObjectURL(file);
	a.download = res.headers.get('Content-Disposition')?.match(/filename="(.+?)"/)?.[1] ?? 'ekspor';
	a.click();
	setTimeout(() => URL.revokeObjectURL(a.href), 60_000); // Safari still reads it after the click
	return res.headers;
}
