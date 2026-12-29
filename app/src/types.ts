export type PromptVariant = {
  tool?: string;
  json?: string;
};

export type CountryCode = "us" | "uk";

export const VIEW_LABELS: Record<CountryCode, string> = {
  us: "United States",
  uk: "United Kingdom",
};

export const VIEW_SHORT_LABELS: Record<CountryCode, string> = {
  us: "US",
  uk: "UK",
};

const US_VARIABLE_LABELS: Record<string, string> = {
  federal_income_tax_before_refundable_credits:
    "Federal tax before refundable credits",
  federal_refundable_credits: "Federal refundable credits",
  payroll_tax: "Payroll tax",
  self_employment_tax: "Self-employment tax",
  local_income_tax: "Local income tax",
  snap: "SNAP",
  ssi: "SSI",
  tanf: "TANF",
  free_school_meals_eligible: "Free school meals eligibility",
  reduced_price_school_meals_eligible: "Reduced-price school meals eligibility",
  person_wic_eligible: "Person-level WIC eligibility",
  person_medicaid_eligible: "Person-level Medicaid eligibility",
  person_chip_eligible: "Person-level CHIP eligibility",
  person_medicare_eligible: "Person-level Medicare eligibility",
  person_head_start_eligible: "Person-level Head Start eligibility",
  person_early_head_start_eligible: "Person-level Early Head Start eligibility",
  state_income_tax_before_refundable_credits:
    "State tax before refundable credits",
  state_refundable_credits: "State refundable credits",
};

const UK_VARIABLE_LABELS: Record<string, string> = {
  income_tax: "Income Tax",
  national_insurance: "National Insurance",
  capital_gains_tax: "Capital Gains Tax",
  child_benefit: "Child Benefit",
  universal_credit: "Universal Credit",
  pension_credit: "Pension Credit",
  pip: "Personal Independence Payment",
  housing_benefit: "Housing Benefit",
  carers_allowance: "Carer's Allowance",
  attendance_allowance: "Attendance Allowance",
};

const US_VARIABLE_CATEGORIES: Record<string, string> = {
  federal_income_tax_before_refundable_credits: "Federal tax",
  federal_refundable_credits: "Federal tax",
  payroll_tax: "Payroll tax",
  self_employment_tax: "Payroll tax",
  local_income_tax: "Local tax",
  snap: "Benefits",
  ssi: "Benefits",
  tanf: "Benefits",
  free_school_meals_eligible: "Coverage",
  reduced_price_school_meals_eligible: "Coverage",
  person_wic_eligible: "Coverage",
  person_medicaid_eligible: "Coverage",
  person_chip_eligible: "Coverage",
  person_medicare_eligible: "Coverage",
  person_head_start_eligible: "Coverage",
  person_early_head_start_eligible: "Coverage",
  state_income_tax_before_refundable_credits: "State tax",
  state_refundable_credits: "State tax",
};

const UK_VARIABLE_CATEGORIES: Record<string, string> = {
  income_tax: "Tax",
  national_insurance: "Tax",
  capital_gains_tax: "Tax",
  child_benefit: "Benefits",
  universal_credit: "Benefits",
  pension_credit: "Benefits",
  pip: "Benefits",
  housing_benefit: "Benefits",
  carers_allowance: "Benefits",
  attendance_allowance: "Benefits",
};

export function getVariableLabel(
  variable: string,
  country: CountryCode = "us",
): string {
  const personEligibility = parsePersonEligibilityVariable(variable);
  if (personEligibility) {
    return `${personEligibility.personLabel} ${personEligibility.program} eligibility`;
  }
  const labelMap = country === "uk" ? UK_VARIABLE_LABELS : US_VARIABLE_LABELS;
  return labelMap[variable] ?? variable.replace(/_/g, " ");
}

export function getVariableCategory(
  variable: string,
  country: CountryCode = "us",
): string {
  if (parsePersonEligibilityVariable(variable)) {
    return "Coverage";
  }
  const categoryMap =
    country === "uk" ? UK_VARIABLE_CATEGORIES : US_VARIABLE_CATEGORIES;
  return categoryMap[variable] ?? "Other";
}

function parsePersonEligibilityVariable(
  variable: string,
): { personLabel: string; program: string } | null {
  const match = variable.match(
    /^(head|spouse|adult\d+|child\d+|dependent\d+)_(wic|medicaid|chip|medicare|head_start|early_head_start)_eligible$/,
  );
  if (!match) {
    return null;
  }
  const [, person, program] = match;
  const personLabel = getPersonDisplayLabel(person);
  const programLabel =
    program === "wic"
      ? "WIC"
      : program === "chip"
        ? "CHIP"
        : program
            .split("_")
            .map((word) => word[0].toUpperCase() + word.slice(1))
            .join(" ");
  return { personLabel, program: programLabel };
}

