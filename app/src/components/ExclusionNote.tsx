import type { ReferenceExclusion, ScenarioPrediction } from "../types";
import { formatCurrency } from "../format";
import { binaryFlag } from "../lib/scoring";
import { describeExclusionReason } from "../lib/predictionStatus";

function flagText(value: number): string {
  const flag = binaryFlag(value);
  return flag === null ? "Invalid" : flag === 1 ? "Yes" : "No";
}

/**
 * Why an output contributes to no model's score. Rendered in the prediction
 * detail dialog for rows the payload marks `scored: false`; the release's
 * exclusion record, when present, supplies the alternative reading and the
 * reference under it.
 */
export default function ExclusionNote({
  pred,
  exclusion,
  isBinary,
  currencySymbol,
  amounts = (value) => formatCurrency(value, currencySymbol),
}: {
  pred: ScenarioPrediction;
  exclusion?: ReferenceExclusion;
  isBinary: boolean;
  currencySymbol: "$" | "£";
  /** The dialog's own text of an amount, so it reads the same in both. */
  amounts?: (value: number) => string;
}) {
  const formatValue = isBinary ? flagText : amounts;
  const reasonCode = exclusion?.reasonCode ?? pred.excludedReason;
  const isDefect = reasonCode === "reference_engine_defect";
  const isLaterLaw = reasonCode === "reference_law_published_after_freeze";
  const unlistedInput =
    isDefect || isLaterLaw
      ? undefined
      : (exclusion?.unlistedInput ?? pred.excludedInput)
          ?.trim()
          .replace(/\.$/, "")
          .trimEnd();
  const inputLabel =
    unlistedInput && /^[a-z0-9_]+$/.test(unlistedInput) ? (
      <code className="font-[family-name:var(--font-mono)] text-[12px]">
        {unlistedInput}
      </code>
    ) : (
      unlistedInput
    );
  const reason = describeExclusionReason(reasonCode);
  return (
    <section
      className="mt-4 rounded-lg border border-border-subtle bg-surface px-4 py-3"
      data-testid="exclusion-note"
    >
      <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
        Excluded from scoring
      </div>
      <p className="mt-2 text-sm text-text-secondary leading-relaxed">
        This output is scored for no model: {reason}
        {inputLabel ? <> ({inputLabel})</> : null}
        . The prediction above is shown for inspection and counts neither for
        nor against this model.
      </p>
      {exclusion && isLaterLaw ? (
        <>
          <p className="mt-2 text-sm text-text-secondary leading-relaxed">
            {exclusion.published ? `${exclusion.published}. ` : ""}
            {exclusion.alternativeReading} Under the published figure the value
            is{" "}
            <span className="font-[family-name:var(--font-mono)]">
              {formatValue(exclusion.alternativeValue)}
            </span>
            ; the frozen{" "}
            <span className="font-[family-name:var(--font-mono)]">
              {formatValue(exclusion.frozenValue)}
            </span>{" "}
            used the engine&rsquo;s own figure.
          </p>
          <p className="mt-2 text-xs text-text-muted leading-relaxed">
            {exclusion.law ? `Law: ${exclusion.law}. ` : ""}
            {exclusion.alternativeSource
              ? `Value under the published figure from the law: ${exclusion.alternativeSource}. The frozen value comes from ${exclusion.engineVersion}`
              : `Both values computed with ${exclusion.engineVersion}`}
            ; excluded by the developers on {exclusion.decidedOn}.
            {exclusion.note ? ` ${exclusion.note}` : ""}
          </p>
        </>
      ) : exclusion && isDefect ? (
        <>
          <p className="mt-2 text-sm text-text-secondary leading-relaxed">
            {exclusion.defect ? `${exclusion.defect}. ` : ""}
            {exclusion.alternativeReading} Applying that rule gives{" "}
            <span className="font-[family-name:var(--font-mono)]">
              {formatValue(exclusion.alternativeValue)}
            </span>
            ; the frozen value is{" "}
            <span className="font-[family-name:var(--font-mono)]">
              {formatValue(exclusion.frozenValue)}
            </span>
            .
          </p>
          <p className="mt-2 text-xs text-text-muted leading-relaxed">
            {exclusion.law ? `Law: ${exclusion.law}. ` : ""}
            {exclusion.alternativeSource
              ? `Corrected value from the law: ${exclusion.alternativeSource}. The frozen value comes from ${exclusion.engineVersion}`
              : `Corrected value computed with ${exclusion.engineVersion} and a sandbox fix of the rule`}
            ; excluded by the developers on {exclusion.decidedOn}.
            {exclusion.upstream ? ` Upstream: ${exclusion.upstream}.` : ""}
            {exclusion.note ? ` ${exclusion.note}` : ""}
          </p>
        </>
      ) : exclusion ? (
        <>
          <p className="mt-2 text-sm text-text-secondary leading-relaxed">
            {exclusion.alternativeReading} Under that reading the reference is{" "}
            <span className="font-[family-name:var(--font-mono)]">
              {formatValue(exclusion.alternativeValue)}
            </span>
            ; the frozen value is{" "}
            <span className="font-[family-name:var(--font-mono)]">
              {formatValue(exclusion.frozenValue)}
            </span>
            .
          </p>
          <p className="mt-2 text-xs text-text-muted leading-relaxed">
            The frozen value comes from {exclusion.engineVersion}.{" "}
            {exclusion.law ? `The alternative follows ${exclusion.law}. ` : ""}
            The developers excluded this output on {exclusion.decidedOn}.
            {exclusion.note ? ` ${exclusion.note}` : ""}
          </p>
        </>
      ) : null}
    </section>
  );
}
