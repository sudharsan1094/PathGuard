import { demoClient } from "./demo-client";
import { apiClient } from "./api-client";
import type { PathGuardClient } from "./types";

/**
 * The only place the app picks its data source. To connect FastAPI, implement
 * PathGuardClient over HTTP and assign it here.
 */
declare const __PATHGUARD_DATA_MODE__: "api" | "demo_fixture";
export const pathguard: PathGuardClient =
  __PATHGUARD_DATA_MODE__ === "api" ? apiClient : demoClient;
