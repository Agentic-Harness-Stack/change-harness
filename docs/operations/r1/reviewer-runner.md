# Reviewer onboarding and user-owned runner

Status: candidate workflow. Scope: onboard the three reviewer seats, import one
public key per seat, check independence and registry readiness, and wire a
user-owned reviewer workflow that signs and uploads attestations. The wizard is
deterministic and offline: it uses no network, reads no private key, and never
root-signs anything.

The three seats are `primary_reviewer`, `adversarial_reviewer`, and
`contracts_reviewer`. A partial roster is allowed while onboarding; `status`
requires all three before it reports readiness.

## What the wizard owns

- `root/seat-roster.json`: the agent-to-seat roster.
- `root/reviewer-pubkeys/<agent>.pub`: one cosign public key per roster agent.
- `root/seat-registry.json`: an **unsigned** candidate written only on request.
- status output: seats, principals, key ids, independence dimensions, duplicate
  and waiver warnings, and candidate readiness.

It does **not** own reviewer execution, model credentials, runner capacity, or
root signing. Those stay with the reviewer owner and the offline root holder.

## Prerequisites

- Python 3.12 and this repository (or an installed `ch`) for the wizard.
- `cosign` on `PATH` for the CLI `--generate-key` path. The repository pins the
  supported version in `upstream/pins.yaml`; see
  `docs/operations/history/cosign-3.1.6-upgrade.md`.
- `openssl` on `PATH` for the local console per-seat keygen button (no cosign
  required for that path). If OpenSSL is unavailable, the UI fails closed with
  a Chinese error and writes nothing.
- `COSIGN_PASSWORD` exported for non-interactive key generation and for the
  reviewer signing job. Never pass a password as a command-line argument.
- A protected CI environment or protected variables for the reviewer private
  key, password, and any model-provider token. No secret belongs in a file that
  the repository tracks.

## Import an existing public key

Each reviewer generates its key pair in its own environment and ships only the
public half:

```bash
ch reviewer add \
  --root . \
  --agent primary-agent \
  --seat primary_reviewer \
  --principal agent:primary-agent \
  --vendor vendor-a \
  --model-family model-a \
  --framework framework-a \
  --context context-a \
  --public-key /secure/reviewer-keys/primary-agent.pub
```

`add` validates the file as a PEM/base64 DER **public** key, refuses anything
that looks like private-key material, copies the exact bytes to
`root/reviewer-pubkeys/<agent>.pub`, and writes the roster entry. The `key_id`
is the lowercase hex SHA-256 of those raw bytes, matching
`scripts/root_registry.py`.

Adding an existing agent requires `--force`. A duplicate seat, principal, or
`key_id` is refused even with `--force`. Use `--keys-dir` only when the public
keys live somewhere other than `root/reviewer-pubkeys`.

## Generate a key pair from the local console (local / self-hosted runners)

The local console Step 2 reviewer card is provider-agnostic and lets the user
choose an adapter/provider per seat (optional presets/templates such as
OpenClaw, Hermes, Kilo CLI, Kilo Cloud, WorkBuddy Managed Agent, custom; no
fixed vendor requirement):

1. **Local/self-hosted agent framework** (command): user selects/detects the
   agent command; model/API key are configured inside that agent and Change
   Harness does not ask for model endpoint/key.
2. **Vendor-managed agent API** (http-json): user authorizes/selects provider
   and supplies agent/workspace/enterprise identifiers + credential only via
   local secure input/keyring; model is vendor-managed and not a required user
   field.
3. **Optional raw-model API**: base URL + model + key; stateless model reviewer,
   not an agent framework, labeled lower-assurance/optional and not the default.

For a local/self-hosted runner seat, the card offers **“生成本机 reviewer 密钥”**:

- The backend invokes its internal OpenSSL helper to generate a fresh ECDSA
  P-256 key pair for that seat. Users do not install cosign for this path.
- The private key is written only to the local SecretStore (currently a 0600
  file fallback under the console state directory, outside the repository, with
  0700 directory permissions). It is never returned to the browser, logged in
  responses, written to repository files, or displayed in the UI.
- The response contains only `public_key`, `key_id`, and `status`; the UI fills
  the public-key field and shows
  `公钥已生成（私钥由本机 SecretStore 保管，不显示）`. Preview/confirm then
  writes only the reviewer plan, roster, and public key.
- For a remote runner / vendor-managed provider (`runner_location=remote`), the
  local keygen button is hidden and the page shows a non-secret invite/join
  handoff (`reviewer-join: ...`): the remote runner generates its own key and
  returns only the `.pub` public key; the adopter never receives the private
  key.
- If the seat already has a published public key or a local key, generation is
  refused until the operator explicitly confirms replace/rotation; generated
  key material must be unique per seat. Missing/invalid OpenSSL fails closed.
- Metadata such as vendor/model_family/framework/context/signing is derived from
  provider presets or folded into advanced settings rather than forced on
  users. Existing `.pub` paste/file import remains available as a public-key
  fallback; the page still never accepts private keys, passphrases, or provider
  tokens in the plan form. Credential secure input/keyring and raw-model
  endpoint/model persistence remain follow-up adapter work outside this slice.

