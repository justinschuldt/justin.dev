// Runs one build step and shows it as its own check on the commit in GitHub: name, pass or fail, and a link to the
// build log on Cloudflare. Used by scripts/cloudflare-build.sh.
//
//   node scripts/github-check.mjs NAME COMMAND [ARGS...]    run COMMAND, report the result, exit with its status
//   node scripts/github-check.mjs --skipped NAME            report a step that did not run
//
// Only GitHub Apps can create checks. The app needs the "Checks: read and write" permission on this repository, and
// its credentials are build secrets in Cloudflare: GITHUB_CHECKS_APP_ID and GITHUB_CHECKS_PRIVATE_KEY (the .pem
// file, as it is or base64-encoded). Without them, or when GitHub can't be reached, the step runs the same and only
// the report is missing.
import { spawnSync } from "node:child_process";
import { createSign } from "node:crypto";
import { constants } from "node:os";

const REPO = "justinschuldt/justin.dev";
const API = process.env.GITHUB_API_URL || "https://api.github.com";
const { GITHUB_CHECKS_APP_ID: appId, GITHUB_CHECKS_PRIVATE_KEY: key, ...stepEnv } = process.env;
const { WORKERS_CI_COMMIT_SHA: sha, WORKERS_CI_BUILD_UUID: build } = process.env;

async function github(method, path, auth, body) {
  const res = await fetch(API + path, {
    method,
    headers: { Accept: "application/vnd.github+json", Authorization: `Bearer ${auth}`, "User-Agent": "site-build" },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(10_000),
  });
  if (!res.ok) throw new Error(`${method} ${path}: HTTP ${res.status}`);
  return res.json();
}

async function installationToken() {
  const pem = key.includes("-----BEGIN") ? key.replaceAll("\\n", "\n") : Buffer.from(key, "base64").toString();
  const part = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const unsigned = `${part({ alg: "RS256", typ: "JWT" })}.${part({ iat: now - 60, exp: now + 540, iss: appId })}`;
  const jwt = `${unsigned}.${createSign("RSA-SHA256").update(unsigned).sign(pem, "base64url")}`;
  const { id } = await github("GET", `/repos/${REPO}/installation`, jwt);
  return (await github("POST", `/app/installations/${id}/access_tokens`, jwt, { permissions: { checks: "write" } })).token;
}

// Reporting never decides the result of the build.
async function attempt(what, action) {
  if (!appId || !key || !sha) return undefined;
  try {
    return await action();
  } catch (error) {
    console.error(`github-check: could not ${what}: ${error.message}`);
    return undefined;
  }
}

const log = build && `https://dash.cloudflare.com/?to=/:account/workers/services/view/justin-dev/production/builds/${build}`;
const checks = `/repos/${REPO}/check-runs`;
const args = process.argv.slice(2);
const skipped = args[0] === "--skipped";
const [name, command, ...rest] = skipped ? args.slice(1) : args;
if (!name || (!skipped && !command)) {
  console.error("usage: github-check.mjs NAME COMMAND [ARGS...] | --skipped NAME");
  process.exit(2);
}

const token = await attempt("sign in to GitHub", installationToken);
const report = (method, path, fields) =>
  token && attempt(`report "${name}"`, () => github(method, path, token, { name, details_url: log, ...fields }));

if (skipped) {
  await report("POST", checks, { head_sha: sha, status: "completed", conclusion: "skipped" });
} else {
  const run = await report("POST", checks, { head_sha: sha, status: "in_progress" });
  const { status, signal, error } = spawnSync(command, rest, { stdio: "inherit", env: stepEnv });
  if (error) console.error(`github-check: could not run ${command}: ${error.message}`);
  const code = status ?? (signal ? 128 + constants.signals[signal] : 127);
  const result = { status: "completed", conclusion: code === 0 ? "success" : "failure" };
  if (run) await report("PATCH", `${checks}/${run.id}`, result);
  else await report("POST", checks, { head_sha: sha, ...result });
  process.exitCode = code;
}