function getPersonDisplayLabel(person: string): string {
  if (person === "head" || person === "adult1") {
    return "Head";
  }
  if (person === "spouse" || person === "adult2") {
    return "Spouse";
  }
  return person
    .replace("adult", "Adult ")
    .replace("child", "Child ")
    .replace("dependent", "Dependent ");
}

export function isBinaryVariable(
  variable: string,
  country: CountryCode = "us",
): boolean {
  if (country === "uk") {
    return false;
  }
  return (
    variable === "free_school_meals_eligible" ||
    variable === "reduced_price_school_meals_eligible" ||
    variable === "person_wic_eligible" ||
    variable === "person_medicaid_eligible" ||
    variable === "person_chip_eligible" ||
    variable === "person_medicare_eligible" ||
    variable === "person_head_start_eligible" ||
    variable === "person_early_head_start_eligible" ||
    parsePersonEligibilityVariable(variable) !== null
  );
}

export type BenchScenario = {
  country: CountryCode;
  state: string;
  filingStatus?: string | null;
  numAdults: number;
  numChildren: number;
  totalIncome: number;
  prompt?: PromptVariant;
};

export type ModelStat = {
  model: string;
  condition: string;
  score: number;
  exact?: number;
  within1pct?: number;
  within5pct?: number;
  mae?: number | null;
  within10pct?: number;
  n: number;
  nParsed: number;
  coverage?: number;
  mape?: number;
  accuracy?: number;
  // Run cost (USD) and per-household latency, from analysis.model_cost_latency.
  costUsd?: number;
  costPerHousehold?: number;
  latencySeconds?: number;
  totalTokens?: number;
  runCount?: number;
  scoreRunMean?: number;
  scoreRunStd?: number;
  scoreRunMin?: number;
  scoreRunMax?: number;
  within10pctRunMean?: number;
  within10pctRunStd?: number;
  within10pctRunMin?: number;
  within10pctRunMax?: number;
  maeRunMean?: number;
  maeRunStd?: number;
  countryScores?: Partial<Record<CountryCode, number>>;
  outputGroupScore?: number;
  outputGroupCountryScores?: Partial<Record<CountryCode, number>>;
  boundedScore?: number;
  boundedCountryScores?: Partial<Record<CountryCode, number>>;
  amountAccuracy?: number;
  amountCountryScores?: Partial<Record<CountryCode, number>>;
  participationAccuracy?: number;
  participationCountryScores?: Partial<Record<CountryCode, number>>;
  equalScore?: number;
  equalCountryScores?: Partial<Record<CountryCode, number>>;
  aggregateScore?: number;
  aggregateCountryScores?: Partial<Record<CountryCode, number>>;
};

export type ProgramStat = {
  variable: string;
  score: number;
  exact?: number;
  within1pct?: number;
  within5pct?: number;
  thresholdScore?: number;
  // Null when no model gave the output a readable answer.
  mae: number | null;
  n: number;
  nParsed: number;
  mape?: number;
  accuracy?: number;
  within10pct?: number;
  coverage?: number;
};

export type HeatmapEntry = {
  model: string;
  variable: string;
  condition: string;
  score: number;
  exact?: number;
  within1pct?: number;
  within5pct?: number;
  thresholdScore?: number;
  // Null when the model gave the output no readable answer for any household.
  mae: number | null;
  n: number;
  nParsed: number;
  coverage: number;
  accuracy?: number;
  within10pct?: number;
};

export type ScenarioPrediction = {
  prediction: number | null;
  error: number | null;
  groundTruth: number;
  // The amount this answer was scored against, where the model is scored under
  // another accepted reading of the household and that reading moves the amount.
  acceptedValue?: number;
  // False when the output is excluded from scoring for every model, for the
  // reason excludedReason gives; the row stays inspectable but contributes to
  // no score.
  scored?: boolean;
  excludedReason?: string;
  excludedInput?: string;
  score?: number;
  boundedScore?: number;
  thresholdScore?: number;
  exact?: number;
  within1pct?: number;
  within5pct?: number;
  within10pct?: number;
  explanation?: string;
  annotation?: string;
  failureSource?: string;
  failureSubtype?: string;
  caseAnnotation?: string;
  caseFailureSources?: string;
  caseFailureSubtypes?: string;
  predictionError?: string;
  // How the reference for this (scenario, variable) case was worked out. A
  // language model wrote most of them from PolicyEngine's calculation trace, and a
  // release rewrites some. The payload doesn't say which. Same for every model: it
  // describes the reference, not the prediction.
  referenceExplanation?: string;
};

export type ScenarioPredictionsByVariable = Record<
  string,
  Record<string, ScenarioPrediction>
>;

