import type { Attachment } from 'svelte/attachments';
import type { Gate } from './types';

export interface TipContent {
	title: string;
	text?: string;
	rows?: { tone: Gate; name: string; value: string; text?: string; dim?: boolean }[];
	foot?: string;
}

interface Shown {
	el: Element;
	/** The colour pointed at: the part under the pointer, or the element itself. */
	hot?: Gate;
	content: (hot?: Gate) => TipContent;
	beside: boolean;
}

/** The one explanation on screen (Tooltip.svelte shows it). */
class Tips {
	shown = $state.raw<Shown>();
	hide = () => (this.shown = undefined);
}
export const tips = new Tips();

/** Explains a part of a chart on hover, keyboard focus and tap. */
export function tip(content: Shown['content'], beside = false): Attachment {
	return (el) => {
		const show = (e: Event) => {
			const part = (e.target as Element).closest<HTMLElement>('[data-gate]');
			tips.shown = { el, hot: part?.dataset.gate as Gate | undefined, content, beside };
		};
		const focus = (e: Event) => {
			if (el.matches(':focus-visible')) show(e);
		};
		el.addEventListener('pointerover', show);
		el.addEventListener('pointerleave', tips.hide);
		el.addEventListener('focus', focus);
		el.addEventListener('blur', tips.hide);
		el.addEventListener('click', show); // a tap ends with pointerleave, then click
		return () => {
			if (tips.shown?.el === el) tips.hide();
			el.removeEventListener('pointerover', show);
			el.removeEventListener('pointerleave', tips.hide);
			el.removeEventListener('focus', focus);
			el.removeEventListener('blur', tips.hide);
			el.removeEventListener('click', show);
		};
	};
}
