import type { BenchData } from "../types";
import {
  canonicalScoreByModel,
  type ReferenceFilter,
  type ScoreField,
} from "./canonicalScore";
import type { SensitivityViewId } from "./sensitivity";
import { zeroBaseline } from "./zeroBaseline";

interface LeaderboardScoreInput {
  data: Pick<
    BenchData,
    "scenarioPredictions" | "globalWeights" | "country" | "zeroAcceptedValues"
  >;
  effectiveView: SensitivityViewId;
  activeProgramIds: Set<string>;
  referenceFilter: ReferenceFilter;
  scoringMode: ScoreField;
}

/** Score models and the unranked reference with the same active controls. */
export function leaderboardScores({
  data,
  effectiveView,
  activeProgramIds,
  referenceFilter,
  scoringMode,
}: LeaderboardScoreInput) {
  const weights = data.globalWeights?.[effectiveView];
  if (!weights) return null;

  const input = {
    scenarioPredictions: data.scenarioPredictions,
    weights,
    country: data.country,
    activeProgramIds,
    referenceFilter,
    field: scoringMode,
  };
  return {
    scores: canonicalScoreByModel(input),
    baseline: zeroBaseline(input, data.zeroAcceptedValues),
  };
}
