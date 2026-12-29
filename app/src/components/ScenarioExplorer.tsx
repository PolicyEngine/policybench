import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  getVariableLabel,
  isBinaryVariable,
  type BenchData,
  type CountryCode,
  type ReferenceExclusion,
  type ReferenceReadings,
  type ScenarioPrediction,
} from "../types";
import {
  formatCurrency,
  formatDifference,
  markedAmounts,
  nearby,
  rowAmounts,
  sameAmount,
  unmarkedAmounts,
} from "../format";
import {
  MODEL_LABELS,
  PROVIDER_LABELS,
  frontierModelsFor,
  shortModelLabel,
  getProviderForModel,
  orderModels,
  type ProviderKey,
} from "../modelMeta";
import { readingsForOutput, scoredValue } from "../lib/acceptedReadings";
import { withinOneUnit } from "../lib/canonicalScore";
import { binaryFlag } from "../lib/scoring";
import {
  describeExcludedAuditNote,
  describeExclusionReason,
  findReferenceExclusion,
  isExcludedOutput,
  predictionStatus,
} from "../lib/predictionStatus";
import { modelPageHref } from "../lib/boardScope";
import { mergeScenarioExplanations } from "../lib/explanations";
import {
  explanationSource,
  findReferenceOrigin,
  type ReferenceOrigin,
} from "../lib/referenceCorrections";
import {
  JUDGE_NOTE_ERRATA_URL,
  type NoteCorrection,
} from "../lib/judgeNoteErrata";
import { REWRITTEN_EXPLANATIONS_URL } from "../lib/rewrittenExplanations";
import {
  JUDGE_TEXT_ERRATA,
  JUDGE_TEXT_ERRATA_URL,
  auditJudgeNames,
  isJudgeWrittenNote,
  judgeTextErrataForCell,
  rowErrata,
  saysOutputIsExcluded,
  type JudgeTextErratum,
} from "../lib/judgeTextErrata";
import {
  useExplanations,
  type ExplanationsStatus,
} from "../lib/useExplanations";
import frozenServingConfig from "../model-serving-config.json";
import AcceptedAnswersNote from "./AcceptedAnswersNote";
import ExclusionNote from "./ExclusionNote";
import JudgeNoteCorrections from "./JudgeNoteCorrections";
import JudgeTextCorrections from "./JudgeTextCorrections";
import ProviderMark from "./ProviderMark";
import RequestShapeNotice from "./RequestShapeNotice";

type ServingConfiguration = {
  models: Record<string, { request_shape: string }>;
};

const servingModels = (frozenServingConfig as ServingConfiguration).models;

const ANSWER_STATUS = {
  correct: { label: "Correct", color: "text-success-text" },
  off: { label: "Off", color: "text-danger-text" },
  excluded: { label: "Excluded", color: "text-text-secondary" },
  unparsed: { label: "Unparsed", color: "text-text-secondary" },
  absent: { label: "No data", color: "text-text-muted" },
};

const UNKNOWN_EXCLUSION = "Excluded from scoring. No reason was provided.";

const SEVERAL_ANSWERS_TITLE =
  "This question has more than one right answer. Select a model's answer to see them all.";

function formatBoolean(value: 0 | 1 | null): string {
  if (value === null) return "Invalid";
  return value === 1 ? "Yes" : "No";
}

const FAILURE_SOURCE_LABELS: Record<string, string> = {
  llm_error: "LLM",
  prompt_ambiguity: "Prompt ambiguity",
  reference_engine_defect: "Reference defect",
  reference_later_law: "Later law",
};

function formatFailureLabel(value?: string): string | null {
  if (!value) return null;
  return FAILURE_SOURCE_LABELS[value] ?? value.replaceAll("_", " ");
}

function describeError(
  pred: ScenarioPrediction,
  truth: number,
  isBinary: boolean,
  currencySymbol: "$" | "£",
  shownTruth: string,
): string {
  if (pred.prediction === null) return "no parseable prediction";
  if (isBinary) {
    const predictionFlag = binaryFlag(pred.prediction);
    const truthFlag = binaryFlag(truth);
    return predictionFlag !== null &&
      truthFlag !== null &&
      predictionFlag === truthFlag
      ? "matched"
      : `predicted "${formatBoolean(predictionFlag)}" instead of "${formatBoolean(truthFlag)}"`;
  }
  const error = pred.prediction - truth;
  const sign = error > 0 ? "over" : "under";
  const cents =
    !withinOneUnit(truth, pred.prediction) && nearby(truth, pred.prediction);
  const apart = formatDifference(truth, pred.prediction, currencySymbol, cents);
  // A wrong answer never reads as $1 off.
  const distance =
    cents && apart === formatCurrency(1, currencySymbol, true)
      ? `just over ${currencySymbol}1`
      : apart;
  if (sameAmount(truth, 0)) {
    const basis =
      pred.acceptedValue === undefined ? "a reference" : "an accepted answer";
    return `${distance} ${sign} ${basis} of ${shownTruth}`;
  }
  const pct = Math.round((Math.abs(error) / Math.abs(truth)) * 100);
  return `${distance} ${sign} (${pct}% off)`;
}

function pickRandomScenario(
  scenarioIds: string[],
  exclude?: string | null,
): string | null {
  if (scenarioIds.length === 0) return null;
  if (scenarioIds.length === 1) return scenarioIds[0];

  const candidates = exclude
    ? scenarioIds.filter((scenarioId) => scenarioId !== exclude)
    : scenarioIds;

  if (candidates.length === 0) return scenarioIds[0];

  return candidates[Math.floor(Math.random() * candidates.length)];
}

