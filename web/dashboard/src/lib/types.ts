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
	review_status: 'approved' | 'rephoto' | null;
}

/** One `page` event of /v1/admin/stream. */
export interface Change extends PageState {
	profile: string;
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
	/** ok is false when pages wait and nothing has been read for a while. */
	queue: { ok: boolean; queued: number; idle_s: number | null };
	model_servers: { name: 'vlm' | 'ocr'; url: string; ok: boolean }[];
	workers: { ok: boolean; items: { worker_id: string; online: boolean; seen_s_ago: number; pages: string[] }[] };
	disk: { ok: boolean; free_bytes: number; free_pct: number };
	clock: { synced: boolean | null; detail: string };
}

export interface PageRow extends PageState {
	profile: string;
	created_at: string;
	n_issues: number;
	reviewed_by: string | null;
	photo_deleted_at: string | null;
}

export interface PageEvent {
	id: number;
	at: string;
	page_id: string | null;
	profile: string | null;
	stage: string;
	level: 'info' | 'warning' | 'error';
	message: string;
	duration_s: number | null;
	attempt: number | null;
}

export interface AuditEntry {
	id: number;
	at: string;
	actor: string;
	action: string;
	detail: { changed?: string[] };
}

type Properties = Record<string, unknown>;

export interface PageData {
	document_type?: unknown;
	page_number_detected?: unknown;
	header_context?: Record<string, unknown> | null;
	extracted_records?: Record<string, unknown>[] | null;
}

export interface Issue {
	path: string;
	message: string;
}

export interface PageDetail {
	page: PageState & {
		attempts: number;
		error: string | null;
		latency_s: number | null;
		created_at: string;
		finished_at: string | null;
		review_note: string | null;
		reviewed_by: string | null;
		reviewed_at: string | null;
		photo_deleted_at: string | null;
		/** 0: the server's own settings; null: not known. */
		config_version: number | null;
	};
	profile: {
		name: string;
		project_name: string;
		output_schema: {
			properties: { header_context?: { properties?: Properties }; extracted_records: { items: { properties: Properties } } };
		};
	};
	model: { data: PageData; name: string | null; pipeline: 'pola1' | 'pola2'; ocr_text: string | null };
	reviewed: PageData | null;
	issues: Issue[];
}

/** The settings an admin may change. */
export interface ModelValues {
	pipeline_mode: 'pola1' | 'pola2';
	vlm_base_url: string;
	vlm_model: string;
	img_max_side: number;
	ocr_base_url: string;
	ocr_model: string;
	ocr_max_side: number;
	ocr_word_conf: number;
}

export interface ConfigVersion {
	version: number;
	at: string;
	by: string;
	changes: Record<string, [string | number, string | number]>;
	restored_from: number | null;
	/** Follows the server's settings instead of holding its own. */
	environment: boolean;
}

export interface Config {
	/** The version in effect; 0 is the server's own settings. */
	version: number;
	/** The newest saved version, which a change builds on. Not in effect when there is a `problem`. */
	latest: number;
	problem: string | null;
	settings: Record<string, { value: string | number; env: string; source: 'dashboard' | 'environment' | 'default' }>;
	history: ConfigVersion[];
	profiles: {
		name: string;
		project_name: string;
		pipeline: 'pola1' | 'pola2';
		pipeline_source: 'profile' | 'settings';
		self_consistency: boolean;
	}[];
	/** config_version is missing in a worker from before settings could be changed here. */
	workers: { worker_id: string; online: boolean; config: Record<string, string | number> & { config_version?: number } }[];
}

export interface ModelServer {
	url: string;
	models: string[] | null;
}

export interface ConfigTrial {
	test_id: string;
	page_id: string;
	status: 'queued' | 'running' | 'done' | 'failed';
	error: string | null;
	settings: ModelValues;
	result: { data: PageData; gate: Gate; issues: Issue[]; latency_s: number } | null;
}
