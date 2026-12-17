/**
 * Known issues shown on the methodology page. Each entry is public copy the
 * project owner approved word for word; change it only with a new approval.
 */

/**
 * The JSON answer contract's example in `policybench/prompts.py` had one extra
 * closing brace (PolicyEngine/policybench#359). The counts describe the US
 * 2026-12-06 and 2026-06-25 snapshots; the prompt stays unchanged until every
 * model is asked again.
 */
export const PROMPT_EXAMPLE_KNOWN_ISSUE =
  "Known issue: models that answer in JSON with explanations (18 of the 58 models in the 2026-12-06 snapshot, and the four Gemini models in the 2026-06-25 snapshot) saw a prompt example with one extra closing brace, so the example was not valid JSON. Models that answer through a tool call never saw it. We leave the prompt unchanged so that models added to a board get the same instructions as the models already on it; the fix takes effect when every model is asked again.";
