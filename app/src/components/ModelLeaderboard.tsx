import { useCallback, useMemo, useState } from "react";
import Link from "next/link";
import type {
  BenchData,
  DashboardBundle,
  ModelStat,
  CountryCode,
} from "../types";
import { getVariableLabel } from "../types";
import {
  MODEL_LABELS,
  MODEL_PROVENANCE_NOTES,
  MODEL_RELEASE_DATES,
  getProviderForModel,
} from "../modelMeta";
import ProviderMark from "./ProviderMark";
import { ProgramFilterPanel } from "./ProgramFilterDropdown";
import { programIsActive, type ProgramOption } from "../lib/programFilters";
import {
  SEVERAL_ANSWERS_RULE,
  acceptsSeveralAnswers,
} from "../lib/acceptedReadings";
import { leaderboardScores } from "../lib/leaderboardScores";
import { wouldRank } from "../lib/wouldRank";
import { isCurrentBoard, modelPageHref } from "../lib/boardScope";

import ServingSensitivityChip from "./ServingSensitivityChip";
import {
  NEXT_BOARD_HREF,
  SENSITIVITY_DOC_HREF,
  servingSensitivityCounts,
  servingSensitivityFor,
} from "../lib/servingSensitivity";
import {
  rankWithFallbackScore,
  rankWithRecomputedScores,
} from "../lib/leaderboardRows";
import {
  capitalizeFirst,
  forcedToolClaudeModels,
  joinWithAnd,
  jsonContractClaudeModels,
  numberWord,
} from "../lib/servingConfig";
import { EFFORT_HELP, effortLabel, effortPhrase } from "../lib/claudeEffort";
import {
  SENSITIVITY_VIEWS,
  modelScoresForView,
  viewSupportsSelected,
  type SensitivityViewId,
} from "../lib/sensitivity";

function Badge({
  children,
  variant,
  title,
}: {
  children: React.ReactNode;
  variant: "primary" | "warning" | "danger" | "success";
  title?: string;
}) {
  // Use accessible text tokens (text-warning-text / text-danger-text /
  // text-success-text / text-primary-strong) on -soft fills so badges
  // clear 4.5:1 contrast at the 10px size we render them at.
  const styles = {
    primary: "text-primary-strong bg-primary-soft border-primary/30",
    warning: "text-warning-text bg-warning-soft border-warning/40",
    danger: "text-danger-text bg-danger-soft border-danger/40",
    success: "text-success-text bg-success-soft border-success/30",
  };
  return (
    <span
      title={title}
      className={`inline-block px-2 py-0.5 rounded text-[10px] font-medium tracking-wide uppercase border ${styles[variant]}`}
    >
      {children}
    </span>
  );
}

function accColor(pct: number): "success" | "primary" | "warning" | "danger" {
  if (pct >= 80) return "success";
  if (pct >= 65) return "primary";
  if (pct >= 50) return "warning";
  return "danger";
}

const releaseHelp =
  "Released is the day a model first became publicly available. Paid tiers count; trusted-tester previews do not.";
const costHelp =
  "Costs are estimates in US dollars, for all of one household's outputs and in total for the run. Batch runs are priced at standard synchronous rates.";

type ScoringMode = "exact" | "within1pct" | "continuous";

/** What the reference filters go by on a board that accepts several answers. */
const REFERENCE_FILTER_RULE =
  "Where we accept several answers, the filter goes by the reference alone. A model can be scored there on another accepted answer, which may be zero where the reference isn't, or the other way round.";

