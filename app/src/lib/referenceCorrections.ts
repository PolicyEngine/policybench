/**
 * What the site says about references that PolicyEngine's own run doesn't give, or
 * that we corrected. The payload's referenceCorrections lists the corrected ones that
 * PolicyEngine gives now, and its referenceDifferences every one that it doesn't, each
 * with the reason. A payload without a list has none. The payload's schema also takes the
 * source "law" in the first list, which a board made before there was a second one can
 * have: PolicyEngine didn't give that reference, and the board has no reason beside it
 * (referencesApart).
 */
import type {
  BenchData,
  ReferenceCorrection,
  ReferenceDifference,
} from "../types";
import { numberWord } from "./servingConfig";

/** What a reference rests on, where that isn't PolicyEngine's calculation alone. */
export type ReferenceOrigin = ReferenceCorrection | ReferenceDifference;

/** What one output's reference rests on, or undefined for PolicyEngine's calculation. */
export function findReferenceOrigin(
  data: Pick<BenchData, "referenceCorrections" | "referenceDifferences">,
  scenarioId: string | null | undefined,
  variable: string,
): ReferenceOrigin | undefined {
  const listed: ReferenceOrigin[] = [
    ...(data.referenceDifferences ?? []),
    ...(data.referenceCorrections ?? []),
  ];
  return listed.find(
    (item) => item.scenarioId === scenarioId && item.variable === variable,
  );
}

/**
 * Every reference that PolicyEngine's own run doesn't give: the board's list of them, or,
 * on a board made before there was one, the corrections with the source "law".
 */
export function referencesApart(
  data: Pick<BenchData, "referenceCorrections" | "referenceDifferences">,
): ReferenceOrigin[] {
  return (
    data.referenceDifferences ??
    (data.referenceCorrections ?? []).filter((item) => item.source === "law")
  );
}

/**
 * The sentences on where a US board's references come from: "PolicyEngine-US
 * (policyengine-us 2.60.0) computes each scored PolicyEngine reference output in tax
 * year 2026, except for two. We worked one of those out from the whole dollars in the
 * question [...]" The group with other reasons shares none, so its sentence gives none. An
 * older board shows no reason anywhere, so its sentence doesn't point to one.
 */
export function referenceSourceSentence(
  engineVersion: string | null,
  data: Pick<BenchData, "referenceCorrections" | "referenceDifferences">,
): string {
  const differences = referencesApart(data);
  const engine = `PolicyEngine-US${engineVersion ? ` (policyengine-us ${engineVersion})` : ""}`;
  const computes = `${engine} computes each scored PolicyEngine reference output in tax year 2026`;
  const total = differences.length;
  if (total === 0) return `${computes}.`;
  const whole = differences.filter(
    (item) => item.source === "whole dollars",
  ).length;
  const other = total - whole;
  const sentences = [`${computes}, except for ${numberWord(total)}.`];
  if (whole > 0) {
    const one = whole === 1;
    const those =
      other > 0 ? `${numberWord(whole)} of those` : one ? "that one" : "those";
    sentences.push(
      `We worked ${those} out from the whole dollars in the question${one ? "" : "s"}, and PolicyEngine-US gives the same amount${one ? "" : "s"} from them.`,
      "Its own run uses the household data with its cents, which no model sees.",
    );
  }
  if (other > 0) {
    const one = other === 1;
    const rest = `The other ${numberWord(other)}`;
    const which = whole > 0 ? rest : one ? "That one" : "Those";
    const apart = `${which} ${one ? "differs" : "differ"} from PolicyEngine-US`;
    const where = one
      ? " for the reason shown with its explanation"
      : ", each for the reason shown with its explanation";
    sentences.push(`${apart}${data.referenceDifferences ? where : ""}.`);
  }
  return sentences.join(" ");
}

/**
 * The lines above a reference's explanation. Where PolicyEngine's own run gives another
 * answer, they give the reference's own reason, since no one reason holds for them all.
 * A person or a language model may have written the explanation, and the payload doesn't
 * say which for any output, so no line says who did.
 */
export function explanationSource(
  origin: ReferenceOrigin | undefined,
): string[] {
  switch (origin?.source) {
    case undefined:
      return ["PolicyEngine's calculation gives this reference."];
    case "engine":
      return [
        "We corrected this reference. This explanation is for the corrected answer.",
      ];
    case "law":
      return ["The reference and PolicyEngine differ here."];
    case "another reason":
      return [
        "The reference and PolicyEngine differ here, for the reason below.",
        origin.basis,
      ];
    case "whole dollars":
      return [
        origin.basis,
        "PolicyEngine gives the same amount when it gets the same whole dollars.",
      ];
  }
}
