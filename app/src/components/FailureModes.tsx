import { useMemo } from "react";
import type {
  BenchData,
  FailureModesPayload,
  HeatmapEntry,
  ProgramFailure,
} from "../types";
import { getVariableLabel } from "../types";
import { acceptsSeveralAnswers } from "../lib/acceptedReadings";
import { getVariableExplainer } from "../variableExplainers";

function formatPct(value?: number | null) {
  if (value == null || Number.isNaN(value)) return "n/a";
  return `${value.toFixed(1)}%`;
}

function getHeatmapScore(entry: HeatmapEntry): number {
  return entry.score ?? entry.within10pct ?? entry.accuracy ?? 0;
}

function StatLine({
  label,
  value,
}: {
  label: string;
  value?: number | null;
}) {
  return (
    <div className="flex items-center justify-between gap-3 text-xs">
      <span className="text-text-muted">{label}</span>
      <span className="text-text font-[family-name:var(--font-mono)]">
        {formatPct(value)}
      </span>
    </div>
  );
}

function ProgramCard({
  program,
  country,
}: {
  program: ProgramFailure;
  country: BenchData["country"];
}) {
  const [targetLabel, positiveLabel, zeroLabel] = !program.isBinary
    ? ["Amount target", "Positive-amount cases", "Zero-amount cases"]
    : program.variable.startsWith("person_")
      ? ["Eligibility flag", "Positive cases", "Negative cases"]
      : [
          "Household eligibility flag",
          "Positive households",
          "Negative households",
        ];

  return (
    <div className="card px-5 py-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            {targetLabel}
          </div>
          <div className="mt-1 text-text text-base font-medium">
            {getVariableLabel(program.variable, country)}
          </div>
        </div>
        <div className="rounded-full border border-border bg-surface px-3 py-1 text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
          Overall {formatPct(program.overallCorrectPct)}
        </div>
      </div>

      <div className="mt-4 space-y-2.5">
        <StatLine label={positiveLabel} value={program.positiveCasePct} />
        <StatLine label={zeroLabel} value={program.zeroCasePct} />
        <StatLine label="With children" value={program.withChildrenPct} />
        <StatLine label="Low income" value={program.lowIncomePct} />
        <StatLine label="High income" value={program.highIncomePct} />
        {!program.isBinary && (
          <StatLine
            label="Underpredict share on positives"
            value={program.underpredictSharePositivePct}
          />
        )}
      </div>
    </div>
  );
}

export function ErrorReadPatterns({
  data,
  variables,
}: {
  data: BenchData;
  variables: string[];
}) {
  const averageScores = useMemo(() => {
    const valuesByVariable: Record<string, number[]> = {};
    for (const entry of data.heatmap) {
      if (entry.condition !== "no_tools" || !variables.includes(entry.variable)) {
        continue;
      }
      if (!valuesByVariable[entry.variable]) valuesByVariable[entry.variable] = [];
      valuesByVariable[entry.variable].push(getHeatmapScore(entry));
    }
    return Object.fromEntries(
      Object.entries(valuesByVariable).map(([variable, values]) => [
        variable,
        values.reduce((sum, value) => sum + value, 0) / values.length,
      ]),
    );
  }, [data.heatmap, variables]);

  return (
    <div className="mt-10">
      <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
        Program notes
      </div>

      <div className="mt-5 space-y-3">
        {variables.map((variable) => {
          const explainer = getVariableExplainer(data.country, variable);
          const avg = averageScores[variable];
          const hasBullets = explainer !== null && explainer.bullets.length > 0;
          const heading = (
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0 flex items-start gap-2">
                {hasBullets && (
                  <span
                    aria-hidden
                    className="mt-0.5 inline-block text-text-muted transition-transform group-open:rotate-90"
                  >
                    ▸
                  </span>
                )}
                <div className="min-w-0">
                  <div className="text-text text-sm font-medium">
                    {getVariableLabel(variable, data.country)}
                  </div>
                  {explainer?.summary && (
                    <p className="mt-1 text-sm leading-relaxed text-text-secondary">
                      {explainer.summary}
                    </p>
                  )}
                </div>
              </div>
              {avg !== undefined && (
                <div className="shrink-0 rounded-full border border-border bg-surface px-3 py-1 text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
                  Avg {avg.toFixed(0)}%
                </div>
              )}
            </div>
          );
          if (explainer === null || explainer.bullets.length === 0) {
            return (
              <div key={variable} className="card px-5 py-4">
                {heading}
              </div>
            );
          }
          return (
            <details
              key={variable}
              className="card px-5 py-4 open:border-primary/30 group"
            >
              <summary className="cursor-pointer list-none">{heading}</summary>
              <ul className="mt-4 space-y-2 border-t border-border-subtle pt-4 text-sm leading-relaxed text-text-secondary">
                {explainer.bullets.map((bullet) => (
                  <li key={bullet} className="flex gap-2">
                    <span className="mt-[0.45rem] h-1.5 w-1.5 shrink-0 rounded-full bg-primary/70" />
                    <span>{bullet}</span>
                  </li>
                ))}
              </ul>
            </details>
          );
        })}
      </div>
    </div>
  );
}

export default function FailureModes({ data }: { data: BenchData }) {
  const country = data.country;
  const tolerance = country === "uk" ? "£1" : "$1";
  const failureModes: FailureModesPayload = data.failureModes;
  const hardestPrograms = [...failureModes.programs].slice(0, 10);
  const errorReadVariables = hardestPrograms
    .map((program) => program.variable)
    .filter((variable) => getVariableExplainer(country, variable) !== null);

  return (
    <div>
      <div className="eyebrow mb-3 animate-fade-up">Failure modes</div>
      <h2
        className="font-[family-name:var(--font-display)] text-4xl md:text-5xl text-text tracking-tight animate-fade-up"
        style={{ animationDelay: "80ms" }}
      >
        Where models still break
      </h2>
      <p
        className="text-text-secondary mt-3 max-w-3xl leading-relaxed animate-fade-up"
        style={{ animationDelay: "160ms" }}
      >
        The hardest part of PolicyBench is not saying when a program is zero. It is
        getting the positive amount right for the households that actually qualify.
        The cards below split those cases apart so the benchmark is not flattered by
        easy zero-answer rows.
      </p>

      <div
        className="card px-5 py-5 mt-8 border-warning/20 bg-warning-soft/30 animate-fade-up"
        style={{ animationDelay: "240ms" }}
      >
        <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
          How to read these cards
        </div>
        <p className="mt-3 text-sm leading-relaxed text-text-secondary">
          On these cards, we accept answers{" "}
          <span className="text-text">within 10% of a nonzero reference amount</span>.
          For a reference of zero, we allow an error of up to {tolerance}.
          For eligibility flags, we require an exact match and show accuracy
          separately for positive and negative cases.
          On the leaderboard, the default score accepts answers within{" "}
          {tolerance} of the accepted amount the model is scored on.
          {acceptsSeveralAnswers(data)
            ? " We group the cases by the PolicyEngine reference. Where a household’s accepted amounts differ from the reference, we compare an answer with the amount its model is scored on."
            : null}
        </p>
      </div>

      <div className="mt-8 grid lg:grid-cols-2 gap-4">
        {hardestPrograms.map((program, index) => (
          <div
            key={program.variable}
            className="animate-fade-up"
            style={{ animationDelay: `${300 + index * 40}ms` }}
          >
            <ProgramCard program={program} country={country} />
          </div>
        ))}
      </div>

      {errorReadVariables.length > 0 && (
        <ErrorReadPatterns data={data} variables={errorReadVariables} />
      )}
    </div>
  );
}