/** The rule behind each scoring button, in the board's currency. */
export function scoringHelp(
  mode: ScoringMode,
  currencySymbol: string,
  severalAccepted = false,
): string {
  const flags = severalAccepted
    ? `Eligibility flags must match. ${SEVERAL_ANSWERS_RULE}`
    : "Eligibility flags must match.";
  const [target, itself] = severalAccepted
    ? ["the accepted amount the model is scored on", "that amount"]
    : ["the PolicyEngine reference", "the reference"];
  if (mode === "exact") {
    return `An amount counts when it is within ${currencySymbol}1 of ${target}. ${flags}`;
  }
  if (mode === "within1pct") {
    return `An amount counts when it is within 1% of ${target}, or within ${currencySymbol}1 when ${itself} is zero. For nonzero amounts below ${currencySymbol}100 this is stricter than Exact: an answer of 13 against 12.78 passes Exact and misses here. ${flags}`;
  }
  return severalAccepted
    ? `An amount earns partial credit by its relative error from ${target}. When ${itself} is zero, only an answer of zero counts. ${flags}`
    : `An amount earns partial credit by its relative error. When the reference is zero, only an answer of zero counts. ${flags}`;
}

/** The formula behind the Continuous button. */
export function continuousHelp(severalAccepted: boolean): string {
  const target = severalAccepted ? "target" : "reference";
  return `Bounded score: amount outputs use max(0, 1 - |prediction - ${target}| / |${target}|), clipped to [0, 1], with exact-zero handling when the ${target} is zero; boolean variables require exact 0/1 matching. Awards partial credit for close amount answers; useful for tracking conceptual progress while exact rates remain low.${severalAccepted ? ` The target is the accepted amount the model is scored on. ${SEVERAL_ANSWERS_RULE}` : ""}`;
}

function fmtCost(usd: number | null | undefined, digits: number) {
  if (usd == null || !Number.isFinite(usd)) return null;
  return `$${usd.toFixed(digits)}`;
}

/** A row's costs as text, or null where the run recorded none. */
function runCosts(stat: ModelStat) {
  return {
    // A tenth of a cent keeps the cheapest models above $0.00.
    perHousehold: fmtCost(stat.costPerHousehold, 3),
    total: fmtCost(stat.costUsd, 2),
  };
}

