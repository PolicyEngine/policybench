import { MODEL_LABELS } from "../modelMeta";
import versionRegistryJson from "../data.versions.json";
import {
  getVariableCategory,
  getVariableLabel,
  VIEW_LABELS,
  type BenchData,
  type CountryCode,
} from "../types";
import { isCurrentBoard } from "../lib/boardScope";
import { parseDataVersionRegistry } from "../lib/dataVersions";
import {
  AUDIT_SELECTION_RULE,
  summarizeAuditUniverse,
} from "../lib/auditUniverse";
import { excludedOutputEngineSentence } from "../lib/referenceEngine";
import { PROMPT_EXAMPLE_KNOWN_ISSUE } from "../lib/knownIssues";
import {
  capitalizeFirst,
  chunkedServingModels,
  numberWord,
} from "../lib/servingConfig";

const versionRegistry = parseDataVersionRegistry(versionRegistryJson);

function StatCard({
  value,
  label,
  accent,
}: {
  value: string;
  label: string;
  accent: "primary" | "warning" | "info";
}) {
  const styles = {
    primary: "text-primary border-primary/15 bg-primary-soft",
    warning: "text-warning border-warning/15 bg-warning-soft",
    info: "text-info border-info/15 bg-info-soft",
  };

  return (
    <div className={`rounded-xl border px-5 py-4 ${styles[accent]}`}>
      <div className="text-2xl font-semibold tracking-tight font-[family-name:var(--font-mono)]">
        {value}
      </div>
      <div className="mt-1.5 text-[10px] font-medium uppercase tracking-[0.14em] opacity-60">
        {label}
      </div>
    </div>
  );
}

function SectionCard({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="card px-5 py-5">
      <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
        {title}
      </div>
      <div className="mt-3 text-sm leading-relaxed text-text-secondary">
        {children}
      </div>
    </div>
  );
}