## Generate a key pair outside the repository

`--generate-key` takes a prefix, not a `.pub` path:

```bash
read -rsp 'cosign password: ' COSIGN_PASSWORD
export COSIGN_PASSWORD
ch reviewer add \
  --root . \
  --agent adversarial-agent \
  --seat adversarial_reviewer \
  --principal agent:adversarial-agent \
  --vendor vendor-b \
  --model-family model-b \
  --framework framework-b \
  --context context-b \
  --generate-key /secure/reviewer-keys/adversarial-agent
unset COSIGN_PASSWORD
```

The wizard invokes:

```text
cosign generate-key-pair --output-key-prefix /secure/reviewer-keys/adversarial-agent
```

It requires `COSIGN_PASSWORD`, refuses a prefix inside the repository or inside
the public-key directory, and copies only `<prefix>.pub`. The encrypted
`<prefix>.key` stays outside the checkout. Do not copy, commit, log, or paste it
into an agent context; the reviewer workflow materializes it at run time from a
protected environment secret.

## Check the seats

```bash
ch reviewer status --root . --json
```

Exit `0` means all three seats are present and valid: unique seats,
principals, and key ids; a readable public key per agent; and no unwaived shared
independence dimension. Exit `1` means the roster is incomplete or invalid. The
JSON document includes:

- `seats`: the three seats in canonical order, each with `agent`, `principal`,
  `vendor`, `model_family`, `framework`, `context`, `key_id`, and per-seat
  errors;
- `missing_seats`, `duplicate_seats`, `duplicate_principals`,
  `duplicate_key_ids`, and `unknown_seats`;
- `independence.duplicates`: every shared vendor/model/family/framework/context
  value, the seats sharing it, and whether a policy waiver covers it;
- `registry_candidate`: readiness, path, whether a registry already exists, and
  whether that registry is signed.

Independence follows `change_harness.review.reviewer_config.INDEPENDENCE_DIMENSIONS`:
`vendor`, `model_family`, `framework`, and `context`. A duplicate dimension is
invalid unless the `R3` rule in `root/review-policy.json` lists it under
`waivers`; a waived duplicate is reported as a warning, not silently dropped.

## Registry candidate and root signing

The wizard never produces authority. When all three seats are valid, an
operator may ask for the unsigned candidate:

```bash
ch reviewer status --root . --json --write-registry
```

This runs the existing `scripts/root_registry.py` with the roster and public-key
directory and writes `root/seat-registry.json`. It refuses to overwrite a signed
registry, and refuses a differing unsigned candidate without `--force`. The
candidate contains no signature and no private key material.

Promotion remains the manual offline path in
`docs/operations/root/root-registry.md` and `docs/operations/r1/r1-ceremony.md`:

1. Root reviews the roster, public keys, and key ids.
2. Root signs the registry with the offline root key, using
   `scripts/root_sign_registry.py`.
3. The signed registry, bundle, digest, and trust-policy pin go through the
   normal C0/root path.

An unsigned candidate is not a live registry. Do not sign it on a networked
host and do not describe it as admission evidence.

## Plan the three seats before enrollment

Keep the seat plan secret-free and offline:

```bash
ch reviewer setup --root . --plan reviewer-plan.json
# writes .change-harness/reviewer-plan.json and prints per-seat handoff commands
```

The plan names each seat, owner, agent, principal, execution shape, signing mode,
and independence dimensions. It must not contain a private key, token, password,
API key, or credential. `--no-write` renders the handoff without writing the
local plan. The plan is not a registry and grants no authority.

## Live connector ports

For a real runner, use `LiveCommandReviewerConnector` instead of the fixture
connector. It runs the configured reviewer command, parses structured findings,
and calls an injected content signer for the exact attestation bytes. For root
operations, `CustodyRootSigner` wraps an injected root-custody store and exposes
only the public key.

Both adapters are structural ports: the repository supplies the command,
signer, and custody store; neither adapter embeds a private key or a live
credential. The fixture-only adapters remain for tests and local demos and must
not be used for a live seat.

## Fixture test before root signing

After all three public keys are registered, run the command adapter against the
deterministic fixture before requesting a registry candidate:

```bash
ch reviewer test --root . --seat adversarial_reviewer \
  --command './scripts/review-workbuddy.sh'
ch reviewer status --root . --check
```

The command receives `CH_REVIEW_*` variables (repo, change id, base/head/tree,
policy/evidence digests, public key, key id, output paths, and the fixture diff).
It must write:

- `reviewer-output/findings.json` with the `reviewer-result/v0.1` shape;
- `reviewer-output/attestation.json`, using the same `agent_attest.py` producer
  and the reviewer key.

For an HTTP/JSON reviewer that returns both findings and a signed attestation,
use the external-signer form:

```bash
ch reviewer test --root . --seat adversarial_reviewer \
  --url "$WORKBUDDY_REVIEW_URL" \
  --token-env WORKBUDDY_API_KEY
```

The endpoint receives the fixture repo/base/head/tree/policy/evidence and
reviewer metadata, and must return:

