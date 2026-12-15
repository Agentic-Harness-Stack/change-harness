import assert from "node:assert";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { readFileSync, existsSync } from "node:fs";

const here = dirname(fileURLToPath(import.meta.url));
const script = join(here, "..", "check_run.mjs");

// A report that derives to "failure": one verification error.
const failingReport = {
  schema: "change-harness/verify-report/v0.1",
  authorizes_merge: false,
  external_id: "chv1:test",
  report_digest: "sha256:aaaa",
  conclusion: "failure",
  verdict: "FAIL",
  inputs: {
    repo: "o/r",
    head_sha: "abc123",
    app_id: 7,
    installation_id: 1,
  },
  verification: { errors: ["tests failed"] },
};

const passingReport = {
  ...failingReport,
  report_digest: "sha256:bbbb",
  conclusion: "success",
  verdict: "PASS",
  verification: { errors: [], signatures_verified: true },
  consumption: { consumed: true },
};

function startStub(existingConclusion) {
  return new Promise((resolve) => {
    const server = createServer((req, res) => {
      const url = req.url || "";
      if (url.includes("/access_tokens")) {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ token: "stub-token" }));
        return;
      }
      if (req.method === "GET" && url.includes("/check-runs?")) {
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({
          check_runs: existingConclusion === null ? [] : [{
            id: 42,
            name: "change-harness/verdict",
            app: { id: 7, slug: "adjudicator" },
            head_sha: "abc123",
            conclusion: existingConclusion,
            output: { text: JSON.stringify({ report_digest: "sha256:old" }) },
          }],
        }));
        return;
      }
      if (req.method === "PATCH" || req.method === "POST") {
        let raw = "";
        req.on("data", (chunk) => { raw += chunk; });
        req.on("end", () => {
          let sent = {};
          try { sent = JSON.parse(raw || "{}"); } catch { sent = {}; }
          res.writeHead(200, { "content-type": "application/json" });
          res.end(JSON.stringify({
            id: 42, name: "change-harness/verdict",
            app: { id: 7, slug: "adjudicator" },
            head_sha: "abc123", conclusion: sent.conclusion,
          }));
        });
        return;
      }
      res.writeHead(404);
      res.end("{}");
    });
    server.listen(0, "127.0.0.1", () => resolve({ server, port: server.address().port }));
  });
}

function runScript(port, reportPath) {
  return new Promise((resolve) => {
    const child = spawn(process.execPath, [script, "--report", reportPath], {
      env: {
        ...process.env,
        GH_API_URL: `http://127.0.0.1:${port}`,
        GH_REPO: "o/r",
        GH_HEAD_SHA: "abc123",
        GH_APP_ID: "7",
        GH_INSTALLATION_ID: "1",
        // a syntactically valid but unusable key; the stub never verifies it
        GH_APP_KEY: stubKey,
      },
      stdio: ["ignore", "pipe", "pipe"],
    });
    let out = "";
    child.stdout.on("data", (d) => { out += d; });
    child.stderr.on("data", (d) => { out += d; });
    child.on("close", (code) => resolve({ code, out }));
  });
}

const { writeFileSync } = await import("node:fs");
const { generateKeyPairSync } = await import("node:crypto");
const tmpdir = process.env.TMPDIR || process.env.TEMP || "/tmp";
// A real RSA key: the script signs a JWT before it ever talks to the API, so a
// placeholder fails before the code under test is reached.
const tag = `${process.pid}-${Date.now()}`;
const stubKey = join(tmpdir, `stub-app-${tag}.pem`);
if (true) {
  const { privateKey } = generateKeyPairSync("rsa", {
    modulusLength: 2048,
    privateKeyEncoding: { type: "pkcs1", format: "pem" },
    publicKeyEncoding: { type: "spki", format: "pem" },
  });
  writeFileSync(stubKey, privateKey);
}
const failPath = join(tmpdir, `checkrun-fail-${tag}.json`);
const passPath = join(tmpdir, `checkrun-pass-${tag}.json`);
writeFileSync(failPath, JSON.stringify(failingReport));
writeFileSync(passPath, JSON.stringify(passingReport));

// Case 1: existing = failure, new = success  -> must refuse
{
  const { server, port } = await startStub("failure");
  const r = await runScript(port, passPath);
  server.close();
  assert.notStrictEqual(r.code, 0,
    `expected a refusal, got rc=${r.code}: ${r.out}`);
  assert.ok(/refusing to overwrite a non-success verdict/.test(r.out),
    `expected the refusal message, got: ${r.out}`);
  console.log("ok 1 - failure -> success is refused");
}

// Case 2: existing = success, new = failure  -> allowed (downgrade)
{
  const { server, port } = await startStub("success");
  const r = await runScript(port, failPath);
  server.close();
  assert.ok(/UPDATED|CREATED|NOOP/.test(r.out),
    `expected the publish to proceed, got rc=${r.code}: ${r.out}`);
  console.log("ok 2 - success -> failure is allowed");
}

// Case 3: report is not bound to the configured adjudicator App -> refuse
{
  const wrongAppPath = join(tmpdir, `checkrun-wrong-app-${tag}.json`);
  writeFileSync(
    wrongAppPath,
    JSON.stringify({
      ...passingReport,
      inputs: { ...passingReport.inputs, app_id: 8 },
    }),
  );
  const { server, port } = await startStub(null);
  const r = await runScript(port, wrongAppPath);
  server.close();
  assert.notStrictEqual(r.code, 0,
    `expected a refusal, got rc=${r.code}: ${r.out}`);
  assert.ok(/adjudicator App installation/.test(r.out),
    `expected the identity refusal, got: ${r.out}`);
  console.log("ok 3 - report must name the configured adjudicator App");
}

console.log("all check_run direction tests passed");
