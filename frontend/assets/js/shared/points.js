/**
 * Pure point-distribution helpers for exams (total = 100.00, 2-decimal numeric(6,2) precision).
 * Uses integer hundredths ("cents") so floating-point drift never breaks exact sum === 100.
 */

/**
 * Splits `target` (default 100) evenly across `count` questions at 0.01 precision.
 * Examples:
 * - 40 questions -> 40 × 2.5
 * - 50 questions -> 50 × 2
 * - 25 questions -> 25 × 4
 * - 16 questions -> 16 × 6.25
 * - 30 questions -> 10 × 3.34 + 20 × 3.33 (exact sum = 100)
 */
export function distributePoints(count, target = 100) {
  const n = Math.floor(Number(count) || 0);
  if (n <= 0) return [];
  const totalCents = Math.round(Number(target) * 100);
  const base = Math.floor(totalCents / n);
  const remainder = totalCents - base * n;
  const out = new Array(n);
  for (let i = 0; i < n; i++) {
    out[i] = (base + (i < remainder ? 1 : 0)) / 100;
  }
  return out;
}

/** Exact sum of weights rounded to 2 decimal places (avoids 99.99999999999999). */
export function sumPoints(weights) {
  let cents = 0;
  for (const w of weights) {
    const n = Number(w);
    if (Number.isFinite(n)) cents += Math.round(n * 100);
  }
  return cents / 100;
}

/** Formats a point value cleanly without trailing zeroes (e.g. 2.5 -> "2.5", 2.00 -> "2"). */
export function formatPoints(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "0";
  const rounded = Math.round(n * 100) / 100;
  return String(rounded);
}

/** Returns true when every weight in a non-empty list has the same 2-decimal value. */
export function isUniformWeights(weights) {
  if (!weights || weights.length === 0) return false;
  const first = Math.round(Number(weights[0]) * 100);
  for (let i = 1; i < weights.length; i++) {
    if (Math.round(Number(weights[i]) * 100) !== first) return false;
  }
  return true;
}