export type ProgramFailure = {
  variable: string;
  isBinary: boolean;
  overallCorrectPct: number;
  withChildrenPct?: number | null;
  withoutChildrenPct?: number | null;
  lowIncomePct?: number | null;
  highIncomePct?: number | null;
  positiveCasePct?: number | null;
  zeroCasePct?: number | null;
  underpredictSharePositivePct?: number | null;
};

export type HouseholdFailure = {
  label: string;
  correctPct: number;
  n: number;
};

export type FailureModesPayload = {
  programs: ProgramFailure[];
  households: HouseholdFailure[];
};

export type PolicyEngineBundle = {
  bundle_id?: string | null;
  country_id?: string | null;
  policyengine_version?: string | null;
  bundled_policyengine_version?: string | null;
  model_package?: string | null;
  model_version?: string | null;
  bundled_model_version?: string | null;
  model_version_source?: string | null;
  model_matches_policyengine_bundle?: boolean | null;
  data_package?: string | null;
  data_version?: string | null;
  default_dataset?: string | null;
  default_dataset_uri?: string | null;
  certified_data_build_id?: string | null;
  certified_data_artifact_sha256?: string | null;
  data_build_model_version?: string | null;
  data_build_model_git_sha?: string | null;
  data_build_fingerprint?: string | null;
  compatibility_basis?: string | null;
  bundled_compatibility_basis?: string | null;
  certified_by?: string | null;
  bundled_certified_by?: string | null;
};

export type WeightingKey = "household" | "aggregate" | "equal";

export type GlobalWeightsByView = Record<WeightingKey, Record<string, number>>;

export type ReferenceExclusion = {
  scenarioId: string;
  variable: string;
  reasonCode: string;
  /** Present on reference_depends_on_unlisted_input entries. */
  unlistedInput?: string;
  /** Present on reference_engine_defect entries. */
  rootCause?: string;
  defect?: string;
  law?: string;
  upstream?: string;
  /** How a corrected value was worked out, when the engine with the rule fixed didn't give it. */
  alternativeSource?: string;
  /** Present on reference_law_published_after_freeze entries: what was published, and when. */
  published?: string;
  /** Unlisted input: the other reading. Engine defect: the rule as the law states it. Later law: the published figure. */
  alternativeReading: string;
  frozenValue: number;
  alternativeValue: number;
  engineVersion: string;
  decidedOn: string;
  note: string;
};

/** A scored output whose reference we corrected, whichever release did it. "engine":
 * PolicyEngine gives the corrected answer now. "law": it didn't, in a board made before
 * there was a referenceDifferences, which gives no reason. The schema takes both. */
export type ReferenceCorrection = {
  scenarioId: string;
  variable: string;
  source: "engine" | "law";
};

/** A scored output whose reference PolicyEngine's own run doesn't give. */
export type ReferenceDifference = {
  scenarioId: string;
  variable: string;
  /** "whole dollars": we worked it out from the whole dollars in the question, and
   * PolicyEngine gives the same amount from them. Its own run uses the household data with
   * its cents. "another reason": only the basis says which. */
  source: "whole dollars" | "another reason";
  /** Why this reference differs, in a sentence or two. */
  basis: string;
};

/** A household whose stated facts support more than one right set of answers. */
export type ReferenceReadings = {
  scenarioId: string;
  /** What the question leaves open, and the outputs each open fact moves. */
  facts: {
    fact: string;
    outputs: string[];
    readings: { text: string; source: string }[];
  }[];
  /** How many different sets of answers are accepted. */
  rowCount: number;
  /** Output, then every answer accepted for it, the reference's own first. */
  acceptedValues: Record<string, number[]>;
  /** The rows of answers that some model is scored under, by name. */
  pickedRows: Record<string, Record<string, number>>;
};

export type BenchData = {
  referenceExclusions?: ReferenceExclusion[];
  /** Left out when no reference was corrected to what PolicyEngine gives now. */
  referenceCorrections?: ReferenceCorrection[];
  /** Left out when PolicyEngine's own run gives every reference. */
  referenceDifferences?: ReferenceDifference[];
  referenceReadings?: ReferenceReadings[];
  /** Model, then household: the row it is scored under, unless the reference's own. */
  readingPicks?: Record<string, Record<string, string>>;
  /** Household, then output: the answers a system answering all zeros is scored against. */
  zeroAcceptedValues?: Record<string, Record<string, number>>;
  country: CountryCode;
  policyengineBundles?: Partial<Record<CountryCode, PolicyEngineBundle>>;
  scenarios: Record<string, BenchScenario>;
  modelStats: ModelStat[];
  programStats: ProgramStat[];
  heatmap: HeatmapEntry[];
  scenarioPredictions: Record<string, ScenarioPredictionsByVariable>;
  globalWeights?: GlobalWeightsByView;
  failureModes: FailureModesPayload;
};

export type DashboardBundle = {
  countries: Partial<Record<CountryCode, BenchData>>;
};
