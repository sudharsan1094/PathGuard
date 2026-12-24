import { demoClient } from "./demo-client";
import type { PathGuardClient } from "./types";

/**
 * The only place the app picks its data source. To connect FastAPI, implement
 * PathGuardClient over HTTP and assign it here.
 */
export const pathguard: PathGuardClient = demoClient;
