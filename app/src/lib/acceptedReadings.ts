import type {
  BenchData,
  ReferenceReadings,
  ScenarioPrediction,
} from "../types";

/** The answer a prediction is scored against: the reference, or its accepted row's. */
export function scoredValue(
  record: Pick<ScenarioPrediction, "groundTruth" | "acceptedValue">,
): number {
  return record.acceptedValue ?? record.groundTruth;
}

/**
 * How a board that accepts several answers scores a model. Shown beside every
 * rule that names the reference alone. The set is picked once, by the headline
 * rule (policybench/reference_readings.py).
 */
export const SEVERAL_ANSWERS_RULE =
  "Some questions have more than one right answer. We score each model on one accepted set of answers for a household: the set that gives it the highest weighted Exact score. Every other view keeps that set, even where another would score higher. The set can differ from the reference.";

/** Whether any question on the board accepts more than one answer. */
export function acceptsSeveralAnswers(
  data: Pick<BenchData, "referenceReadings">,
): boolean {
  return Boolean(data.referenceReadings?.length);
}

/** The household's record, if its open facts give this output several answers. */
export function readingsForOutput(
  readings: BenchData["referenceReadings"],
  scenarioId: string | null | undefined,
  variable: string,
): ReferenceReadings | undefined {
  const entry = readings?.find((item) => item.scenarioId === scenarioId);
  return entry && variable in entry.acceptedValues ? entry : undefined;
}

export interface OpenFact {
  fact: string;
  readings: { text: string; picked: boolean }[];
}

/**
 * The open facts that move one output, with the reading of each that the model
 * is scored under. `pickedRow` names a row by its reading of each fact, as in
 * "1-0-2"; without one the model is scored under the first reading of them all.
 */
export function openFacts(
  entry: ReferenceReadings,
  variable: string,
  pickedRow: string | undefined,
): OpenFact[] {
  const picks = pickedRow?.split("-").map(Number);
  return entry.facts.flatMap(({ fact, outputs, readings }, k) =>
    outputs.includes(variable)
      ? [
          {
            fact,
            readings: readings.map(({ text }, i) => ({
              text,
              picked: i === (picks?.[k] ?? 0),
            })),
          },
        ]
      : [],
  );
}
