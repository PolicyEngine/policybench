// The type of data-summary.1_0.json, which prepare-data writes. Without it TypeScript works out a
// type for every value in the file, which takes gigabytes of memory.
import type { DashboardBundle } from "./types";

declare const summary: DashboardBundle;
export default summary;
