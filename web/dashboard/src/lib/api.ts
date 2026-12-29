import type { Issue } from './types';

export class ApiError extends Error {
	constructor(
		readonly status: number, // 0: the server was not reached
		message: string,
		/** Fields that break a rule, when the server refused a decision because of them. */
		readonly issues?: Issue[]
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
	const rich = detail as { message?: unknown; issues?: Issue[] } | undefined;
	if (typeof rich?.message === 'string') return new ApiError(status, rich.message, rich.issues);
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
			headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
			body: body === undefined ? undefined : JSON.stringify(body)
		});
	} catch {
		throw errorFrom(0, null);
	}
	const data = await res.json().catch(() => null);
	if (!res.ok) throw path === '/v1/review/login' ? errorFrom(res.status, data) : fail(res.status, data);
	return data as T;
}
