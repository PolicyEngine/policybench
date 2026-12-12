/**
 * Known issues shown on the methodology page. Each entry is public copy the
 * project owner approved word for word; change it only with a new approval.
 */

/**
 * The JSON answer contract's example in `policybench/prompts.py` had one extra
 * closing brace (PolicyEngine/policybench#359). The counts describe the US
 * December and June boards; the prompt stays unchanged until every model is
 * asked again.
 */
export const PROMPT_EXAMPLE_KNOWN_ISSUE =
  "Known issue: models that answer in JSON with explanations (18 of the 58 models on the December board, and the four Gemini models on the June board) saw a prompt example with one extra closing brace, so the example was not valid JSON. Models that answer through a tool call never saw it. We keep the prompt unchanged so every model on a board answers the same text; the fix takes effect when every model is asked again.";
