/**
 * Whether a dataset version is the current (live) board. Copy that describes
 * the current roster's serving treatments, and sensitivity comparisons made
 * against the current board's scores, are shown only for that version: an
 * archived snapshot has its own roster and reference set, so those blocks
 * would be false or meaningless under it.
 */
export function isCurrentBoard(
  versionId: string,
  liveVersionId: string,
): boolean {
  return versionId === liveVersionId;
}

/** Link to a current model page while retaining honest archived-board context. */
export function modelPageHref(
  modelId: string,
  versionId: string,
  liveVersionId: string,
): string {
  const path = `/model/${encodeURIComponent(modelId)}`;
  if (isCurrentBoard(versionId, liveVersionId)) return path;
  return `${path}?dataset=${encodeURIComponent(versionId)}`;
}

/**
 * The hero's note on an archived board: which one it is, what its registry line
 * says of it, and the way back.
 */
export function archivedBoardSentences(
  versionId: string,
  description: string | null,
  liveVersionId: string,
): string {
  const about = description ? ` ${description.replace(" - ", ", ")}.` : "";
  return `You are viewing an earlier board, v${versionId}.${about} Pick v${liveVersionId} in the dataset menu for the current one.`;
}
