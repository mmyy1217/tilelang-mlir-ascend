// Project-local pi extension. Read the current ledger for each guarded call.
import { existsSync, realpathSync, readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

export function checkTracingTool(event, ctx) {
  const input = event.input;
  const command = event.toolName === "bash" ? input.command || "" : "";
  // Advisory guard for direct SSH submissions. Only inspect the remote command.
  const ssh = command.match(/(?:^|[;&|]\s*|\n)\s*(?:[\w]+=[\w./-]+\s+)*ssh\s+(?:(?:-[iploFJ]\s+\S+|-[\w]+)\s+)*[\w.@:-]+\s+(.+)/);
  const remote = ssh && /(?:^|[;&|]\s*)\s*["']?\s*(?:nohup\b|setsid\b|msprof\b|pytest\b|(?:bash|sh|python[\d.]*)\s+(?:[^\s;&|]+\s+)*[^\s;&|]+\.(?:sh|py)\b)/.test(ssh[1]);
  if (!remote) return;
  const records = join(ctx.cwd, ".workspace");
  if (!existsSync(records)) return;
  const tag = (name) => command.match(new RegExp("(?:^|\\s)" + name + "=([a-zA-Z0-9_.-]+)(?=\\s|$)"))?.[1];
  const projects = readdirSync(records).filter(id => existsSync(join(records, id, "project.json")));
  const tagged = tag("HARNESS_PROJECT");
  const paths = [...command.matchAll(/(?:^|[\s="'/])\.workspace\/([\w-]+)\//g)].map(match => match[1]);
  const choices = [...new Set(tagged ? [tagged] : paths.length ? paths : projects)];
  if (choices.length !== 1 || !projects.includes(choices[0])) return;
  const project = choices[0];
  const file = join(records, project, "project.json");
  let config;
  try {
    config = JSON.parse(readFileSync(file, "utf8"));
  } catch (error) {
    return {block: true, reason: file + ": " + error.message};
  }
  if (config.status !== "active" || !config.tracing?.enabled) return;
  const args = ["remote-preflight", tag("HARNESS_RUN_ID") || "", tag("HARNESS_REQUEST_ID") || ""];
  const result = spawnSync("python3", [join(dirname(realpathSync(fileURLToPath(import.meta.url))), "../../harness-resume/scripts/searchctl.py"), "--workspace", ctx.cwd, "--project", project, ...args], {encoding:"utf8"});
  if (result.status !== 0) return {block: true, reason:
    "Register the run and request intent before SSH submission. " + (result.stderr || result.error?.message || "")};
}
