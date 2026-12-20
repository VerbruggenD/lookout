// Money helpers. Amounts are always integer cents; parsing is done with strings
// and integer arithmetic so no floating-point rounding can creep in.

// PostgreSQL int4 upper bound, matching the backend's balance_cents column.
const MAX_CENTS = 2_147_483_647;

/** Format integer cents as euro, e.g. 123456 -> "€1,234.56". */
export function formatCents(cents: number): string {
  const wholeCents = Math.trunc(cents);
  const sign = wholeCents < 0 ? "-" : "";
  const abs = Math.abs(wholeCents);
  const whole = Math.floor(abs / 100);
  const fraction = abs % 100;
  const grouped = String(whole).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${sign}€${grouped}.${String(fraction).padStart(2, "0")}`;
}

/** Render integer cents for an input field, e.g. 123456 -> "1234.56". */
export function centsToEuroInput(cents: number): string {
  const wholeCents = Math.trunc(cents);
  const sign = wholeCents < 0 ? "-" : "";
  const abs = Math.abs(wholeCents);
  const whole = Math.floor(abs / 100);
  const fraction = abs % 100;
  return `${sign}${whole}.${String(fraction).padStart(2, "0")}`;
}

/**
 * Parse a euro amount into integer cents, or null when invalid.
 *
 * Accepts both dot and comma decimals ("1234.56", "1234,56") and grouped
 * formats ("1.234,56", "1,234.56"). When both separators appear, the rightmost
 * one is the decimal separator. A single separator is always a decimal
 * separator, so "12.345" is rejected as too many decimals rather than guessed
 * as thousands. Repeated separators without the other kind are treated as
 * thousands grouping ("1.234.567").
 */
export function parseEuroToCents(input: string): number | null {
  let body = input.trim();
  if (!body) return null;

  let negative = false;
  if (body.startsWith("+") || body.startsWith("-")) {
    negative = body.startsWith("-");
    body = body.slice(1);
  }
  if (!body || !/^[0-9.,]+$/.test(body) || !/[0-9]/.test(body)) return null;

  const dotCount = (body.match(/\./g) ?? []).length;
  const commaCount = (body.match(/,/g) ?? []).length;

  let wholeDigits: string;
  let fractionDigits: string;

  if (dotCount > 0 && commaCount > 0) {
    const decimalSep = body.lastIndexOf(".") > body.lastIndexOf(",") ? "." : ",";
    const thousandsSep = decimalSep === "." ? "," : ".";
    const decimalCount = decimalSep === "." ? dotCount : commaCount;
    if (decimalCount !== 1) return null;
    const decimalIndex = body.indexOf(decimalSep);
    const integerPart = body.slice(0, decimalIndex);
    const decimalPart = body.slice(decimalIndex + 1);
    const grouping = new RegExp(`^\\d{1,3}(\\${thousandsSep}\\d{3})+$`);
    if (!grouping.test(integerPart)) return null;
    if (!/^\d{1,2}$/.test(decimalPart)) return null;
    wholeDigits = integerPart.split(thousandsSep).join("");
    fractionDigits = decimalPart;
  } else if (dotCount > 0 || commaCount > 0) {
    const sep = dotCount > 0 ? "." : ",";
    const count = dotCount > 0 ? dotCount : commaCount;
    const parts = body.split(sep);
    if (count === 1) {
      const [whole, fraction] = parts;
      if (!/^\d+$/.test(whole) || !/^\d{1,2}$/.test(fraction)) return null;
      wholeDigits = whole;
      fractionDigits = fraction;
    } else {
      const grouping = new RegExp(`^\\d{1,3}(\\${sep}\\d{3})+$`);
      if (!grouping.test(body)) return null;
      wholeDigits = parts.join("");
      fractionDigits = "00";
    }
  } else {
    wholeDigits = body;
    fractionDigits = "00";
  }

  const normalizedWhole = wholeDigits.replace(/^0+(?=\d)/, "");
  if (normalizedWhole.length > 10) return null;
  const wholeValue = Number(normalizedWhole);
  const paddedFraction = fractionDigits.length === 1 ? `${fractionDigits}0` : fractionDigits;
  const fractionValue = Number(paddedFraction);
  if (!Number.isSafeInteger(wholeValue) || !Number.isSafeInteger(fractionValue)) return null;

  const absCents = wholeValue * 100 + fractionValue;
  if (absCents > MAX_CENTS) return null;
  if (absCents === 0) return 0;
  return negative ? -absCents : absCents;
}
