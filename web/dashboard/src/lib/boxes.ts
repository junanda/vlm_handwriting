import type { Box, Locations } from './types';

/** A field with a box on the photo. */
export interface Spot {
	place: string;
	box: Box;
	kind: 'doubt' | 'wrong' | 'plain';
	label: string;
}
/** Boxes by place: "h.tanggal" or "3.jam", with the rows as the model read them. */
export type Boxes = Record<string, Box>;

const DOUBT = /ragu|tidak terbaca|berbeda|keyakinan/i;
export const kindOf = (message: string) => (DOUBT.test(message) ? 'doubt' : 'wrong');

export function boxesOf(found: Locations | undefined): Boxes | undefined {
	return (
		found &&
		Object.fromEntries(
			Object.entries(found.boxes).map(([path, box]) => [
				path.replace(/^header_context\./, 'h.').replace(/^extracted_records\[(\d+)\]\./, '$1.'),
				box
			])
		)
	) || undefined;
}

/** For a field without a box (a signature has no text to look for): the area of what was found in its row. */
export function rowArea(boxes: Boxes, place: string): Box | undefined {
	if (boxes[place] || !/^\d+\./.test(place)) return;
	const row = place.slice(0, place.indexOf('.') + 1);
	const found = Object.entries(boxes).flatMap(([k, b]) => (k.startsWith(row) ? [b] : []));
	if (!found.length) return;
	const side = (i: number) => found.map((b) => b[i]);
	return [Math.min(...side(0)), Math.min(...side(1)), Math.max(...side(2)), Math.max(...side(3))];
}
