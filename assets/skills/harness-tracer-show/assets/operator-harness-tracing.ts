import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { checkTracingTool } from "./pi-tracing-check.mjs";

export default function (pi: ExtensionAPI) {
  pi.on("tool_call", checkTracingTool);
}