/** Effort, costs and release date on one line, for the narrow layout. */
function mobileFacts(stat: ModelStat, effort?: string): string {
  const { perHousehold, total } = runCosts(stat);
  const released = MODEL_RELEASE_DATES[stat.model];
  return [
    effort,
    perHousehold && `${perHousehold} per household`,
    total && `${total} total`,
    !perHousehold && !total && "cost not recorded",
    released && `released ${released}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

function DesktopCost({ stat }: { stat: ModelStat }) {
  const { perHousehold, total } = runCosts(stat);
  return (
    <>
      {perHousehold ?? (total ? "—" : "Not recorded")}
      {total && (
        <div className="text-[11px] text-text-muted">{total} total</div>
      )}
    </>
  );
}

const zeroBaselineExplanation =
  "What a system would score by answering zero or “not eligible” for every output in this view. Most references on the board are zero, so this line shows how much a system earns by answering zero alone.";

export default function ModelLeaderboard({
  data,
  selectedView,
  dashboard,
  programOptions,
  activeProgramIds,
  activeProgramSummary,
  onResetPrograms,
  onToggleProgram,
  onSelectOnlyProgram,
  versionId,
  liveVersionId,
}: {
  data: BenchData;
  selectedView: CountryCode;
  dashboard: DashboardBundle;
  versionId: string;
  liveVersionId: string;
  programOptions: ProgramOption[];
  activeProgramIds: Set<string>;
  activeProgramSummary: string;
  onResetPrograms: () => void;
  onToggleProgram: (variable: string) => void;
  onSelectOnlyProgram: (variable: string) => void;
}) {
  const severalAccepted = acceptsSeveralAnswers(data);
  const [sensitivityView, setSensitivityView] =
    useState<SensitivityViewId>("household");
  // Headline scoring defaults to "exact": within one currency unit for
  // amounts or a matching eligibility flag. Within-1% (relative tolerance)
  // and Continuous (partial credit) are a click away.
  const [scoringMode, setScoringMode] = useState<ScoringMode>("exact");
  // Reference cases: All by default, but Positives is the right view when
  // (e.g.) UK references are 71% £0 and Exact mode mostly measures
  // "did you say £0?". Zeros surfaces the inverse — eligibility hedging.
  const [referenceFilter, setReferenceFilter] = useState<
    "all" | "positives" | "zeros"
  >("all");
  // Defensive: if a model's payload doesn't include the requested view (stale
  // data.json), fall back to the canonical Household view so the leaderboard
  // still has a defensible ranking.
  const sensitivityUnsupportedForView = useMemo(
    () =>
      sensitivityView !== "household" &&
      !viewSupportsSelected(dashboard, sensitivityView, selectedView),
    [dashboard, selectedView, sensitivityView],
  );
  const effectiveView: SensitivityViewId = sensitivityUnsupportedForView
    ? "household"
    : sensitivityView;

  const sensitivityScores = useMemo(
    () => modelScoresForView(dashboard, effectiveView, selectedView),
    [dashboard, effectiveView, selectedView],
  );

  const sensitivityScoreByModel = useMemo(() => {
    const out = new Map<string, number>();
    for (const entry of sensitivityScores) out.set(entry.model, entry.score);
    return out;
  }, [sensitivityScores]);
  const baseNoTools = useMemo(
    () => data.modelStats.filter((m) => m.condition === "no_tools"),
    [data.modelStats],
  );

  const isProgramActive = useCallback(
    (variable: string) => programIsActive(activeProgramIds, variable),
    [activeProgramIds],
  );

  // Compute the selected metric from scenario rows, not heatmap averages. The
  // algorithm lives in the React-free `canonicalScore` module so it can be
  // verified against the Python canonical scorer in CI (see
  // app/tests/canonicalScore.test.ts). It mirrors Python's scorer: split
  // output-group weights across concrete rows in each household, renormalize
  // within the household, then average households equally.
  const recomputed = useMemo(
    () =>
      leaderboardScores({
        data,
        effectiveView,
        activeProgramIds,
        referenceFilter,
        scoringMode,
      }),
    [data, effectiveView, activeProgramIds, referenceFilter, scoringMode],
  );
  const baseline = recomputed?.baseline;

  const noTools = useMemo<ModelStat[]>(() => {
    if (recomputed) {
      return rankWithRecomputedScores(baseNoTools, recomputed.scores);
    }
    if (scoringMode === "exact" || scoringMode === "within1pct") {
      return rankWithFallbackScore(baseNoTools, (m) =>
        scoringMode === "exact" ? (m.exact ?? 0) : (m.within1pct ?? 0),
      );
    }

    // Continuous mode without scenario weights.
    if (effectiveView === "household") {
      return rankWithFallbackScore(baseNoTools, (m) => m.score);
    }
    // Replace the score with the selected view's precomputed value, drop
    // models without one.
    return rankWithRecomputedScores(baseNoTools, sensitivityScoreByModel);
  }, [
    baseNoTools,
    effectiveView,
    sensitivityScoreByModel,
    recomputed,
    scoringMode,
  ]);
  const noWeightedOutputs =
    recomputed !== null && baseNoTools.length > 0 && noTools.length === 0;

  const activeView = SENSITIVITY_VIEWS.find((v) => v.id === sensitivityView)!;
  // The serving-sensitivity markers describe the live US board's rows. Their
  // comparison is against the row's canonical exact-match score on the
  // unfiltered board (the universe the re-runs were scored on), whatever
  // metric, weighting or program filter the reader has selected.
  const showSensitivity =
    selectedView === "us" && isCurrentBoard(versionId, liveVersionId);
  // How the live board serves its Claude rows, from the frozen serving
  // configuration. The re-runs cover every forced-tool model that thinks by
  // default (sensitivity/claude-thinking-2026-08.md).
  const claudeLabels = (models: string[]) =>
    joinWithAnd(models.map((model) => MODEL_LABELS[model] ?? model));
  const forcedToolRejectingClaudeLabels = claudeLabels(
    jsonContractClaudeModels(),
  );
  const forcedToolClaude = forcedToolClaudeModels();
  const thinkingOff = forcedToolClaude.filter(
    (model) => servingSensitivityFor(model)?.thinkingSuppressedOnBoard,
  );
  const { reruns } = servingSensitivityCounts();
  const unfilteredExact = (model: string): number => {
    const row = baseNoTools.find((entry) => entry.model === model);
    return row?.exact ?? row?.score ?? 0;
  };

  // Amounts are scored in the board's own currency; costs are always in USD.
  const currencySymbol = selectedView === "uk" ? "£" : "$";
  const scoringLabel =
    scoringMode === "exact"
      ? "exact"
      : scoringMode === "within1pct"
        ? "within 1%"
        : "continuous";
  const referenceLabel =
    referenceFilter === "all"
      ? "all cases"
      : referenceFilter === "positives"
        ? "positives only"
        : "zeros only";
  const optionsSummary = `scoring: ${scoringLabel} · cases: ${referenceLabel} · weighting: ${activeView.label.toLowerCase()} · ${activeProgramSummary.toLowerCase()}`;

  const weights = data.globalWeights;
  const weightsCountry = data.country;

  const weightedVariables = useMemo(() => {
    if (!weights) return [] as string[];
    const all = new Set<string>();
    for (const view of ["household", "aggregate", "equal"] as const) {
      const map = weights[view];
      if (map) {
        Object.keys(map)
          .filter(isProgramActive)
          .forEach((v) => all.add(v));
      }
    }
    const ranked = Array.from(all).map((v) => ({
      v,
      key: weights[effectiveView]?.[v] ?? 0,
    }));
    ranked.sort((a, b) => b.key - a.key);
    return ranked.map((r) => r.v);
  }, [weights, effectiveView, isProgramActive]);

  return (
    <div>
      <div className="eyebrow mb-3 animate-fade-up">Leaderboard</div>
      <h2
        id="leaderboard-heading"
        className="font-[family-name:var(--font-display)] text-4xl md:text-5xl text-text tracking-tight animate-fade-up"
        style={{ animationDelay: "80ms" }}
      >
        Model rankings
      </h2>
      {showSensitivity && (
        <div
          className="card mt-5 px-5 py-4 animate-fade-up"
          style={{ animationDelay: "120ms" }}
        >
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            Serving sensitivity · August 2026
          </div>
          <p className="mt-2 text-sm leading-relaxed text-text-secondary">
            {capitalizeFirst(numberWord(forcedToolClaude.length))} Claude rows
            on this board answer through a forced tool call. That turns off
            extended thinking in the {numberWord(thinkingOff.length)} that think
            by default: {claudeLabels(thinkingOff)}. The other{" "}
            {numberWord(forcedToolClaude.length - thinkingOff.length)}{" "}
            are older models that don&apos;t think by default.{" "}
            {forcedToolRejectingClaudeLabels}{" "}
            reject forced calls, so PolicyBench selects JSON answers for them, and
            they still think. PolicyBench sends no model an effort setting, so
            each of these runs at Anthropic&apos;s default:{" "}
            {`${effortPhrase(
              jsonContractClaudeModels(),
              (model) => MODEL_LABELS[model] ?? model,
            )}.`}
          </p>
          <p className="mt-2 text-sm leading-relaxed text-text-secondary">
            We re-ran {numberWord(reruns)} Claude rows with{" "}
            <code>tool_choice: auto</code>, which leaves the tool call to the
            model. Each has a marker that shows its re-run score and what
            changed. The board&apos;s scores stay as they are. The{" "}
            <a href={SENSITIVITY_DOC_HREF} className="text-primary hover:underline">
              sensitivity note
            </a>{" "}
            has all {numberWord(reruns)} runs, and the{" "}
            <a href={NEXT_BOARD_HREF} className="text-primary hover:underline">
              next board version
            </a>{" "}
            moves every model to auto.
          </p>
        </div>
      )}
      <div
        role="region"
        aria-labelledby="leaderboard-heading"
        aria-live="polite"
        aria-atomic="false"
        className="mt-8 space-y-3"
      >
        <p className="sr-only" role="status">
          {noWeightedOutputs
            ? "No weighted outputs match this filter."
            : `${noTools.length} models, ranked by ${
                scoringMode === "exact"
                  ? "exact-match"
                  : scoringMode === "within1pct"
                    ? "within-1% hit rate"
                    : `${activeView.label.toLowerCase()}-weighted bounded`
              } score (${
                selectedView === "us" ? "United States" : "United Kingdom"
              })`}
        </p>
        <div
          role="row"
          className="hidden gap-3 px-4 text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium md:grid md:grid-cols-12"
        >
          <div role="columnheader" className="col-span-1">
            #
          </div>
          <div role="columnheader" className="col-span-5">
            Model
          </div>
          <div
            role="columnheader"
            className="col-span-2 text-right"
            title={releaseHelp}
          >
            Released
          </div>
          <div
            role="columnheader"
            className="col-span-2 text-right"
            title={costHelp}
          >
            Cost / household (USD)
          </div>
          <div role="columnheader" className="col-span-2 text-right">
            {scoringMode === "exact"
              ? "Exact"
              : scoringMode === "within1pct"
                ? "Within 1%"
                : "Score"}
          </div>
        </div>

        {noWeightedOutputs ? (
          <div
            role="status"
            className="card px-4 py-5 text-sm text-text-secondary"
          >
            <p className="font-medium text-text">
              No weighted outputs match this filter.
            </p>
            <p className="mt-1">
              The selected programs and reference cases have zero scoring
              weight, so PolicyBench does not rank models for this slice.
            </p>
          </div>
        ) : (
          noTools.map((m, i) => (
            <div
              key={m.model}
              role="row"
              aria-label={`Rank ${i + 1}, ${MODEL_LABELS[m.model] || m.model}, score ${m.score.toFixed(1)}%`}
              className="card card-hover px-4 py-4 animate-fade-up"
              style={{ animationDelay: `${240 + i * 80}ms` }}
            >
              <div className="md:hidden">
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2.5">
                      <span className="text-text-muted font-[family-name:var(--font-mono)] text-sm">
                        {i + 1}
                      </span>
                      <ProviderMark
                        provider={getProviderForModel(m.model)}
                        size={14}
                        className="flex-shrink-0"
                      />
                      <Link
                        href={modelPageHref(
                          m.model,
                          versionId,
                          liveVersionId,
                        )}
                        className="truncate text-sm font-medium text-text hover:text-primary-strong"
                        title={MODEL_PROVENANCE_NOTES[m.model]}
                      >
                        {MODEL_LABELS[m.model] || m.model}
                      </Link>
                      {showSensitivity && servingSensitivityFor(m.model) ? (
                        <ServingSensitivityChip
                          modelLabel={MODEL_LABELS[m.model] || m.model}
                          boardExact={unfilteredExact(m.model)}
                          sensitivity={servingSensitivityFor(m.model)!}
                          wouldRank={wouldRank(
                            servingSensitivityFor(m.model)!.autoExact,
                            baseNoTools,
                          )}
                        />
                      ) : null}
                    </div>
                    <div className="mt-1.5 pl-[26px] font-[family-name:var(--font-mono)] text-[11px] text-text-muted">
                      {mobileFacts(
                        m,
                        showSensitivity ? effortLabel(m.model) : undefined,
                      )}
                    </div>
                  </div>

                  <Badge
                    variant={accColor(m.score)}
                    title={`${m.score.toFixed(2)}%`}
                  >
                    {m.score.toFixed(1)}%
                  </Badge>
                </div>
              </div>

              <div className="hidden items-center gap-3 md:grid md:grid-cols-12">
                <div className="col-span-1">
                  <span className="text-text-muted font-[family-name:var(--font-mono)] text-sm">
                    {i + 1}
                  </span>
                </div>

                <div className="col-span-5 flex min-w-0 items-center gap-2.5">
                  <ProviderMark
                    provider={getProviderForModel(m.model)}
                    size={14}
                    className="flex-shrink-0"
                  />
                  <Link
                    href={modelPageHref(m.model, versionId, liveVersionId)}
                    className="truncate text-text font-medium text-sm hover:text-primary-strong"
                    title={MODEL_PROVENANCE_NOTES[m.model]}
                  >
                    {MODEL_LABELS[m.model] || m.model}
                  </Link>
                  {showSensitivity && servingSensitivityFor(m.model) ? (
                    <ServingSensitivityChip
                      modelLabel={MODEL_LABELS[m.model] || m.model}
                      boardExact={unfilteredExact(m.model)}
                      sensitivity={servingSensitivityFor(m.model)!}
                      wouldRank={wouldRank(
                        servingSensitivityFor(m.model)!.autoExact,
                        baseNoTools,
                      )}
                    />
                  ) : null}
                  {showSensitivity && effortLabel(m.model) ? (
                    <span
                      className="shrink-0 text-[11px] text-text-muted"
                      title={EFFORT_HELP}
                    >
                      {effortLabel(m.model)}
                    </span>
                  ) : null}
                </div>

                <div className="col-span-2 text-right font-[family-name:var(--font-mono)] text-sm text-text-muted">
                  {MODEL_RELEASE_DATES[m.model] ?? "—"}
                </div>

                <div className="col-span-2 text-right font-[family-name:var(--font-mono)] text-sm text-text-secondary">
                  <DesktopCost stat={m} />
                </div>

                <div className="col-span-2 text-right">
                  <Badge
                    variant={accColor(m.score)}
                    title={`${m.score.toFixed(2)}%`}
                  >
                    {m.score.toFixed(1)}%
                  </Badge>
                </div>
              </div>
            </div>
          ))
        )}
        {baseline?.score !== undefined && !noWeightedOutputs && (
          <div
            role="row"
            title={zeroBaselineExplanation}
            className="flex items-center justify-between gap-3 border-t border-dashed border-border px-4 py-4 md:grid md:grid-cols-12"
          >
            <div
              role="rowheader"
              className="min-w-0 md:col-span-9 md:col-start-2"
            >
              <div className="text-sm font-medium text-text">
                Always answers zero
              </div>
              <div className="mt-1 text-xs text-text-secondary">
                {`Reference line, not a model: ${currencySymbol}0 or not eligible for every output`}
              </div>
              <span className="sr-only">{zeroBaselineExplanation}</span>
            </div>
            <div role="cell" className="shrink-0 text-right md:col-span-2">
              <Badge
                variant={accColor(baseline.score)}
                title={`${baseline.score.toFixed(2)}%`}
              >
                {baseline.score.toFixed(1)}%
              </Badge>
            </div>
          </div>
        )}
      </div>
      <p className="mt-4 px-4 text-xs leading-relaxed text-text-muted">
        {releaseHelp} {costHelp}
      </p>

      <details
        className="mt-8 group rounded-2xl border border-border bg-card/40 animate-fade-up"
        style={{ animationDelay: "320ms" }}
      >
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-xs text-text-secondary hover:text-text">
          <span className="flex min-w-0 items-center gap-2">
            <svg
              aria-hidden
              viewBox="0 0 12 12"
              width="10"
              height="10"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              className="shrink-0 transition-transform group-open:rotate-90"
            >
              <polyline points="4 2 8 6 4 10" />
            </svg>
            <span className="shrink-0 text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted">
              Options
            </span>
            <span className="truncate text-text-muted">{optionsSummary}</span>
          </span>
        </summary>

        <div className="space-y-4 border-t border-border-subtle px-4 py-4">
          {programOptions.length > 0 && (
            <div>
              <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted">
                Programs
              </div>
              <div className="mt-2">
                <ProgramFilterPanel
                  options={programOptions}
                  activeProgramIds={activeProgramIds}
                  description="Filter restricts model scoring and the program breakdown table to the selected outputs. The scenario explorer remains unfiltered so each household's full prompt stays visible. Weights rescale to 100% over the active set."
                  onReset={onResetPrograms}
                  onToggle={onToggleProgram}
                  onSelectOnly={onSelectOnlyProgram}
                />
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <span
              id="leaderboard-scoring-label"
              className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted"
            >
              Scoring
            </span>
            <div
              role="group"
              aria-labelledby="leaderboard-scoring-label"
              className="inline-flex flex-wrap items-center gap-1 rounded-full border border-border bg-card p-1"
            >
              {(
                [
                  ["exact", "Exact", scoringHelp("exact", currencySymbol, severalAccepted)],
                  [
                    "within1pct",
                    "Within 1%",
                    scoringHelp("within1pct", currencySymbol, severalAccepted),
                  ],
                  [
                    "continuous",
                    "Continuous",
                    continuousHelp(severalAccepted),
                  ],
                ] as const
              ).map(([id, label, description]) => {
                const isActive = scoringMode === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setScoringMode(id)}
                    aria-pressed={isActive}
                    title={description}
                    className={`rounded-full px-3 py-1.5 text-[11px] font-medium transition-colors ${
                      isActive
                        ? "bg-primary-strong text-white"
                        : "text-text-secondary hover:text-text"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
            <span className="text-[11px] text-text-muted">
              {scoringHelp(scoringMode, currencySymbol, severalAccepted)}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span
              id="leaderboard-refcases-label"
              className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted"
            >
              Reference cases
            </span>
            <div
              role="group"
              aria-labelledby="leaderboard-refcases-label"
              className="inline-flex flex-wrap items-center gap-1 rounded-full border border-border bg-card p-1"
            >
              {(
                [
                  [
                    "all",
                    "All",
                    "Every (model, scenario, variable) cell in the benchmark slice.",
                  ],
                  [
                    "positives",
                    "Positives only",
                    severalAccepted
                      ? `Restrict to outputs whose reference is nonzero. Most references are zero. ${REFERENCE_FILTER_RULE}`
                      : "Restrict to cases where the PolicyEngine reference is nonzero (the household receives the benefit or owes the tax). Most references are zero, so this filter keeps only the amounts a model has to compute.",
                  ],
                  [
                    "zeros",
                    "Zeros only",
                    severalAccepted
                      ? `Restrict to outputs whose reference is zero. ${REFERENCE_FILTER_RULE}`
                      : "Restrict to cases where the PolicyEngine reference is zero (no benefit, no tax). Measures eligibility hedging — does the model correctly say zero when it should?",
                  ],
                ] as const
              ).map(([id, label, description]) => {
                const isActive = referenceFilter === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setReferenceFilter(id)}
                    aria-pressed={isActive}
                    title={description}
                    className={`rounded-full px-3 py-1.5 text-[11px] font-medium transition-colors ${
                      isActive
                        ? "bg-primary-strong text-white"
                        : "text-text-secondary hover:text-text"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
            <span className="text-[11px] text-text-muted">
              {referenceFilter === "all"
                ? "All reference cells."
                : referenceFilter === "positives"
                  ? "Only cases where the reference is nonzero."
                  : "Only cases where the reference is zero."}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <span
              id="leaderboard-view-label"
              className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted"
            >
              Weighting
            </span>
            <div
              role="group"
              aria-labelledby="leaderboard-view-label"
              className="inline-flex flex-wrap items-center gap-1 rounded-full border border-border bg-card p-1"
            >
              {SENSITIVITY_VIEWS.map((view) => {
                const isActive = sensitivityView === view.id;
                const supported =
                  view.id === "household" ||
                  viewSupportsSelected(dashboard, view.id, selectedView);
                const disabled = !supported;
                const disabledTitleSuffix = " (not available on this slice)";
                return (
                  <button
                    key={view.id}
                    type="button"
                    aria-disabled={disabled || undefined}
                    onClick={(event) => {
                      if (disabled) {
                        event.preventDefault();
                        return;
                      }
                      setSensitivityView(view.id);
                    }}
                    aria-pressed={disabled ? undefined : isActive}
                    className={`rounded-full px-3 py-1.5 text-[11px] font-medium transition-colors ${
                      isActive && !disabled
                        ? "bg-primary-strong text-white"
                        : disabled
                          ? "cursor-not-allowed text-text-muted line-through"
                          : "text-text-secondary hover:text-text"
                    }`}
                    title={
                      disabled
                        ? `${view.description}${disabledTitleSuffix}`
                        : view.description
                    }
                  >
                    {view.label}
                  </button>
                );
              })}
            </div>
            <span className="text-[11px] text-text-muted">
              {activeView.description}
            </span>
          </div>
          {sensitivityUnsupportedForView && (
            <p className="text-[11px] text-text-muted">
              The &ldquo;
              {SENSITIVITY_VIEWS.find((v) => v.id === sensitivityView)?.label ??
                sensitivityView}
              &rdquo; view is not available on this slice; the leaderboard falls
              back to the Household view.
            </p>
          )}
        </div>
      </details>
      {baseline && baseline.total > 0 && (
        <p className="mt-2 px-4 text-xs text-text-secondary">
          {`${baseline.nonzero.toLocaleString("en-US")} of ${baseline.total.toLocaleString("en-US")} scored outputs in this view have a nonzero reference.`}
        </p>
      )}

      {weights && weightedVariables.length > 0 && weightsCountry && (
        <details
          className="mt-4 group rounded-2xl border border-border bg-card/40 animate-fade-up"
          style={{ animationDelay: "340ms" }}
        >
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-xs text-text-secondary hover:text-text">
            <span className="flex items-center gap-2">
              <svg
                aria-hidden
                viewBox="0 0 12 12"
                width="10"
                height="10"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="transition-transform group-open:rotate-90"
              >
                <polyline points="4 2 8 6 4 10" />
              </svg>
              <span className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted">
                Per-variable weights
              </span>
              <span className="text-text-muted">
                {weightedVariables.length} variables, sorted by{" "}
                {activeView.label}
              </span>
            </span>
          </summary>
          <div className="overflow-x-auto border-t border-border-subtle">
            <table className="min-w-full text-sm">
              <thead className="bg-bg/40">
                <tr>
                  <th
                    scope="col"
                    className="px-4 py-2 text-left text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted"
                  >
                    Variable
                  </th>
                  {(["household", "aggregate", "equal"] as const).map((key) => (
                    <th
                      key={key}
                      scope="col"
                      className={`px-4 py-2 text-right text-[10px] font-medium uppercase tracking-[0.14em] ${
                        effectiveView === key
                          ? "text-primary-strong"
                          : "text-text-muted"
                      }`}
                    >
                      {key === "household"
                        ? "Household"
                        : key === "aggregate"
                          ? "Aggregate"
                          : "Equal"}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {weightedVariables.map((variable) => (
                  <tr key={variable} className="border-t border-border-subtle">
                    <td className="px-4 py-2 text-text-secondary">
                      {getVariableLabel(variable, weightsCountry)}
                    </td>
                    {(["household", "aggregate", "equal"] as const).map(
                      (key) => {
                        const w = weights[key]?.[variable] ?? 0;
                        return (
                          <td
                            key={key}
                            className={`px-4 py-2 text-right font-[family-name:var(--font-mono)] ${
                              effectiveView === key
                                ? "text-text"
                                : "text-text-secondary"
                            }`}
                          >
                            {(w * 100).toFixed(2)}%
                          </td>
                        );
                      },
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}
