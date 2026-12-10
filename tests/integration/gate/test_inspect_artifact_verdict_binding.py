"""verdict must prove itself, not the run it audits.

Background (2026-11-27): `.github/workflows/verdict.yml` triggers on
`workflow_run` and then handed `inspect_artifact.py` *its own* OIDC token while
telling the verifier the claims should describe the audited run:

  --run-id          <audited run>
  --ref             refs/heads/<audited head_branch>
  --caller-workflow evidence.yml

Those expectations are unreachable by construction:

* verdict.yml is triggered by `workflow_run`, so its own token carries
  `event_name=workflow_run` and `workflow_ref=.../verdict.yml@...`, which can
  never equal the audited pull_request run's `refs/pull/<n>/merge` +
  `evidence.yml` identity; and
* the bundle's token slot used to be *overwritten* by this job's token before
  being verified, so the audited run's token was never the thing under test.

Hence every verdict run failed with `OIDC repository/ref/event mismatch` no
matter what the artifact contained. These tests pin the fixed contract: the
presented token is verified against the presenting job's own identity, and the
link to the audited run is asserted from the artifact's recorded claims.

The signature round-trip is signed by `node` (no third-party Python crypto
dependency, and the verifier is JS anyway).
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(repo_root() / "scripts"))

from inspect_artifact import inspect

REPO = "x/y"
AUDITED_REF = "refs/pull/7/merge"
AUDITED_RUN = "4242"
AUDITED_SHA = "a" * 40
SELF_REF = "refs/heads/main"
SELF_RUN = "5151"
KID = "test-kid"

_SIGNER = """
const crypto = require("node:crypto");
const fs = require("node:fs");
const [keyPath, payloadPath, outPath] = process.argv.slice(2);
const { privateKey, publicKey } = crypto.generateKeyPairSync("rsa", { modulusLength: 2048 });
fs.writeFileSync(keyPath, privateKey.export({ type: "pkcs8", format: "pem" }));
const jwk = publicKey.export({ format: "jwk" });
const signing = fs.readFileSync(payloadPath, "utf8");
const sig = crypto.sign("RSA-SHA256", Buffer.from(signing, "ascii"), privateKey);
const token = signing + "." + sig.toString("base64url");
fs.writeFileSync(outPath, JSON.stringify({
  token,
  jwks: { keys: [{ ...jwk, kid: process.env.KID, alg: "RS256", use: "sig" }] },
}));
"""


def _b64(obj: dict) -> str:
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _bundle(**claims) -> dict:
    recorded = {
        "issuer": "https://token.actions.githubusercontent.com",
        "subject": f"repo:{REPO}:ref:{AUDITED_REF}",
        "repo_id": "1",
        "run_id": AUDITED_RUN,
        "attempt": 1,
        "workflow_ref": f"{REPO}/.github/workflows/evidence.yml@{AUDITED_REF}",
        "ref": AUDITED_REF,
        "event_name": "pull_request",
        "sha": AUDITED_SHA,
        "repository": REPO,
    }
    recorded.update(claims)
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "repo": REPO,
        "subject": {"head_sha": AUDITED_SHA},
        "ci_oidc": {"verified": False, "claimed": recorded},
    }


def _self_claims(**overrides) -> dict:
    now = int(time.time())
    claims = {
        "aud": "change-harness",
        "exp": now + 600,
        "nbf": now - 10,
        "iat": now - 10,
        "sub": f"repo:{REPO}:ref:{SELF_REF}",
        "repository": REPO,
        "repository_id": "1",
        "ref": SELF_REF,
        "event_name": "workflow_run",
        "run_id": SELF_RUN,
        "run_attempt": 1,
        "workflow_ref": f"{REPO}/.github/workflows/verdict.yml@{SELF_REF}",
        "job_workflow_ref": f"{REPO}/.github/workflows/verdict.yml@{SELF_REF}",
        "sha": "b" * 40,
    }
    claims.update(overrides)
    return claims


class VerdictOidcBindingTests(unittest.TestCase):
    """Drives a private copy of gate/github/verify_oidc.mjs over a real signed JWKS."""

    VERIFIER = repo_root() / "gate" / "github" / "verify_oidc.mjs"
    PRODUCTION_ISSUER = "https://token.actions.githubusercontent.com"

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.jwks_dir = self.root / ".well-known"
        self.jwks_dir.mkdir()
        # written here so the server never needs a restart after signing
        (self.jwks_dir / "jwks").write_text('{"keys": []}', encoding="utf-8")
        handler = partial(_QuietHandler, directory=str(self.root))
        self.server = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.issuer = f"http://127.0.0.1:{self.server.server_address[1]}"
        # verify_oidc.mjs is a digest-pinned gate input (gate_scripts_digest).
        # Rewriting it in place depended on addCleanup to put it back: a killed,
        # timed-out or parallel run could leave the local test issuer inside the
        # production verifier, and even a clean run transiently drifts every
        # live_pins / check_trust_policy check other agents make in this same
        # checkout. Work on a private copy in the temp dir instead, so cleanup
        # is just the TemporaryDirectory and the worktree is never mutated.
        src = self.VERIFIER.read_text(encoding="utf-8")
        self.assertIn(self.PRODUCTION_ISSUER, src)
        self.verifier = self.root / "verify_oidc.mjs"
        self.verifier.write_text(
            src.replace(self.PRODUCTION_ISSUER, self.issuer),
            encoding="utf-8",
        )

    # -- helpers -----------------------------------------------------------
    def _sign(self, claims: dict) -> str:
        payload = _b64(claims)
        signing = f"{_b64({'alg': 'RS256', 'typ': 'JWT', 'kid': KID})}.{payload}"
        script = self.root / "sign.js"
        script.write_text(_SIGNER, encoding="utf-8")
        payload_file = self.root / "payload.txt"
        payload_file.write_text(signing, encoding="utf-8")
        out = self.root / "signed.json"
        result = subprocess.run(
            ["node", str(script), str(self.root / "key.pem"), str(payload_file), str(out)],
            capture_output=True,
            text=True,
            env={**os.environ, "KID": KID},
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        signed = json.loads(out.read_text(encoding="utf-8"))
        (self.jwks_dir / "jwks").write_text(json.dumps(signed["jwks"]), encoding="utf-8")
        return signed["token"]

    def _token(self, **overrides) -> str:
        return self._sign({"iss": self.issuer, **_self_claims(**overrides)})

    def _inspect(self, bundle: dict, token: str, **kwargs):
        zip_path = self.root / "artifact.zip"
        with zipfile.ZipFile(zip_path, "w") as archive:
            archive.writestr("evidence-raw.json", json.dumps(bundle))
        token_file = self.root / "oidc.jwt"
        token_file.write_text(token, encoding="utf-8")
        defaults = dict(
            oidc_verifier=self.verifier,
            repo=REPO,
            ref=SELF_REF,
            run_id=SELF_RUN,
            caller_workflow="verdict.yml",
            self_run=True,
            audited_run_id=AUDITED_RUN,
            audited_ref=AUDITED_REF,
            audited_workflow="evidence.yml",
        )
        defaults.update(kwargs)
        return inspect(zip_path, out=None, oidc_token_file=token_file, **defaults)

    # -- tests -------------------------------------------------------------
    def test_self_run_token_is_bound_to_verdict_identity(self) -> None:
        result = self._inspect(_bundle(), self._token())
        self.assertTrue(result["ci_oidc"]["verified"])
        self.assertEqual(
            result["ci_oidc"]["workflow_ref"], f"{REPO}/.github/workflows/verdict.yml@{SELF_REF}"
        )
        self.assertEqual(result["ci_oidc"]["run_id"], SELF_RUN)
        self.assertNotIn("token", result["ci_oidc"])

    def test_audited_run_is_recorded_separately_and_unverified(self) -> None:
        result = self._inspect(_bundle(), self._token())
        self.assertEqual(result["audited"]["run_id"], AUDITED_RUN)
        self.assertEqual(result["audited"]["ref"], AUDITED_REF)
        self.assertIs(result["audited"]["verified"], False)

    def test_audited_ref_mismatch_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            self._inspect(_bundle(ref="refs/pull/8/merge"), self._token())

    def test_audited_run_mismatch_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            self._inspect(_bundle(run_id="4243"), self._token())

    def test_audited_workflow_mismatch_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            self._inspect(
                _bundle(workflow_ref=f"{REPO}/.github/workflows/other.yml@{AUDITED_REF}"),
                self._token(),
            )

    def test_audited_sha_mismatch_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            self._inspect(_bundle(sha="c" * 40), self._token())

    def test_artifact_token_cannot_stand_in_for_the_presented_token(self) -> None:
        # A forged token shipped inside the bundle must be ignored, never used.
        bundle = _bundle()
        bundle["ci_oidc"]["token"] = "forged.payload.sig"
        result = self._inspect(bundle, self._token())
        self.assertTrue(result["ci_oidc"]["verified"])

    def test_missing_audited_claims_is_rejected(self) -> None:
        bundle = {"schema": "change-harness/evidence-bundle/v0.1", "repo": REPO, "ci_oidc": {}}
        with self.assertRaises(SystemExit):
            self._inspect(bundle, self._token())

    def test_evidence_shaped_token_cannot_pass_verdict_context(self) -> None:
        # Regression guard for the old design: the audited run's identity was
        # handed to a verifier that requires the presenting run's identity.
        token = self._token(
            ref=AUDITED_REF,
            event_name="pull_request",
            workflow_ref=f"{REPO}/.github/workflows/evidence.yml@{AUDITED_REF}",
            job_workflow_ref=f"{REPO}/.github/workflows/evidence.yml@{AUDITED_REF}",
        )
        with self.assertRaises(SystemExit):
            self._inspect(_bundle(), token)

    def test_bad_signature_is_rejected(self) -> None:
        head, payload, _sig = self._token().split(".")
        with self.assertRaises(SystemExit):
            self._inspect(_bundle(), f"{head}.{payload}.{_b64({'x': 1})}")

    def test_private_verifier_copy_points_at_the_local_issuer(self) -> None:
        text = self.verifier.read_text(encoding="utf-8")
        self.assertIn(self.issuer, text)
        self.assertNotIn(self.PRODUCTION_ISSUER, text)

    def test_pinned_verifier_is_never_rewritten_in_place(self) -> None:
        # Regression guard: the gate verifier is a digest-pinned input. A test
        # must neither leave nor transiently put a local issuer in the checkout.
        # Read after setUp on purpose: if setUp ever rewrote the pinned file,
        # the local issuer would already be present here and the check fails.
        before = self.VERIFIER.read_text(encoding="utf-8")
        self.assertIn(self.PRODUCTION_ISSUER, before)
        self.assertNotIn(self.issuer, before)
        self._inspect(_bundle(), self._token())
        self.assertEqual(self.VERIFIER.read_text(encoding="utf-8"), before)


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args) -> None:  # keep test output clean
        return

    def translate_path(self, path: str) -> str:
        # SimpleHTTPRequestHandler honours a Content-Type HTTP header when it
        # auto-removes a dotfile component; base HTTP clients send none, so
        # `/.well-known/jwks` 404s. Resolve under the directory directly.
        rel = path.split("?", 1)[0].lstrip("/")
        return str(Path(self.directory) / rel)


if __name__ == "__main__":
    unittest.main()
