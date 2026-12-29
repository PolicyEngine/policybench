import type { ScenarioPredictionsByVariable } from "../types";
import {
  canonicalScoreByModel,
  type CanonicalScoreInput,
} from "./canonicalScore";

/** Score a single zero answer per household and output, apart from the roster. */
export function zeroBaseline(
  input: CanonicalScoreInput,
  acceptedValues: Record<string, Record<string, number>> = {},
) {
  const scenarioPredictions: CanonicalScoreInput["scenarioPredictions"] = {};
  for (const [id, variables] of Object.entries(input.scenarioPredictions ?? {})) {
    const answers: ScenarioPredictionsByVariable = {};
    for (const [variable, models] of Object.entries(variables)) {
      // The scorer takes the shared reference and exclusion from the first row.
      const first = Object.values(models)[0];
      if (!first) continue;
      const { groundTruth, scored } = first;
      answers[variable] = {
        zero: {
          groundTruth,
          acceptedValue: acceptedValues[id]?.[variable],
          scored,
          prediction: 0,
          error: null,
        },
      };
    }
    scenarioPredictions[id] = answers;
  }

  let nonzero = 0;
  let total = 0;
  const scores = canonicalScoreByModel(
    { ...input, scenarioPredictions },
    (groundTruth) => {
      total++;
      if (groundTruth !== 0) nonzero++;
    },
  );
  return { score: scores.get("zero"), nonzero, total };
}
