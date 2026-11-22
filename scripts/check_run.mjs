import crypto from "node:crypto";
import fs from "node:fs";

const appId = Number(process.env.GH_APP_ID);
const installationId = Number(process.env.GH_INSTALLATION_ID);
const privateKey = fs.readFileSync(process.env.GH_APP_KEY, "utf8");
const repo = process.env.GH_REPO;
const headSha = process.env.GH_HEAD_SHA;
const name = process.env.GH_CHECK_NAME || "change-harness/verdict";
const conclusion = process.env.GH_CONCLUSION || "neutral";

if (!appId || !installationId || !repo || !headSha) {
  console.error("GH_APP_ID, GH_INSTALLATION_ID, GH_REPO, GH_HEAD_SHA are required");
  process.exit(2);
}

const base64url = (value) => Buffer.from(JSON.stringify(value)).toString("base64url");
const now = Math.floor(Date.now() / 1000);
const header = base64url({ alg: "RS256", typ: "JWT" });
const payload = base64url({ iat: now - 60, exp: now + 540, iss: appId });
const signature = crypto
  .sign("RSA-SHA256", Buffer.from(`${header}.${payload}`), privateKey)
  .toString("base64url");
const jwt = `${header}.${payload}.${signature}`;

const apiHeaders = {
  Accept: "application/vnd.github+json",
  "X-GitHub-Api-Version": "2022-11-28",
};

const tokenResponse = await fetch(
  `https://api.github.com/app/installations/${installationId}/access_tokens`,
  {
    method: "POST",
    headers: { ...apiHeaders, Authorization: `Bearer ${jwt}` },
  },
);
if (!tokenResponse.ok) {
  console.error("token request failed", tokenResponse.status, await tokenResponse.text());
  process.exit(1);
}
const { token } = await tokenResponse.json();

const checkResponse = await fetch(`https://api.github.com/repos/${repo}/check-runs`, {
  method: "POST",
  headers: { ...apiHeaders, Authorization: `Bearer ${token}` },
  body: JSON.stringify({
    name,
    head_sha: headSha,
    status: "completed",
    conclusion,
    output: {
      title: "Change Harness bootstrap check",
      summary: "App identity and check-run write path verified. Not a merge decision.",
    },
  }),
});
if (!checkResponse.ok) {
  console.error("check-run request failed", checkResponse.status, await checkResponse.text());
  process.exit(1);
}
const check = await checkResponse.json();
console.log(JSON.stringify({ id: check.id, name: check.name, conclusion: check.conclusion, app: check.app.slug, head_sha: check.head_sha }, null, 2));
