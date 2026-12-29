const TEN = BigInt(10);

/** Digits, and how many of them follow the point. */
type Written = [digits: bigint, places: number];

function written(value: number): Written {
  const [mantissa, exponent = "0"] = String(value).split("e");
  const [whole, fraction = ""] = mantissa.split(".");
  return [BigInt(whole + fraction), fraction.length - Number(exponent)];
}

/** Digits rounded to so many places, in units of the last: 2.675 to two is 268. */
function toPlaces([digits, from]: Written, places: number): bigint {
  const extra = from - places;
  if (extra <= 0) return digits * TEN ** BigInt(-extra);
  const unit = TEN ** BigInt(extra);
  // A half goes away from zero, as in policybench/cents.py: the division drops the rest.
  const half = unit / BigInt(2);
  return (digits < 0 ? digits - half : digits + half) / unit;
}

const rounded = (value: number, places: number) => toPlaces(written(value), places);

/** How far apart two amounts are, on their digits: as floats, 11.415 - 10.4 < 1.015. */
function apart(one: number, other: number): Written {
  const [a, aPlaces] = written(one);
  const [b, bPlaces] = written(other);
  const places = Math.max(aPlaces, bPlaces, 0);
  const by =
    a * TEN ** BigInt(places - aPlaces) - b * TEN ** BigInt(places - bPlaces);
  return [by < 0 ? -by : by, places];
}

/** The text of an amount so rounded, in the reader's own digits and separators. */
function amountText(
  units: bigint,
  places: number,
  currencySymbol: "$" | "£",
  locale?: string,
): string {
  const numbers = new Intl.NumberFormat(locale);
  const digits = String(units).replace("-", "").padStart(places + 1, "0");
  const point = digits.length - places;
  let text = numbers.format(BigInt(digits.slice(0, point)));
  if (places && units) {
    const mark = numbers.formatToParts(0.5).find(({ type }) => type === "decimal");
    const decimals = digits.slice(point).replace(/0+$/, "").padEnd(2, "0");
    text += mark!.value + Array.from(decimals, (d) => numbers.format(+d)).join("");
  }
  return `${units < 0 ? "-" : ""}${currencySymbol}${text}`;
}

export function formatCurrency(
  value: number,
  currencySymbol: "$" | "£" = "$",
  cents = false
): string {
  const places = cents ? 2 : 0;
  return amountText(rounded(value, places), places, currencySymbol);
}

/** How far apart two amounts are, in whole dollars or in cents. */
export function formatDifference(
  one: number,
  other: number,
  currencySymbol: "$" | "£" = "$",
  cents = false,
): string {
  const places = cents ? 2 : 0;
  return amountText(toPlaces(apart(one, other), places), places, currencySymbol);
}

/** Two amounts that people would call the same: they round to the same cent. */
export const sameAmount = (one: number, other: number) =>
  rounded(one, 2) === rounded(other, 2);

/**
 * How to write amounts that have no mark: whole dollars, or cents if dollars would
 * make two different ones read alike, or two of the same read apart.
 */
export function unmarkedAmounts(
  amounts: number[],
  currencySymbol: "$" | "£" = "$",
): (value: number) => string {
  const alike = (a: number, b: number) => rounded(a, 0) === rounded(b, 0);
  const cents = amounts.some((a) =>
    amounts.some((b) => alike(a, b) !== sameAmount(a, b)),
  );
  return (value) => formatCurrency(value, currencySymbol, cents);
}

/** Whether an answer is so near that its error is told in cents, if it is wrong. */
export function nearby(amount: number, answer: number): boolean {
  const [by, places] = apart(amount, answer);
  return by * BigInt(2) < BigInt(3) * TEN ** BigInt(places);
}

/** Whether an answer looks at most 1 from an amount, both rounded to so many places. */
function looksRight(amount: number, answer: number, places: number): boolean {
  const by = rounded(amount, places) - rounded(answer, places);
  const one = TEN ** BigInt(places);
  return by <= one && by >= -one;
}

/**
 * One way to write a row of answers: whole dollars, or cents (or more) if in whole
 * dollars an answer would look right that is wrong. `scored` has each answer after an
 * amount that the reader compares it with.
 */
export function rowAmounts(
  scored: [amount: number, answer: number][],
  right: (amount: number, answer: number) => boolean,
  currencySymbol: "$" | "£" = "$",
): (value: number) => string {
  let places = 0;
  while (scored.some(([a, b]) => looksRight(a, b, places) !== right(a, b))) {
    places += places ? 1 : 2;
  }
  return (value) => amountText(rounded(value, places), places, currencySymbol);
}

/**
 * How to write an amount, the answer held to it, and any other amounts shown with
 * them: whole dollars, or cents if dollars leave two of them alike. The few that still
 * look alike get more places, up to all their digits. The mark (`right`) can be read
 * off the texts of the first two: an answer $1.004 away doesn't look $1 away, and one
 * $1.20 away doesn't look $2 away. An answer can read as another of the amounts only if
 * the two are the same to the cent. All this is settled on the digits, and the reader's
 * locale only writes them.
 */
export function markedAmounts(
  amount: number,
  answer: number | null,
  beside: number[],
  right: (amount: number, answer: number) => boolean,
  currencySymbol: "$" | "£" = "$",
  locale?: string,
): (value: number) => string {
  const others = [amount, ...beside];
  const marked = (places: number) => {
    if (answer === null) return true;
    if (!places && nearby(amount, answer) && !right(amount, answer)) return false;
    const look = rounded(answer, places);
    return (
      looksRight(amount, answer, places) === right(amount, answer) &&
      others.every((v) => rounded(v, places) !== look || sameAmount(v, answer))
    );
  };
  const near = answer === null || others.some((value) => sameAmount(answer, value));
  let left = [...new Set(near ? others : [...others, answer])];
  const settled = new Map<number, number>();
  for (let places = 0; left.length > 0; places += places ? 1 : 2) {
    const looks = left.map((value) => rounded(value, places));
    const count = new Map<bigint, number>();
    for (const look of looks) count.set(look, (count.get(look) ?? 0) + 1);
    // Nor may one look like an answer that differs from it to the cent.
    const look = answer === null ? null : rounded(answer, places);
    const told = new Set(
      left.filter(
        (value, i) =>
          count.get(looks[i]) === 1 &&
          (looks[i] !== look || sameAmount(value, answer!)),
      ),
    );
    // The two that the mark compares get the same places.
    const pair = left.filter((value) => value === amount || value === answer);
    if (!pair.every((value) => told.has(value)) || !marked(places)) {
      for (const value of pair) told.delete(value);
    }
    if (places === 0 && told.size < left.length) continue;
    for (const value of told) settled.set(value, places);
    left = left.filter((value) => !told.has(value));
  }
  return (value) => {
    const places = settled.get(value) ?? settled.get(amount)!;
    return amountText(rounded(value, places), places, currencySymbol, locale);
  };
}
