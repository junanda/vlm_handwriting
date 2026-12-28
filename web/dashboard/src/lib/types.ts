export type Gate = 'green' | 'yellow' | 'red';
export type Status = 'queued' | 'processing' | 'done' | 'failed';

export interface Me {
	username: string;
	role: 'admin' | 'reviewer';
	profiles: { name: string; project_name: string }[];
	clock: { synced: boolean | null; detail: string };
}

export interface PageState {
	page_id: string;
	status: Status;
	gate: Gate | null;
}

/** One `page` event of /v1/admin/stream. */
export interface Change extends PageState {
	profile: string;
	review_status: string | null;
	needs_review: boolean;
}

export interface Overview {
	pages: Partial<Record<Status, number>>;
	gates: Record<Gate, number>;
	todo: Record<Gate, number>;
	processing: { page_id: string; profile: string; attempts: number; started_at: string; running_s: number }[];
	waiting: number | null;
	schedule_window: string | null;
	processing_now_allowed: boolean;
	next_window_start: string | null;
}

export interface Health {
	postgres: { ok: boolean };
	rabbitmq: { ok: boolean };
	model_servers: { name: 'vlm' | 'ocr'; url: string; ok: boolean }[];
	workers: { ok: boolean; items: { worker_id: string; online: boolean; seen_s_ago: number; pages: string[] }[] };
	disk: { ok: boolean; free_bytes: number; free_pct: number };
	clock: { synced: boolean | null; detail: string };
}