```json
{
  "findings": { "schema": "change-harness/reviewer-result/v0.1", "...": "..." },
  "attestation": { "envelope": { "payloadType": "...", "payload": "...", "signatures": [] } }
}
```

The HTTP adapter is an external-signer mode: the endpoint owns the signing key.
The tool only validates the returned findings and DSSE envelope; it never sends
a private key. A command wrapper is still the fallback for a service that only
returns findings.

For a human reviewer or any producer that already has a signed attestation,
use the import-attestation form:

```bash
ch reviewer test --root . --seat adversarial_reviewer \
  --attestation ./reviewer-output/adversarial_reviewer.attestation.json \
  --findings ./reviewer-output/adversarial_reviewer.findings.json
```

The human path is not a browser/WeChat authority: the human reviews the exact
diff, runs `scripts/agent_attest.py` with their own key, and supplies the two
files. The tool validates the same binding, statement, signature, key id, and
expiry as the command and HTTP paths.

The test verifies the findings binding, the attestation statement, the DSSE
signature, and the registered key id. It writes only local
`.change-harness/state/reviewer-tests.json`; that file is test-only, is ignored
by git, and is never admission evidence or a registry input.

`ch reviewer status --check` exits 0 only when every required seat has a
root-signed registry entry and a passed live canary. Without `--check`, the
existing status command still reports roster/registry readiness separately.
The command, HTTP/JSON, human, and import-attestation paths are implemented as
fixture tests; live canary remains target.

## User-owned reviewer runner

There is no managed reviewer pool. The reviewer owner supplies the runner,
model/provider credentials, and the token/cost budget. A typical setup is one
self-hosted runner per seat, or one runner with three protected environments
and seat-specific variables. The runner executes the reviewer agent against the
PR head, accepts only structured findings (JSON/SARIF), maps the reviewer
decision to `APPROVE`/`REJECT`, and signs one attestation per seat.

Cost and token ownership stay explicit:

- the model/provider token belongs to the reviewer owner, not the consumer repo;
- the runner minutes and queue cost belong to the reviewer owner;
- the `COSIGN_PASSWORD` and private key belong to the reviewer seat and are
  scoped to the protected environment that runs that seat;
- the consumer repo receives only the public key, the attestation artifacts,
  and the resulting verdict.

Templates are provided as starting points, not active workflows:

- `templates/hosts/reviewers/github-reviewer.yml`
- `templates/hosts/reviewers/gitlab-reviewer.yml`
- [WorkBuddy Managed Agents bridge](../../../examples/community/workbuddy/README.md) — community example, not a product-supported adapter
  — the headless OpenAPI + ACP recipe (findings only; the runner still signs)

Copy one into the consumer repository's CI configuration, replace the
placeholders, and keep the key/password in a protected environment. The
templates do not contain secrets. They assume the reviewer command writes
structured findings and that the signed attestation is uploaded as an artifact
for the verdict path to consume.

### GitHub protection checklist

- Trigger on `pull_request` for the PR head, never `pull_request_target`.
- Use a protected `environment` for each seat or one reviewer environment with
  required reviewers.
- Store the cosign private key and `COSIGN_PASSWORD` as environment secrets.
- Keep `permissions: contents: read`; add only what the upload needs.
- Run the reviewer command from the checked-out head, not from a branch the PR
  can rewrite.
- Upload the attestation JSON and the structured findings as artifacts; do not
  publish a required check from an untrusted runner.

### GitLab protection checklist

- Trigger on `merge_request_event`.
- Use a protected environment and protected/masked CI variables.
- Keep the private key in a protected variable or an external secret manager;
  materialize it only in the job workspace outside the checkout.
- Keep artifacts for the attestation JSON and findings.
- Do not mark the reviewer job as a deploy or give it repository write access.

## Failure handling

| Symptom | Meaning |
|---|---|
| `duplicate seat` / `duplicate principal` | The roster already binds that seat or principal to another agent. Reassign the agent, do not force. |
| `duplicate key_id` | Two agents share the same public-key bytes. Generate or import a distinct key per seat. |
| `refusing private-key material` | The imported file is a private key or an encrypted cosign key. Import the `.pub` only. |
| `COSIGN_PASSWORD is required` | Export the password in the environment; the wizard never prompts. |
| `cosign executable not found` | Install the pinned cosign version or pass `--cosign`. |
| status exit `1` with shared dimensions | Use independent vendor/model/framework/context values, or record an explicit `R3` waiver in the review policy. |
| `signed registry present` | The candidate path is already root-signed. Root must promote a new candidate through the offline ceremony; the wizard will not overwrite it. |

## Remaining gaps

- The wizard does not execute reviewer agents, provision runners, or manage
  model credentials.
- There is no managed reviewer pool, hosted key custody, or automatic remote key
  rotation; each seat owner keeps and rotates its own key outside the repo.
- The wizard does not root-sign, pin, or publish the registry candidate.
- The templates are not active workflows and may need adaptation to the
  consumer's runner labels, reviewer command, and cosign version. Verify the
  exact `sign-blob` flags against the pinned cosign release before enabling
  them.
- Reviewer output must remain structured (JSON/SARIF). Prose PR comments are UX
  only and never authority.
