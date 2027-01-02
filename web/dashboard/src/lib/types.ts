export type Gate = 'green' | 'yellow' | 'red';
export type Status = 'queued' | 'processing' | 'done' | 'failed';

export interface Me {
	username: string;
	role: 'admin' | 'reviewer';
	/** Archived types are listed too: their pages still have a name. An API from before archiving sends no `active`. */
	profiles: { name: string; project_name: string; active?: boolean }[];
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
	/** Only the boxes on the photo were added. */
	located?: boolean;
}

/** Where the fields stand on the photo: [x1, y1, x2, y2] from 0 to 1 per path; null when not looked for. */
export type Locations = { boxes: Record<string, Box> } | null;
export type Box = [number, number, number, number];

export interface Overview {
	pages: Partial<Record<Status, number>>;
	gates: Record<Gate, number>;
	todo: Record<Gate, number>;
	processing: { page_id: string; profile: string; attempts: number; started_at: string; running_s: number; stage: string | null; steps: string[] }[];
	waiting: number | null;
	schedule_window: string | null;
	processing_now_allowed: boolean;
	next_window_start: string | null;
}

/** /v1/admin/stats: today and the six days before it. */
export interface Stats {
	since: string;
	processed: { total: number; previous: number; gates: Record<Gate, number>; by_day: ({ date: string } & Record<Gate, number>)[] };
	accuracy: { pages: number; correct: number; fields: number };
	ocr_confidence: { mean: number | null; pages: number; doubtful_pages: number; limit: number };
	workflow: Record<'received' | 'done' | 'running' | 'stuck', number>;
	pipeline: Record<'reading' | 'review' | 'approved' | 'accepted', number>;
	exceptions: Record<'doubtful' | 'broken_rules' | 'unread' | 'rephoto', number>;
	stages: { stage: string; seconds: number }[];
}

/** A page that ended without a result. */
export interface UnreadPage {
	page_id: string;
	profile: string;
	error: string | null;
	attempts: number;
	finished_at: string;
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
	/** Null: the name typed at a failed login is not an account. */
	actor: string | null;
	action: string;
	detail: AuditDetail;
}

export interface AuditDetail {
	changed?: string[];
	accepted_issues?: string[];
	duplicate?: boolean;
	format?: string;
	pages?: number;
	filters?: Record<string, string | string[]>;
	version?: number;
	changes?: Record<string, unknown>;
	restored_from?: number | null;
	retention_days?: number;
	user?: string;
	role?: string;
	projects?: string[];
	type?: string;
	active?: boolean;
	added?: string[];
	removed?: string[];
	detail?: string;
	clock_warning?: string;
}

/** An entry in the audit log of the whole system. */
export interface AuditRow extends AuditEntry {
	page_id: string | null;
}

type Properties = Record<string, FieldSchema>;

export interface PageData {
	document_type?: unknown;
	page_number_detected?: unknown;
	header_context?: Record<string, unknown> | null;
	extracted_records?: Record<string, unknown>[] | null;
}

export interface Issue {
	path: string;
	message: string;
	/** Only in a check of edited data: `doubt` is what a model was unsure of, the rest breaks a rule. */
	kind?: string;
}

export interface FieldSchema {
	type?: string | string[];
	enum?: string[];
	description?: string;
}

/** One page of the review queue. */
export interface QueueItem extends PageState {
	profile: string;
	priority: string;
	created_at: string;
	reviewed_by: string | null;
	reviewed_at: string | null;
	n_issues: number;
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
		/** Raised by every decision; a decision on an older version is refused. */
		version: number;
		/** 0: the server's own settings; null: not known. */
		config_version: number | null;
	};
	profile: {
		name: string;
		project_name: string;
		/** Name of a field per path ("extracted_records[].jumlah"); empty for a type that never got names. */
		labels?: Record<string, string>;
		/** Paths of the fields that hold an amount of money. */
		money_fields?: string[];
		output_schema: {
			properties: { document_type: FieldSchema; page_number_detected: FieldSchema; header_context?: { properties?: Properties }; extracted_records: { items: { properties: Properties } } };
		};
	};
	model: { data: PageData; name: string | null; pipeline: 'pola1' | 'pola2'; ocr_text: string | null };
	reviewed: PageData | null;
	issues: Issue[];
	locations: Locations;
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

/** What a field of a document type holds; app/domain/document_type.py explains each. */
export type FieldKind = 'teks' | 'angka' | 'uang' | 'tanggal' | 'jam' | 'pilihan' | 'kode' | 'yatidak' | 'daftar' | 'tekanan';
export type Writing = 'tangan' | 'cetak' | 'campuran';

export interface TypeField {
	key?: string;
	label: string;
	type: FieldKind;
	required: boolean;
	options?: string[];
	outside?: 'error' | 'warning' | 'schema';
	min?: number;
	max?: number;
	mask?: string;
}
export interface TypeCheck {
	kind: 'kali' | 'jumlah' | 'total';
	a?: string;
	b?: string;
	c?: string;
	d?: string;
	/** A tax that may be in the prices already. */
	e?: string;
}
export interface TypeDefinition {
	title: string;
	writing: Writing;
	hint: string;
	head: TypeField[];
	rows: TypeField[];
	checks: TypeCheck[];
}
export interface TypeRow {
	name: string;
	title: string;
	version: number;
	active: boolean;
	pages: number;
	/** Number of fields. */
	head: number;
	rows: number;
}
export interface TypeView {
	name: string;
	version: number;
	latest: number;
	active: boolean;
	pages: number;
	definition: TypeDefinition;
	reviewers: { username: string; allowed: boolean }[];
	history: { version: number; at: string; by: string; active: boolean }[];
}
/** `path` is a place in the definition: "title", "rows[2].mask", "checks[0]". */
export interface TypeError {
	path: string;
	message: string;
}

/** One photo read with a document type that is not saved yet. */
export interface TypeTrial {
	test_id: string;
	status: ConfigTrial['status'];
	error: string | null;
	profile: Pick<PageDetail['profile'], 'output_schema' | 'labels' | 'money_fields'>;
	result: ConfigTrial['result'];
}