export default function ScenarioExplorer({
  data,
  versionId,
  liveVersionId,
}: {
  data: BenchData;
  versionId: string;
  liveVersionId: string;
}) {
  const country = data.country;
  const [promptFormat, setPromptFormat] = useState<"tool" | "json">("tool");

  const scenarioIds = useMemo(
    () => Object.keys(data.scenarios).sort(),
    [data],
  );

  const [selectedScenario, setSelectedScenario] = useState<string | null>(null);

  const resolvedScenarioId =
    selectedScenario && data.scenarios[selectedScenario]
      ? selectedScenario
      : scenarioIds[0] ?? null;

  /**
   * Mirror explorer state into ?scenario= and ?cell=variable~model so any
   * household or prediction cell is linkable (model pages link straight to
   * their hardest cases). Uses replaceState — no history spam, no scrolling.
   */
  const syncExplorerUrl = (updates: {
    scenario?: string;
    cell?: string | null;
  }) => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (updates.scenario !== undefined) {
      url.searchParams.set("scenario", updates.scenario);
      url.searchParams.delete("cell");
    }
    if (updates.cell !== undefined) {
      if (updates.cell === null) url.searchParams.delete("cell");
      else url.searchParams.set("cell", updates.cell);
    }
    window.history.replaceState(null, "", url);
  };
  const scenario = resolvedScenarioId ? data.scenarios[resolvedScenarioId] : null;

  // Explanation and audit text lives in a per-country sidecar fetched lazily
  // once the explorer approaches the viewport; numeric predictions are in the
  // bundle. See lib/explanations.ts.
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [explanationsEnabled, setExplanationsEnabled] = useState(false);

  useEffect(() => {
    if (explanationsEnabled) return;
    const node = rootRef.current;
    if (!node) return;
    if (typeof IntersectionObserver === "undefined") {
      const fallback = window.setTimeout(
        () => setExplanationsEnabled(true),
        0,
      );
      return () => window.clearTimeout(fallback);
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setExplanationsEnabled(true);
        }
      },
      { rootMargin: "1200px 0px" },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [explanationsEnabled]);

  const {
    status: explanationsStatus,
    explanations,
    retry: retryExplanations,
  } = useExplanations(country, explanationsEnabled, versionId);

  const predictions = useMemo(() => {
    if (!resolvedScenarioId) return {};
    const base = data.scenarioPredictions[resolvedScenarioId] ?? {};
    return mergeScenarioExplanations(
      base,
      explanations?.scenarios[resolvedScenarioId],
    );
  }, [data, explanations, resolvedScenarioId]);

  // Scenarios always show every benchmark output for the active household.
  // The leaderboard's Options panel filters the *rankings* by program, but
  // the scenario explorer is the place to inspect any cell — so the filter
  // doesn't propagate here.
  const variables = useMemo(
    () => Object.keys(predictions).sort(),
    [predictions],
  );
  const filteredPredictions = predictions;

  // Frontier-only narrows to one flagship per provider; provider chips
  // multi-select. The scenario explorer table is wide (one column per model),
  // so these filters live here rather than on the leaderboard.
  const [frontierOnly, setFrontierOnly] = useState(true);
  const [providerFilter, setProviderFilter] = useState<Set<ProviderKey>>(
    () => new Set(),
  );

  const allModels = useMemo(() => {
    const unique = new Set<string>();
    for (const varData of Object.values(filteredPredictions)) {
      for (const m of Object.keys(varData)) unique.add(m);
    }
    return orderModels(unique);
  }, [filteredPredictions]);

  const frontierModels = useMemo(
    () => frontierModelsFor(allModels),
    [allModels],
  );
  const frontierModelSet = useMemo(
    () => new Set(frontierModels),
    [frontierModels],
  );

  const providerOptions = useMemo(() => {
    const available = new Set(
      allModels
        .map((model) => getProviderForModel(model))
        .filter((provider): provider is ProviderKey => provider !== null),
    );
    return (Object.keys(PROVIDER_LABELS) as ProviderKey[]).filter(
      (provider) => available.has(provider) || providerFilter.has(provider),
    );
  }, [allModels, providerFilter]);

  const models = useMemo(() => {
    return allModels.filter((m) => {
      if (frontierOnly && !frontierModelSet.has(m)) return false;
      if (providerFilter.size > 0) {
        const provider = getProviderForModel(m);
        if (!provider || !providerFilter.has(provider)) return false;
      }
      return true;
    });
  }, [allModels, frontierModelSet, frontierOnly, providerFilter]);

  // The detail modal opens on click. Selection is scoped to the current
  // scenario so switching households doesn't carry the old cell over.
  const [manualSelection, setManualSelection] = useState<{
    scenarioId: string;
    cell: { variable: string; model: string };
  } | null>(null);

  const selectedCell =
    manualSelection &&
    manualSelection.scenarioId === resolvedScenarioId &&
    variables.includes(manualSelection.cell.variable)
      ? manualSelection.cell
      : null;

  // The release's exclusion record for the selected output, if any, so the
  // detail panel can show the alternative reading and its reference.
  const selectedExclusion = selectedCell
    ? findReferenceExclusion(
        data.referenceExclusions,
        resolvedScenarioId,
        selectedCell.variable,
      )
    : undefined;
  // Where the selected output's reference comes from, if not from PolicyEngine's run.
  const selectedOrigin = selectedCell
    ? findReferenceOrigin(data, resolvedScenarioId, selectedCell.variable)
    : undefined;
  // The household's accepted readings, where one of them moves this output.
  const selectedReadings = selectedCell
    ? readingsForOutput(
        data.referenceReadings,
        resolvedScenarioId,
        selectedCell.variable,
      )
    : undefined;
  const selectedPick =
    selectedCell && resolvedScenarioId
      ? data.readingPicks?.[selectedCell.model]?.[resolvedScenarioId]
      : undefined;
  // PolicyBench's corrections to the judge's texts for the selected output.
  const selectedErrata = selectedCell
    ? judgeTextErrataForCell(
        resolvedScenarioId,
        selectedCell.variable,
        versionId,
        liveVersionId,
      )
    : [];
  // Whether the reference explanation was written after the release.
  const selectedRewritten = selectedCell
    ? explanations?.scenarios[resolvedScenarioId]?.[selectedCell.variable]
        ?.rewritten
    : undefined;
  // Corrections to this model's note that turned up after the release.
  const selectedNoteErrata = selectedCell
    ? explanations?.scenarios[resolvedScenarioId]?.[selectedCell.variable]
        ?.noteErrata?.[selectedCell.model]
    : undefined;

  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const householdDialogRef = useRef<HTMLDialogElement | null>(null);
  const [householdModalOpen, setHouseholdModalOpen] = useState(false);

  // Drive the native <dialog> imperatively. showModal() gives us focus
  // trapping, an inert background, ESC-to-close, and the ::backdrop
  // pseudo-element for free; we just need to mirror our React state.
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (selectedCell) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [selectedCell]);

  useEffect(() => {
    const dialog = householdDialogRef.current;
    if (!dialog) return;
    if (householdModalOpen) {
      if (!dialog.open) dialog.showModal();
    } else if (dialog.open) {
      dialog.close();
    }
  }, [householdModalOpen]);

  // The household-facts modal is reactive to the active scenario via its
  // factsText prop, so picking a different household from the dropdown
  // updates the modal in place rather than needing an explicit reset.

  // Apply ?scenario= / ?cell= deep links once on mount. Post-mount (via a
  // zero-delay timer, matching the repo's effect-setState convention) so the
  // server-rendered default household hydrates cleanly first.
  useEffect(() => {
    const apply = () => {
      const params = new URLSearchParams(window.location.search);
      const scenarioParam = params.get("scenario");
      if (!scenarioParam || !data.scenarios[scenarioParam]) return;
      setSelectedScenario(scenarioParam);
      const cellParam = params.get("cell");
      if (!cellParam) return;
      const separator = cellParam.indexOf("~");
      if (separator <= 0) return;
      const variable = cellParam.slice(0, separator);
      const model = cellParam.slice(separator + 1);
      if (!data.scenarioPredictions[scenarioParam]?.[variable]) return;
      setManualSelection({
        scenarioId: scenarioParam,
        cell: { variable, model },
      });
      // The dialog opens over an inert background, so the viewport-gated
      // explanation fetch would never trigger — start it now.
      setExplanationsEnabled(true);
      // The linked model may be hidden behind the frontier-only default.
      if (!frontierModelSet.has(model)) setFrontierOnly(false);
    };
    const timer = window.setTimeout(apply, 0);
    return () => window.clearTimeout(timer);
    // Run once per country remount; the URL is only read at entry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const closeModal = () => {
    setManualSelection(null);
    syncExplorerUrl({ cell: null });
  };
  const closeHouseholdModal = () => setHouseholdModalOpen(false);

  const setSelectedCell = (cell: { variable: string; model: string }) => {
    if (!resolvedScenarioId) return;
    setManualSelection({ scenarioId: resolvedScenarioId, cell });
    setExplanationsEnabled(true);
    syncExplorerUrl({
      scenario: resolvedScenarioId,
      cell: `${cell.variable}~${cell.model}`,
    });
  };

  if (!scenario || !resolvedScenarioId) return null;

  const activePrompt = scenario.prompt;
  const geographyLabel = country === "uk" ? "Region" : "State";
  const hasFilingStatus = !!scenario.filingStatus;
  const currencySymbol = country === "uk" ? "£" : "$";

  // The prompt always opens with "Household:" and ends the facts section
  // before "Provide the following". Pull that block so the household-facts
  // modal can show ages, individual incomes, assets, etc. without surfacing
  // the prompt scaffolding.
  const householdFactsText = (() => {
    const promptText = activePrompt?.tool ?? activePrompt?.json ?? "";
    const match = promptText.match(
      /Household:[\s\S]*?(?=\n\nProvide the following|\nProvide the following|$)/,
    );
    return match ? match[0].trim() : promptText.trim();
  })();
  const hasHouseholdFacts = householdFactsText.length > 0;
  const explanationRows = Object.values(filteredPredictions).reduce(
    (sum, modelMap) =>
      sum +
      Object.values(modelMap).filter((entry) => !!entry.explanation).length,
    0,
  );
  const annotationRows = Object.values(filteredPredictions).reduce(
    (sum, modelMap) =>
      sum +
      Object.values(modelMap).filter((entry) => !!entry.annotation).length,
    0,
  );
  const failureSources = Object.values(filteredPredictions).reduce<
    Record<string, number>
  >(
    (counts, modelMap) => {
      for (const entry of Object.values(modelMap)) {
        if (!entry.failureSource) continue;
        counts[entry.failureSource] = (counts[entry.failureSource] ?? 0) + 1;
      }
      return counts;
    },
    {},
  );
  const caseAnnotationRows = Object.values(filteredPredictions).reduce(
    (sum, modelMap) =>
      sum +
      Object.values(modelMap).filter((entry) => !!entry.caseAnnotation).length,
    0,
  );
  const totalPredictionRows = Object.values(filteredPredictions).reduce(
    (sum, modelMap) => sum + Object.keys(modelMap).length,
    0,
  );

  const handleShuffle = () => {
    const nextScenario = pickRandomScenario(scenarioIds, resolvedScenarioId);
    if (nextScenario) {
      setSelectedScenario(nextScenario);
      syncExplorerUrl({ scenario: nextScenario });
    }
  };

  return (
    <div ref={rootRef}>
      <div className="eyebrow mb-3 animate-fade-up">Deep dive</div>
      <h2
        className="font-[family-name:var(--font-display)] text-4xl md:text-5xl text-text tracking-tight animate-fade-up"
        style={{ animationDelay: "80ms" }}
      >
        Scenario explorer
      </h2>
      <p
        className="text-text-secondary mt-3 max-w-2xl leading-relaxed animate-fade-up"
        style={{ animationDelay: "160ms" }}
      >
        Inspect benchmark households, reference outputs, model answers, and the
        canonical whole-scenario prompt.
      </p>

      <div className="mt-8 flex flex-wrap items-end gap-4">
        <div className="min-w-0 flex-1">
          <label
            htmlFor="scenario-select"
            className="block text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium mb-1.5"
          >
            Household
          </label>
          <div className="flex items-center gap-2">
            <select
              id="scenario-select"
              value={resolvedScenarioId}
              onChange={(e) => {
                setSelectedScenario(e.target.value);
                syncExplorerUrl({ scenario: e.target.value });
              }}
              className="min-w-0 flex-1 bg-surface border border-border text-text text-sm rounded-lg px-3 py-2 focus:border-primary-strong/60 font-[family-name:var(--font-mono)]"
            >
              {scenarioIds.map((id) => {
                const s = data.scenarios[id];
                return (
                  <option key={id} value={id}>
                    {id.replace("scenario_", "#")} &mdash; {s.state}
                    {s.filingStatus ? `, ${s.filingStatus}` : ""},{" "}
                    {formatCurrency(Number(s.totalIncome), currencySymbol)}
                  </option>
                );
              })}
            </select>
            <button
              type="button"
              onClick={handleShuffle}
              disabled={scenarioIds.length < 2}
              aria-label="Shuffle household"
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-border bg-surface text-text-secondary transition-colors hover:border-primary-strong/50 hover:text-text disabled:cursor-not-allowed disabled:opacity-50"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 24 24"
                className="h-4 w-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M16 3h5v5" />
                <path d="M4 20 21 3" />
                <path d="M21 16v5h-5" />
                <path d="M15 15 21 21" />
                <path d="M4 4 9 9" />
              </svg>
            </button>
          </div>
        </div>
      </div>

      <button
        type="button"
        onClick={() => hasHouseholdFacts && setHouseholdModalOpen(true)}
        disabled={!hasHouseholdFacts}
        className="card px-5 py-4 mt-6 w-full text-left animate-fade-up transition-colors hover:border-primary-strong/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-strong/40 disabled:cursor-default disabled:hover:border-border"
        style={{ animationDelay: "240ms" }}
        aria-label={
          hasHouseholdFacts
            ? "View full household facts"
            : "Household summary"
        }
      >
        <div
          className={`grid grid-cols-2 gap-4 ${
            hasFilingStatus ? "md:grid-cols-5" : "md:grid-cols-4"
          }`}
        >
          {[
            [geographyLabel, scenario.state],
            ...(hasFilingStatus
              ? [["Filing status", scenario.filingStatus as string]]
              : []),
            ["Adults", String(scenario.numAdults)],
            ["Children", String(scenario.numChildren)],
            [
              "Income",
              formatCurrency(scenario.totalIncome as number, currencySymbol),
            ],
          ].map(([label, value]) => (
            <div key={label}>
              <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
                {label}
              </div>
              <div className="text-text font-[family-name:var(--font-mono)] text-sm mt-0.5">
                {value}
              </div>
            </div>
          ))}
        </div>
        {hasHouseholdFacts && (
          <div className="mt-3 flex items-center gap-2 text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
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
            >
              <polyline points="4 2 8 6 4 10" />
            </svg>
            <span>View full household facts</span>
          </div>
        )}
      </button>

      <div
        className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-3 animate-fade-up"
        style={{ animationDelay: "300ms" }}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span
            id="scenarios-filter-label"
            className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted"
          >
            Show
          </span>
          <button
            type="button"
            onClick={() => setFrontierOnly((v) => !v)}
            aria-pressed={frontierOnly}
            className={`rounded-full border px-3 py-1 text-[11px] font-medium transition-colors ${
              frontierOnly
                ? "border-primary-strong bg-primary-strong text-white"
                : "border-border bg-card text-text-secondary hover:text-text"
            }`}
            title={`Show only one frontier flagship per provider (${frontierModels.map((m) => MODEL_LABELS[m] ?? m).join(", ")})`}
          >
            Frontier only
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span
            id="scenarios-provider-label"
            className="text-[10px] font-medium uppercase tracking-[0.14em] text-text-muted"
          >
            Provider
          </span>
          <div
            role="group"
            aria-labelledby="scenarios-provider-label"
            className="inline-flex flex-wrap items-center gap-1"
          >
            {providerOptions.map((provider) => {
              const isActive = providerFilter.has(provider);
              return (
                <button
                  key={provider}
                  type="button"
                  onClick={() => {
                    setProviderFilter((prev) => {
                      const next = new Set(prev);
                      if (next.has(provider)) next.delete(provider);
                      else next.add(provider);
                      return next;
                    });
                  }}
                  aria-pressed={isActive}
                  className={`rounded-full border px-3 py-1 text-[11px] font-medium transition-colors ${
                    isActive
                      ? "border-primary-strong bg-primary-soft text-primary-strong"
                      : "border-border bg-card text-text-secondary hover:text-text"
                  }`}
                >
                  {PROVIDER_LABELS[provider]}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div
        className="relative mt-3 overflow-x-auto animate-fade-up"
        style={{ animationDelay: "320ms" }}
      >
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th className="sticky left-0 z-10 bg-bg text-left text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium pb-3 pl-3 pr-4 w-44 border-r border-border-subtle">
                Program
              </th>
              <th className="text-right text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium pb-3 px-3 w-24">
                Reference
              </th>
              {models.map((m) => (
                <th
                  key={m}
                  title={MODEL_LABELS[m] ?? m}
                  className="text-right text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium pb-3 px-3 w-28"
                >
                  <div className="flex items-center justify-end gap-1.5">
                    <ProviderMark
                      provider={getProviderForModel(m)}
                      size={12}
                      className="flex-shrink-0"
                    />
                    {shortModelLabel(MODEL_LABELS[m] ?? m)}
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {variables.map((v) => {
              const varData = predictions[v] || {};
              const truth = Object.values(varData)[0]?.groundTruth ?? 0;
              const isBinary = isBinaryVariable(v, country);
              // The reference, the answers and the amounts they are scored on, so
              // that each mark can be read off the row.
              const amounts = rowAmounts(
                models.flatMap((m): [number, number][] => {
                  const pred = varData[m];
                  return isBinary ||
                    !pred ||
                    pred.scored === false ||
                    !Number.isFinite(pred.prediction ?? NaN)
                    ? []
                    : [
                        [truth, pred.prediction!],
                        [scoredValue(pred), pred.prediction!],
                      ];
                }),
                withinOneUnit,
                currencySymbol,
              );
              const display = (value: number) =>
                isBinary ? formatBoolean(binaryFlag(value)) : amounts(value);
              const variableLabel = getVariableLabel(v, country);
              // Exclusion is a property of the output, not of one model's
              // answer: every row in an excluded output carries scored: false.
              const excludedOutput =
                Object.values(varData).find(isExcludedOutput);
              const exclusion = excludedOutput
                ? findReferenceExclusion(
                    data.referenceExclusions,
                    resolvedScenarioId,
                    v,
                  )
                : undefined;
              const reasonCode =
                exclusion?.reasonCode ?? excludedOutput?.excludedReason;
              const exclusionTitle = reasonCode
                ? `Excluded from scoring because ${describeExclusionReason(reasonCode)}.`
                : UNKNOWN_EXCLUSION;
              const severalAnswers = readingsForOutput(
                data.referenceReadings,
                resolvedScenarioId,
                v,
              );

              return (
                <tr key={v} className="border-t border-border-subtle">
                  <td className="sticky left-0 z-10 bg-bg py-2.5 pl-3 pr-4 text-sm text-text-secondary border-r border-border-subtle">
                    {variableLabel}
                    {excludedOutput ? (
                      <span
                        className="mt-0.5 block text-[10px] uppercase tracking-wider text-text-muted"
                        title={exclusionTitle}
                      >
                        Excluded from scoring
                      </span>
                    ) : severalAnswers ? (
                      <span
                        className="mt-0.5 block text-[10px] uppercase tracking-wider text-text-muted"
                        title={SEVERAL_ANSWERS_TITLE}
                      >
                        {isBinary
                          ? "Yes or no accepted"
                          : "Several answers accepted"}
                      </span>
                    ) : null}
                  </td>
                  <td className="py-2.5 px-3 text-right font-[family-name:var(--font-mono)] text-sm text-text align-top">
                    {/* Mirror the button padding (px-1.5 py-0.5) used in
                        model cells so the Reference numerals share the same
                        offset from the cell edge. */}
                    <span className="inline-block px-1.5 py-0.5">
                      {display(truth)}
                    </span>
                  </td>
                  {models.map((m) => {
                    const pred = varData[m];
                    const isSelected =
                      selectedCell?.variable === v &&
                      selectedCell?.model === m;
                    const status = pred
                      ? predictionStatus(pred, scoredValue(pred), isBinary)
                      : "absent";
                    const { label, color } = ANSWER_STATUS[status];
                    const displayPred =
                      !pred || pred.prediction === null
                        ? null
                        : display(pred.prediction);
                    // The mark compares the answer with this amount, so the cell
                    // names it where the row's reference reads otherwise.
                    const target =
                      pred && (status === "correct" || status === "off")
                        ? display(scoredValue(pred))
                        : display(truth);
                    const scoredOn =
                      target === display(truth) ? null : `scored on ${target}`;

                    return (
                      <td
                        key={m}
                        className="py-2.5 px-3 text-right text-sm align-top"
                      >
                        <button
                          type="button"
                          onClick={() =>
                            setSelectedCell({ variable: v, model: m })
                          }
                          aria-pressed={isSelected}
                          aria-label={[
                            MODEL_LABELS[m] ?? m,
                            variableLabel,
                            displayPred,
                            label,
                            scoredOn,
                          ]
                            .filter(Boolean)
                            .join(", ")}
                          title={
                            status === "excluded" ? exclusionTitle : undefined
                          }
                          className={`w-full rounded-md border px-2 py-1 text-right font-[family-name:var(--font-mono)] shadow-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-strong/40 ${
                            isSelected
                              ? "border-primary-strong/50 bg-primary-soft ring-1 ring-primary-strong/40"
                              : "border-border-subtle bg-card/60 hover:border-primary-strong/40 hover:bg-surface-soft"
                          } ${color} ${status === "excluded" ? "border-dashed" : ""}`}
                        >
                          {displayPred ?? "--"}
                          <span className="block text-[11px] font-medium">
                            {label}
                          </span>
                          {scoredOn ? (
                            <span className="block whitespace-nowrap font-sans text-[10px] text-text-secondary">
                              {scoredOn}
                            </span>
                          ) : null}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {totalPredictionRows > 0 && (
        <div
          className="card px-5 py-4 mt-6 animate-fade-up"
          style={{ animationDelay: "340ms" }}
        >
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            Explanation and audit coverage
          </div>
          {explanationsStatus === "ready" ? (
            <p className="mt-2 text-sm text-text-secondary leading-relaxed">
              {explanationRows} of {totalPredictionRows} model-output rows for
              this household include explanation text returned by the model.{" "}
              Audit notes appear on {annotationRows} of these rows and case
              notes on {caseAnnotationRows}.
            </p>
          ) : explanationsStatus === "error" ? (
            <p className="mt-2 text-sm text-text-secondary leading-relaxed">
              Couldn&apos;t load explanation text.{" "}
              <button
                type="button"
                onClick={retryExplanations}
                className="text-primary-strong underline underline-offset-2 hover:text-primary"
              >
                Retry
              </button>
            </p>
          ) : (
            <p className="mt-2 text-sm text-text-muted leading-relaxed">
              Loading explanation and audit text&hellip;
            </p>
          )}
          {Object.keys(failureSources).length > 0 && (
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(failureSources)
                .sort((a, b) => b[1] - a[1])
                .map(([source, count]) => (
                  <span
                    key={source}
                    className="rounded-full border border-border-subtle bg-surface px-2.5 py-1 text-[11px] text-text-secondary"
                  >
                    {formatFailureLabel(source)}: {count}
                  </span>
                ))}
            </div>
          )}
        </div>
      )}

      {activePrompt && (
        <details
          className="card px-5 py-4 mt-4 animate-fade-up group"
          style={{ animationDelay: "360ms" }}
        >
          <summary className="cursor-pointer list-none flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-start gap-2">
              <span
                aria-hidden
                className="mt-0.5 inline-block text-text-muted transition-transform group-open:rotate-90"
              >
                ▸
              </span>
              <div>
                <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
                  Canonical prompt
                </div>
                <div className="text-text text-sm mt-1">
                  Full household batch contract for all benchmark outputs
                </div>
              </div>
            </div>
            <div className="text-text-muted text-xs">
              Per-model request shape and structured-output transport; no
              external tool
            </div>
          </summary>

          <div className="mt-4">
            <p className="mb-3 text-xs text-text-muted leading-relaxed">
              The prompt shown below is the canonical whole-scenario prompt.
            </p>
            <div className="flex flex-wrap gap-2 mb-3">
              <button
                type="button"
                onClick={() => setPromptFormat("tool")}
                aria-pressed={promptFormat === "tool"}
                className={`rounded-full border px-3 py-1.5 text-xs transition-colors ${
                  promptFormat === "tool"
                    ? "border-primary bg-primary-soft text-primary"
                    : "border-border text-text-secondary hover:text-text"
                }`}
              >
                Structured schema
              </button>
              <button
                type="button"
                onClick={() => setPromptFormat("json")}
                aria-pressed={promptFormat === "json"}
                className={`rounded-full border px-3 py-1.5 text-xs transition-colors ${
                  promptFormat === "json"
                    ? "border-primary bg-primary-soft text-primary"
                    : "border-border text-text-secondary hover:text-text"
                }`}
              >
                JSON schema
              </button>
            </div>
            <pre className="bg-surface rounded-lg border border-border-subtle p-3 text-xs text-text-secondary whitespace-pre-wrap leading-relaxed overflow-x-auto">
              {promptFormat === "tool" ? activePrompt.tool : activePrompt.json}
            </pre>
          </div>
        </details>
      )}

      <DetailDialog
        ref={dialogRef}
        selectedCell={selectedCell}
        exclusion={selectedExclusion}
        origin={selectedOrigin}
        accepted={selectedReadings}
        pickedReadingId={selectedPick}
        errata={selectedErrata}
        noteErrata={selectedNoteErrata}
        notesRead={explanations?.notesRead}
        rewritten={selectedRewritten}
        predictions={filteredPredictions}
        country={country}
        currencySymbol={currencySymbol}
        explanationsStatus={explanationsStatus}
        versionId={versionId}
        liveVersionId={liveVersionId}
        onClose={closeModal}
      />

      <HouseholdDialog
        ref={householdDialogRef}
        scenarioLabel={resolvedScenarioId.replace("scenario_", "#")}
        factsText={householdFactsText}
        onClose={closeHouseholdModal}
      />
    </div>
  );
}

type HouseholdDialogProps = {
  scenarioLabel: string;
  factsText: string;
  onClose: () => void;
};

const HouseholdDialog = React.forwardRef<HTMLDialogElement, HouseholdDialogProps>(
  function HouseholdDialog({ scenarioLabel, factsText, onClose }, ref) {
    const handleBackdropClick = (
      event: React.MouseEvent<HTMLDialogElement>,
    ) => {
      if (event.target === event.currentTarget) onClose();
    };

    return (
      <dialog
        ref={ref}
        onClose={onClose}
        onClick={handleBackdropClick}
        aria-label="Full household facts"
        className="mx-auto my-auto w-[min(960px,calc(100vw-2rem))] max-h-[calc(100vh-3rem)] overflow-y-auto rounded-2xl border border-border bg-card p-0 text-text shadow-xl backdrop:bg-text/40 backdrop:backdrop-blur-sm"
      >
        <div className="relative px-5 py-5">
          <DialogCloseButton onClose={onClose} />
          <div className="pr-10">
            <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
              Household {scenarioLabel}
            </div>
            <div className="text-text text-base font-semibold mt-0.5">
              Full household facts
            </div>
            <p className="mt-2 text-xs text-text-muted leading-relaxed">
              The household facts from the canonical prompt, shown verbatim
              without summarization.
            </p>
          </div>
          {factsText ? (
            <pre className="mt-4 whitespace-pre-wrap rounded-lg border border-border-subtle bg-surface px-4 py-3 text-xs leading-relaxed text-text-secondary font-[family-name:var(--font-mono)]">
              {factsText}
            </pre>
          ) : (
            <p className="mt-4 text-sm text-text-muted italic">
              No prompt facts available for this household.
            </p>
          )}
        </div>
      </dialog>
    );
  },
);

type DetailDialogProps = {
  selectedCell: { variable: string; model: string } | null;
  exclusion?: ReferenceExclusion;
  /** Where this output's reference comes from, if not from PolicyEngine's own run. */
  origin?: ReferenceOrigin;
  /** The household's readings, if any of them moves this output. */
  accepted?: ReferenceReadings;
  /** The reading this model is scored under, unless the reference's own. */
  pickedReadingId?: string;
  errata?: JudgeTextErratum[];
  noteErrata?: NoteCorrection[];
  notesRead?: boolean;
  rewritten?: boolean;
  predictions: Record<string, Record<string, ScenarioPrediction>>;
  country: CountryCode;
  currencySymbol: "$" | "£";
  explanationsStatus: ExplanationsStatus;
  versionId: string;
  liveVersionId: string;
  onClose: () => void;
};

const DetailDialog = React.forwardRef<HTMLDialogElement, DetailDialogProps>(
  function DetailDialog(
    {
      selectedCell,
      exclusion,
      origin,
      accepted,
      pickedReadingId,
      errata,
      noteErrata,
      notesRead,
      rewritten,
      predictions,
      country,
      currencySymbol,
      explanationsStatus,
      versionId,
      liveVersionId,
      onClose,
    },
    ref,
  ) {
    // Backdrop click: native <dialog> reports the click target as the dialog
    // element itself when the user clicks the backdrop pseudo-element, so we
    // can dismiss without an explicit overlay element.
    const handleBackdropClick = (
      event: React.MouseEvent<HTMLDialogElement>,
    ) => {
      if (event.target === event.currentTarget) onClose();
    };

    return (
      <dialog
        ref={ref}
        onClose={onClose}
        onClick={handleBackdropClick}
        aria-label="Selected prediction detail"
        className="mx-auto my-auto w-[min(960px,calc(100vw-2rem))] max-h-[calc(100vh-3rem)] overflow-y-auto rounded-2xl border border-border bg-card p-0 text-text shadow-xl backdrop:bg-text/40 backdrop:backdrop-blur-sm"
      >
        {selectedCell ? (
          <DetailContent
            selectedCell={selectedCell}
            exclusion={exclusion}
            origin={origin}
            accepted={accepted}
            pickedReadingId={pickedReadingId}
            errata={errata}
            noteErrata={noteErrata}
            notesRead={notesRead}
            rewritten={rewritten}
            predictions={predictions}
            country={country}
            currencySymbol={currencySymbol}
            explanationsStatus={explanationsStatus}
            versionId={versionId}
            liveVersionId={liveVersionId}
            onClose={onClose}
          />
        ) : null}
      </dialog>
    );
  },
);

export type DetailContentProps = {
  selectedCell: { variable: string; model: string };
  exclusion?: ReferenceExclusion;
  /** Where this output's reference comes from, if not from PolicyEngine's own run. */
  origin?: ReferenceOrigin;
  /** The household's readings, if any of them moves this output. */
  accepted?: ReferenceReadings;
  /** The reading this model is scored under, unless the reference's own. */
  pickedReadingId?: string;
  /** The errata entries for this output (judgeTextErrataForCell). */
  errata?: JudgeTextErratum[];
  /** The later corrections to this model's note (lib/judgeNoteErrata). */
  noteErrata?: NoteCorrection[];
  /** Whether every note of this release was read again (lib/judgeNoteErrata). */
  notesRead?: boolean;
  /** Whether the reference explanation is a later one (lib/rewrittenExplanations). */
  rewritten?: boolean;
  predictions: Record<string, Record<string, ScenarioPrediction>>;
  country: CountryCode;
  currencySymbol: "$" | "£";
  explanationsStatus: ExplanationsStatus;
  versionId: string;
  liveVersionId: string;
  onClose: () => void;
};

/**
 * Body of the prediction detail dialog. Exported so tests can render one
 * selected cell without the surrounding explorer state.
 */
export function DetailContent({
  selectedCell,
  exclusion,
  origin,
  accepted,
  pickedReadingId,
  errata = [],
  noteErrata = [],
  notesRead = false,
  rewritten = false,
  predictions,
  country,
  currencySymbol,
  explanationsStatus,
  versionId,
  liveVersionId,
  onClose,
}: DetailContentProps) {
  const { variable, model } = selectedCell;
  const pred = predictions[variable]?.[model];
  if (!pred) {
    return (
      <div className="relative px-5 py-6">
        <DialogCloseButton onClose={onClose} />
        <p className="text-sm text-text-secondary">
          No data for {MODEL_LABELS[model] ?? model} on{" "}
          {getVariableLabel(variable, country)}.
        </p>
      </div>
    );
  }

  const isBinary = isBinaryVariable(variable, country);
  const truth = scoredValue(pred);
  const status = predictionStatus(pred, truth, isBinary);
  const { label, color } = ANSWER_STATUS[status];
  const excluded = status === "excluded";
  const reasonCode = exclusion?.reasonCode ?? pred.excludedReason;
  const correct = status === "correct";
  // Every amount the dialog and its notes show. An excluded answer has no mark, and
  // two amounts that differ by cents don't read alike there either.
  const amounts = excluded
    ? unmarkedAmounts(
        [
          truth,
          pred.groundTruth,
          exclusion?.frozenValue,
          exclusion?.alternativeValue,
          pred.prediction,
        ].filter((value) => value != null),
        currencySymbol,
      )
    : markedAmounts(
        truth,
        pred.prediction,
        [pred.groundTruth, ...(accepted?.acceptedValues[variable] ?? [])],
        withinOneUnit,
        currencySymbol,
      );
  const display = (value: number) =>
    isBinary ? formatBoolean(binaryFlag(value)) : amounts(value);
  const displayTruth = display(truth);
  const displayPred = pred.prediction === null ? "—" : display(pred.prediction);
  const errorDescription = describeError(
    pred,
    truth,
    isBinary,
    currencySymbol,
    displayTruth,
  );
  const auditTags = [
    formatFailureLabel(pred.failureSource),
    pred.failureSubtype ? pred.failureSubtype.replaceAll("_", " ") : null,
  ].filter(Boolean) as string[];
  const annotationErrata = rowErrata(
    excluded ? errata : errata.filter((entry) => !saysOutputIsExcluded(entry)),
    model,
    pred.annotation,
  );
  const judgeWrittenNote = isJudgeWrittenNote(
    pred.annotation,
    versionId,
    liveVersionId,
  );

  return (
    <div className="relative px-5 py-5">
      <DialogCloseButton onClose={onClose} />
      <div className="flex flex-wrap items-baseline justify-between gap-3 pr-10">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            {getVariableLabel(variable, country)}
          </div>
          <div className="text-text text-base font-semibold mt-0.5 flex items-center gap-2">
            <ProviderMark
              provider={getProviderForModel(model)}
              size={14}
              className="flex-shrink-0"
            />
            <a
              href={modelPageHref(model, versionId, liveVersionId)}
              className="hover:text-primary-strong"
            >
              {MODEL_LABELS[model] ?? model}
            </a>
          </div>
        </div>
        <span
          className={`rounded-full border px-2.5 py-1 text-[11px] font-medium uppercase tracking-wider ${color} ${
            correct
              ? "border-success/30 bg-success-soft"
              : status === "off"
                ? "border-danger/30 bg-danger-soft"
                : "border-border bg-surface"
          }`}
        >
          {label}
        </span>
      </div>

      <RequestShapeNotice
        model={model}
        requestShape={servingModels[model]?.request_shape}
        versionId={versionId}
        liveVersionId={liveVersionId}
      />

      <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            {pred.acceptedValue === undefined ? "Reference" : "Accepted answer"}
          </div>
          <div className="font-[family-name:var(--font-mono)] text-lg mt-1 text-text">
            {displayTruth}
          </div>
        </div>
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            Prediction
          </div>
          <div className="font-[family-name:var(--font-mono)] text-lg mt-1 text-text">
            {displayPred}
          </div>
        </div>
        {excluded ? (
          <div className="col-span-2 sm:col-span-1">
            <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
              Score contribution
            </div>
            <div className="text-sm mt-1 text-text-secondary">
              None, for any model
            </div>
          </div>
        ) : !correct ? (
          <div className="col-span-2 sm:col-span-1">
            <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
              Error
            </div>
            <div className="text-sm mt-1 text-text-secondary">
              {errorDescription}
            </div>
          </div>
        ) : null}
      </div>

      {excluded ? (
        reasonCode ? (
          <ExclusionNote
            pred={pred}
            exclusion={exclusion}
            isBinary={isBinary}
            currencySymbol={currencySymbol}
            amounts={amounts}
          />
        ) : (
          <p className="mt-4 text-sm text-text-secondary">{UNKNOWN_EXCLUSION}</p>
        )
      ) : null}

      {accepted && !excluded ? (
        <AcceptedAnswersNote
          key={`${accepted.scenarioId}-${variable}`}
          accepted={accepted}
          variable={variable}
          scoredAgainst={truth}
          pickedRow={pickedReadingId}
          isBinary={isBinary}
          currencySymbol={currencySymbol}
          display={display}
        />
      ) : null}

      <div className="mt-5 grid gap-5 md:grid-cols-2">
        <section>
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            Reference explanation
          </div>
          {pred.referenceExplanation ? (
            <>
              {explanationSource(origin).map((line, index, lines) => (
                <p key={line} className="mt-1 text-xs text-text-muted">
                  {line}
                  {index < lines.length - 1 || pred.acceptedValue === undefined
                    ? null
                    : ` The explanation is for the reference, ${display(pred.groundTruth)}, not the accepted answer above.`}
                </p>
              ))}
              <p className="mt-2 text-sm text-text-secondary leading-relaxed whitespace-pre-wrap">
                {pred.referenceExplanation}
              </p>
              {rewritten ? (
                <p
                  className="mt-2 text-xs text-text-muted leading-relaxed"
                  data-testid="rewritten-explanation"
                >
                  We rewrote this explanation on December 29, 2026.{" "}
                  <a
                    href={REWRITTEN_EXPLANATIONS_URL}
                    className="underline underline-offset-2 hover:text-text"
                  >
                    The answer hasn&rsquo;t changed
                  </a>
                  .
                </p>
              ) : null}
            </>
          ) : explanationsStatus !== "ready" ? (
            <PendingExplanationNote status={explanationsStatus} />
          ) : (
            <p className="mt-2 text-sm text-text-muted italic">
              Reference computation narrative not yet generated for this case.
            </p>
          )}
        </section>

        <section>
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            Model reasoning
          </div>
          {pred.explanation ? (
            <p className="mt-2 text-sm text-text-secondary leading-relaxed whitespace-pre-wrap">
              {pred.explanation}
            </p>
          ) : explanationsStatus !== "ready" ? (
            <PendingExplanationNote status={explanationsStatus} />
          ) : (
            <p className="mt-2 text-sm text-text-muted italic">
              The model didn&apos;t return an explanation for this row.
            </p>
          )}
        </section>
      </div>

      {(pred.annotation || auditTags.length > 0 || (!correct && !excluded)) && (
        <section className="mt-5 border-t border-border-subtle pt-4">
          <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
            Audit tags
          </div>
          {excluded && pred.annotation ? (
            <p
              className="mt-2 text-xs text-text-muted leading-relaxed"
              data-testid="excluded-audit-caveat"
            >
              {reasonCode
                ? describeExcludedAuditNote(reasonCode)
                : "This audit note compares the answer with the frozen reference."}
            </p>
          ) : null}
          {pred.annotation ? (
            <>
              <p className="mt-2 text-sm text-text-secondary leading-relaxed whitespace-pre-wrap">
                {pred.annotation}
              </p>
              <JudgeTextCorrections errata={annotationErrata} model={model} />
              <JudgeNoteCorrections errata={noteErrata} />
              {judgeWrittenNote ? (
                <p
                  className="mt-2 text-xs text-text-muted leading-relaxed"
                  data-testid="judge-note-disclosure"
                >
                  This note began as text that a judge model (
                  {auditJudgeNames()}) wrote after scoring; PolicyBench has
                  since reworded some of these notes{" "}
                  {notesRead ? (
                    <>
                      and has had GPT-6.3 Astra read them all. The{" "}
                      <a
                        href={JUDGE_NOTE_ERRATA_URL}
                        className="underline underline-offset-2 hover:text-text"
                      >
                        corrections
                      </a>{" "}
                      list the statements that this reading found wrong, and
                      the{" "}
                    </>
                  ) : (
                    "and has checked only some of them, and the "
                  )}
                  <a
                    href={JUDGE_TEXT_ERRATA_URL}
                    className="underline underline-offset-2 hover:text-text"
                  >
                    {notesRead ? "earlier errata" : "errata"}
                  </a>{" "}
                  list the statements release {JUDGE_TEXT_ERRATA.release}&rsquo;s check found wrong.
                  {accepted
                    ? " The note compares the model’s answer with the accepted answer used for scoring. What it calls a mistake can be right in another accepted answer."
                    : null}
                </p>
              ) : null}
            </>
          ) : correct || excluded ? null : explanationsStatus !== "ready" ? (
            <PendingExplanationNote status={explanationsStatus} />
          ) : (
            <p className="mt-2 text-sm text-text-muted italic">
              Not yet reviewed.
            </p>
          )}
          {auditTags.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {auditTags.map((tag) => (
                <span
                  key={tag}
                  className="rounded-full border border-border-subtle bg-surface px-2 py-0.5 text-[10px] uppercase tracking-wider text-text-muted"
                >
                  {tag}
                </span>
              ))}
            </div>
          )}
        </section>
      )}

    </div>
  );
}

function PendingExplanationNote({ status }: { status: ExplanationsStatus }) {
  return (
    <p className="mt-2 text-sm text-text-muted italic">
      {status === "error"
        ? "Couldn't load explanation text. Close this dialog and use Retry in the coverage card."
        : "Loading explanation text…"}
    </p>
  );
}

function DialogCloseButton({ onClose }: { onClose: () => void }) {
  return (
    <button
      type="button"
      onClick={onClose}
      aria-label="Close detail"
      className="absolute right-3 top-3 inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-surface text-text-secondary transition-colors hover:border-primary-strong/50 hover:text-text"
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 16 16"
        width="12"
        height="12"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M4 4l8 8M12 4l-8 8" />
      </svg>
    </button>
  );
}
