import { NAMES } from './settings';
import { count, dateTime, GATES, reviewLabel, sentence } from './text';
import type { AuditDetail, AuditRow } from './types';

/** The system's own programs in the log. */
export const PROGRAMS: Record<string, string> = {
	worker: 'Worker (sistem)',
	retention: 'Retensi (sistem)',
	cli: 'Perintah di server'
};

const STATUS: Record<string, string> = { queued: 'menunggu giliran', processing: 'sedang dibaca', done: 'selesai dibaca', failed: 'gagal dibaca' };

/** "header_context.tanggal" -> "tanggal"; "extracted_records[0].jam" -> "jam baris 1" */
export function fieldName(path: string): string {
	const row = path.match(/^extracted_records\[(\d+)\](?:\.(.+))?$/);
	if (row) return `${(row[2] ?? 'isi').replaceAll('_', ' ')} baris ${+row[1] + 1}`;
	if (path === 'extracted_records') return 'jumlah baris';
	return path.replace(/^header_context\./, '').replaceAll('_', ' ');
}

function filters(f: NonNullable<AuditDetail['filters']>, project: (name: string) => string): string {
	const one = (k: string) => f[k] as string | undefined;
	const said = [
		Array.isArray(f.profiles) && f.profiles.map(project).join(' dan '),
		one('status') && STATUS[one('status')!],
		one('gate') && GATES[one('gate') as keyof typeof GATES].toLowerCase(),
		one('review') && (one('review') === 'none' ? 'belum ditinjau' : reviewLabel(one('review') as 'approved').toLowerCase()),
		one('since') && `diunggah sejak ${dateTime(one('since')!)}`,
		one('until') && `sebelum ${dateTime(one('until')!)}`
	].filter(Boolean);
	return said.length ? `saringan: ${said.join(', ')}` : 'tanpa saringan';
}

const listed = (paths: string[]) => paths.slice(0, 4).map(fieldName).join(', ') + (paths.length > 4 ? `, dan ${paths.length - 4} lainnya` : '');

/** What the entry adds to its action. The log holds names of fields, never their values. */
export function describe({ action, detail: d }: AuditRow, project: (name: string) => string): string {
	const parts: (string | number | false | undefined)[] = [];
	if (action === 'upload') parts.push(d.duplicate && 'foto yang sama sudah pernah dikirim');
	if (action === 'approve')
		parts.push(
			d.changed?.length ? `${d.changed.length} isian diubah: ${listed(d.changed)}` : 'tanpa perubahan',
			d.accepted_issues?.length && `diterima walau melanggar aturan: ${listed(d.accepted_issues)}`
		);
	if (action === 'export') parts.push(`${d.format?.toUpperCase()}, ${count(d.pages)} halaman`, d.filters && filters(d.filters, project));
	if (action === 'config_change')
		parts.push(
			`versi ${d.version}`,
			d.restored_from != null && (d.restored_from ? `mengembalikan versi ${d.restored_from}` : 'mengembalikan pengaturan server'),
			Object.keys(d.changes ?? {})
				.map((k) => NAMES[k as keyof typeof NAMES] ?? k)
				.join(', ')
		);
	if (action.startsWith('document_type_') && d.type) {
		const keys = (list?: string[]) => list?.length && list.map((k) => k.replace(/^(head|rows)\./, '').replaceAll('_', ' ')).join(', ');
		const people = action === 'document_type_reviewers';
		const [added, removed] = [people ? d.added?.join(', ') : keys(d.added), people ? d.removed?.join(', ') : keys(d.removed)];
		parts.push(
			project(d.type),
			d.version && `versi ${d.version}`,
			d.active !== undefined && (d.active ? 'dipakai lagi' : 'diarsipkan'),
			added && `ditambah: ${added}`,
			removed && `dihapus: ${removed}`
		);
	}
	if (action === 'photo_delete') parts.push(d.retention_days !== undefined && `masa simpan ${count(d.retention_days)} hari`);
	if (action.startsWith('user_'))
		parts.push(d.user, d.role && (d.role === 'admin' ? 'administrator' : 'validator'), d.projects?.map(project).join(', '));
	if (action.startsWith('clock_')) parts.push(d.detail);
	parts.push(d.clock_warning);
	const text = parts.filter(Boolean).join('; ');
	return d.user ? text : sentence(text); // an account name is written as it is
}
