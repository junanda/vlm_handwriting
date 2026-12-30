const plain = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 0 });
const cents = new Intl.NumberFormat('id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** 1500000 -> "1.500.000", the way a person types it. */
export const amountText = (n: number) => (Number.isInteger(n) ? plain : cents).format(n);
export const rupiah = (n: number) => `${n < 0 ? '-' : ''}Rp${amountText(Math.abs(n))}`;

/** The same amounts as app/domain/money.py: undefined when it is not certain which one is meant ("1.5"). */
export function readAmount(text: string): number | undefined {
	const t = text.replace(/\s+/g, '').replace(/^(rp\.?|idr)/i, '').replace(/[,.]?[-–—=]+$/, '');
	const m = t.match(/^([-–]?)(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d\d))?$/) ?? t.match(/^([-–]?)(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d\d))?$/);
	if (!m) return undefined;
	const amount = Number(m[2].replace(/\D/g, '')) + Number(m[3] ?? 0) / 100;
	return m[1] ? -amount : amount;
}