export default function Methodology({
  data,
  versionId,
  liveVersionId,
}: {
  data: BenchData;
  selectedView: CountryCode;
  versionId: string;
  liveVersionId: string;
}) {
  const currentBoard = isCurrentBoard(versionId, liveVersionId);
  const versionLabel =
    versionRegistry.versions.find((version) => version.id === versionId)
      ?.label ?? versionId;
  const benchData = data;
  const country = benchData.country;
  const noToolsModels = benchData.modelStats.filter(
    (m) => m.condition === "no_tools",
  );
  const modelNames = noToolsModels.map((m) => MODEL_LABELS[m.model] || m.model);
  const variables = [...benchData.programStats]
    .map((program) => program.variable)
    .sort((a, b) =>
      getVariableLabel(a, country).localeCompare(getVariableLabel(b, country)),
    );
  const scenarioCount = Object.keys(benchData.scenarios).length;
  const scoredPoints =
    noToolsModels[0]?.n ?? scenarioCount * benchData.programStats.length;
  const householdsLabel =
    country === "uk" ? "UK transfer households" : "Microcosm households";
  const referenceOutputSource =
    country === "uk" ? "PolicyEngine-UK" : "PolicyEngine-US";
  // The engine release behind this board's references, as its payload records
  // it; archived boards name their own.
  const referenceEngineVersion =
    benchData.policyengineBundles?.[country]?.model_version ?? null;
  // The current board's chunked rows, from the frozen serving configuration,
  // against the board's own model count.
  const chunkedRowsPhrase = `${capitalizeFirst(
    numberWord(chunkedServingModels().length),
  )} of the ${noToolsModels.length} models`;
  const excludedOutputsSentence =
    currentBoard && country === "us"
      ? excludedOutputEngineSentence(
          benchData.referenceExclusions,
          referenceEngineVersion,
        )
      : null;
  const benchmarkDescription = currentBoard
    ? country === "uk"
      ? "This app shows the current no-tools UK benchmark on a fixed test set, with PolicyEngine reference outputs computed by PolicyEngine-UK for fiscal year 2026-27."
      : "This app shows the current no-tools US benchmark on a fixed test set, with PolicyEngine reference outputs computed by PolicyEngine-US for tax year 2026."
    : country === "uk"
      ? `This app is showing the archived ${versionLabel} board on a fixed test set, with PolicyEngine reference outputs computed by PolicyEngine-UK for fiscal year 2026-27.`
      : `This app is showing the archived ${versionLabel} board on a fixed test set, with PolicyEngine reference outputs computed by PolicyEngine-US for tax year 2026.`;
  const auditSummary =
    currentBoard && country === "us"
      ? summarizeAuditUniverse(benchData)
      : null;

  return (
    <div>
      <div className="eyebrow mb-3 animate-fade-up">Methodology</div>
      <h2
        className="font-[family-name:var(--font-display)] text-4xl md:text-5xl text-text tracking-tight animate-fade-up"
        style={{ animationDelay: "80ms" }}
      >
        How the {VIEW_LABELS[country]} benchmark works
      </h2>
      <p
        className="text-text-secondary mt-3 max-w-3xl leading-relaxed animate-fade-up"
        style={{ animationDelay: "160ms" }}
      >
        PolicyBench measures a no-tools task: how well frontier models can
        estimate person- and household-level tax and benefit outputs from the
        prompt alone while following a structured response contract.{" "}
        {benchmarkDescription}
      </p>

      <div
        className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-10 animate-fade-up"
        style={{ animationDelay: "240ms" }}
      >
        <StatCard
          value={`${scenarioCount.toLocaleString()}`}
          label={householdsLabel}
          accent="primary"
        />
        <StatCard
          value={`${variables.length}`}
          label="Scored variables"
          accent="warning"
        />
        <StatCard
          value={`${scoredPoints.toLocaleString()}`}
          label="Model-output targets"
          accent="info"
        />
        <StatCard
          value={`${modelNames.length}`}
          label="Frontier models"
          accent="primary"
        />
      </div>

      <div className="grid lg:grid-cols-2 gap-4 mt-8">
        <SectionCard title="Task">
          Each model sees the same household facts and requested outputs and
          must return every scored output plus a short explanation for each,
          with no external tools — no calculator, search, or PolicyEngine
          access.{" "}
          {country === "us" ? (
            <>
              Four output definitions in the current US prompts name
              PolicyEngine: Medicaid and CHIP eligibility are asked &ldquo;under
              PolicyEngine rules,&rdquo; and the two school-meal outputs ask
              whether &ldquo;PolicyEngine returns&rdquo; support. PolicyBench
              aims to measure knowledge of tax and benefit law. Knowledge of
              PolicyEngine&apos;s implementation is outside that aim, so
              PolicyBench is revising these definitions.{" "}
            </>
          ) : null}
          The answer instructions follow each row&apos;s transport: a
          forced answer-schema tool call, or a JSON object where the model card
          or its family default selects JSON, for most such rows because the
          provider rejects a forced tool call.{" "}
          {country === "us" ? <>{PROMPT_EXAMPLE_KNOWN_ISSUE} </> : null}
          {currentBoard ? (
            <>
              {chunkedRowsPhrase}{" "}
              answer the same facts in subsets of one or three outputs per request, an accommodation that predates the
              whole-scenario rule. The per-model transport and request shape are
              recorded in the paper&apos;s serving-configuration table and the
              repo&apos;s model cards.
            </>
          ) : (
            <>
              This archived snapshot has its own roster and serving treatments;
              the per-model record for the current board is the paper&apos;s
              serving-configuration table.
            </>
          )}
        </SectionCard>

        <SectionCard title="Open-set status">
          The public scenario explorer exposes prompts and PolicyEngine
          reference outputs, so future model releases or fine-tunes could learn
          from the released cases. Treat this leaderboard as a public preview;
          protected held-out claims would require a separate rotating evaluation
          set.
        </SectionCard>

        <SectionCard title="Households">
          {country === "uk"
            ? "The UK benchmark samples one-benefit-unit households from the public UK calibrated transfer dataset with a fixed seed. That dataset maps benchmark-compatible US household records into UK-facing inputs and recalibrates weights to selected UK targets. The prompt states the shared UK benefit-unit structure; nonzero promptable inputs are carried through into both the prompt and the PolicyEngine-UK input."
            : `The US benchmark samples households from PolicyEngine's Microcosm US microdataset with a fixed seed. The current set is restricted to households with a single federal tax unit, a single family, and a single benefit-calculation unit. Adult dependents remain in scope when they satisfy those restrictions. Ages, roles, income sources, and other nonzero promptable inputs are carried through into both the prompt and the ${referenceOutputSource} input; filing status is inferred from household structure.`}
        </SectionCard>

        <SectionCard title="Reference outputs">
          {country === "uk"
            ? "PolicyEngine-UK computes the PolicyEngine reference output for every household-variable pair in UK fiscal year 2026-27. The displayed variables define the benchmark scope for this snapshot."
            : `PolicyEngine-US${referenceEngineVersion ? ` (policyengine-us ${referenceEngineVersion})` : ""} computes each scored PolicyEngine reference output in tax year 2026.${excludedOutputsSentence ? ` ${excludedOutputsSentence}` : ""} Income tax references follow the rate schedules: federal tax applies the section 1 schedules, which the questions name, and state tax applies each state's rate schedule. Because the questions name only the federal schedules, a state income tax output is not scored where the state's printed tax table and its rate schedule differ by more than $1. The displayed variables define the benchmark scope for this snapshot.`}
        </SectionCard>

        <SectionCard title="Output selection">
          The benchmark includes direct tax, credit, benefit, health-support,
          and coverage outputs that can plausibly be estimated from household
          facts. It excludes intermediate tax bases, payroll subcomponents, and
          outputs that mainly require unavailable history, restricted local
          market data, or program take-up assignment.
          {currentBoard && country === "us" && (
            <p className="mt-3">
              The US board scores each person&apos;s WIC eligibility as a 0/1
              flag. Local income tax counts toward the default score. The ACA
              Premium Tax Credit does not, because its prompt was ambiguous for
              households without plan-specific Marketplace information.
            </p>
          )}
        </SectionCard>

        <SectionCard title="Scoring and weighting">
          By default, the leaderboard ranks models by their Exact match rate.
          Each output&apos;s weight reflects its impact on household income
          across the population.
          <ul className="mt-3 list-disc space-y-2 pl-5">
            <li>
              <strong>Exact</strong> counts an amount as correct if it differs
              from the PolicyEngine reference by at most one currency unit.
            </li>
            <li>
              <strong>Within 1%</strong> allows a relative error of at most 1%
              for a nonzero reference and uses the Exact rule for a zero
              reference. Relative error is the absolute difference divided by
              the absolute reference amount.
            </li>
            <li>
              <strong>Continuous</strong> gives partial credit using{" "}
              <code>max(0, 1 - relative error)</code>{" "}
              when the reference is nonzero. For a zero reference, only an
              answer of zero earns credit.
            </li>
          </ul>
          <p className="mt-3">
            All three metrics require an exact 0/1 match for flags. A missing
            or unparseable answer scores zero for that row.
          </p>
          <p className="mt-3">
            Within each benchmark household, PolicyBench splits each output
            group&apos;s weight equally among its scored rows. For example,
            household members share the weight of a per-person eligibility flag.
            PolicyBench skips households with zero total weight. In each other
            household, it rescales the row weights to sum to one and computes
            a weighted average of the row scores. It then averages the remaining
            household scores equally.
          </p>
          <p className="mt-3">
            The leaderboard reports a point estimate on this fixed test set.
            The Equal and Aggregate views use equal and budget weights,
            respectively. Amount accuracy and participation accuracy are
            separate diagnostics.
          </p>
        </SectionCard>

        <SectionCard title="Cost basis">
          Each frozen row uses its recorded per-call cost: reconstructed from
          token counts at the list price configured at request time, or the
          provider-reported charge where no reconstruction was available.
          A list-price override applies to
          requests made after it is set and leaves recorded costs unchanged. Models without
          per-call costs use the frozen release-metadata cost.
        </SectionCard>

        <SectionCard title="Sensitivity checks">
          The manuscript reports alternative ranking views for equal-output
          groups, amount-only outputs, binary coverage, positive-reference
          cases, zero-reference cases, and country-only results. In the
          equal-output-group view, person-level outputs are grouped by program
          before the country average. These checks are used to interpret rank
          stability; they do not replace the public exact-match leaderboard.
        </SectionCard>

        {auditSummary && (
          <SectionCard title="Audit scope">
            The frozen annotations cover{" "}
            {auditSummary.annotatedRowCount.toLocaleString()} {AUDIT_SELECTION_RULE}.
            That universe contains{" "}
            {auditSummary.annotatedExactMissCount.toLocaleString()}{" "}
            of the snapshot&apos;s {auditSummary.exactMissCount.toLocaleString()} exact-match
            misses and {auditSummary.annotatedExactHitCount.toLocaleString()} exact
            hits. Another{" "}
            {auditSummary.unannotatedBelowFullBoundedScoreCount.toLocaleString()} rows
            have bounded score below 100 but were not selected and have no audit
            annotation.
          </SectionCard>
        )}

        <SectionCard title="Impact weighting">
          To set the default weights, PolicyBench estimates each output
          group&apos;s contribution to household net income. For eligibility
          flags, it uses PolicyEngine value proxies where available, such as
          the estimated value of health coverage. The scorer checks only the
          flag.
          <p className="mt-3">
            For each source household, PolicyBench divides each absolute
            contribution by the greater of absolute net income and the sum of
            all absolute contributions. If the denominator is zero, all shares
            are zero. With a positive denominator, the shares sum to one when
            total absolute contributions are at least as large as absolute net
            income. When absolute net income is larger, the shares sum to less
            than one.
          </p>
          <p className="mt-3">
            PolicyBench averages each output group&apos;s share across the full
            source population using calibrated household weights. It then
            scales the resulting output weights to sum to one.
          </p>
        </SectionCard>
      </div>

      <div
        className="card px-5 py-5 mt-8 animate-fade-up"
        style={{ animationDelay: "320ms" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-[10px] uppercase tracking-[0.14em] text-text-muted font-medium">
              {currentBoard ? "Current benchmark scope" : "Archived board scope"}
            </div>
            <div className="mt-1 text-text-secondary text-sm leading-relaxed">
              {currentBoard
                ? `Latest ${VIEW_LABELS[country]} run in this app evaluates `
                : `The archived ${versionLabel} run evaluates `}
              {modelNames.join(", ")} on {scoredPoints.toLocaleString()} scored
              outputs.
            </div>
          </div>
          <div className="text-text-muted text-xs">
            Fixed test set, no tools,{" "}
            {country === "uk" ? "UK fiscal year 2026-27" : "US tax year 2026"}
          </div>
        </div>

        <div className="flex flex-wrap gap-2 mt-4">
          {variables.map((variable) => (
            <span
              key={variable}
              className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-xs text-text-secondary"
            >
              <span className="text-text">
                {getVariableLabel(variable, country)}
              </span>
              <span className="text-text-muted">
                {getVariableCategory(variable, country)}
              </span>
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
