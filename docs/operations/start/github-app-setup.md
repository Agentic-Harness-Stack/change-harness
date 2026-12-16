# Creating the adjudicator and merger GitHub Apps

Status: **current, manual**. Two Apps must exist before a repository can
admit a change. This page covers the only step in onboarding that GitHub
does not let you automate: the platform has no API to install an App onto a
repository, so a human must click through the install for each App.

Budget **10–15 minutes** for both Apps, plus the two install clicks.

> **This is an operator task.** Do not run it from an agent session. The
> values produced here are signing and merge credentials; ADR 0006 puts them
> outside the agent boundary. See [bootstrap.md](bootstrap.md) for the
> separation between `ch bootstrap` (a consumer repository's own scaffold,
> agent-safe) and `scripts/bootstrap.py` (this secret provisioning, operator
> only).

## Why there are two

| App | Holds | Must not hold |
|---|---|---|
| **adjudicator** | `checks: write` on the consumer repository | `contents: write`, or the ability to merge |
| **merger** | `contents: write` and the merge call | `checks: write`, or the ability to produce a verdict |

Keeping them separate is what makes the verdict trustworthy: the identity that
decides whether a change may land is not the identity that lands it. Collapsing
them into one App would let a compromised agent write its own passing verdict
and then merge on it, with only one identity in the audit log — see
`docs/adr/0002-agent-native-authority.md` and
`docs/adr/0009-author-agnostic-admission.md`.

## Create the adjudicator App

1. Open `https://github.com/settings/apps/new` (your user) or
   `https://github.com/organizations/<org>/settings/apps/new` (an org).
2. Fill in:

   | Field | Value |
   |---|---|
   | GitHub App name | `<repo>-change-harness-adjudicator` |
   | Homepage URL | your repository URL |
   | Webhook | **uncheck Active** — this project does not receive webhooks |
   | Repository permissions → Checks | **Read and write** |
   | Repository permissions → Contents | **Read-only** |
   | Repository permissions → Pull requests | **Read-only** |
   | Repository permissions → Metadata | Read-only (mandatory) |
   | Where can this app be installed? | Only on this account |

   Leave every other permission at **No access**. Least privilege is the point;
   the adjudicator should not be able to change a file even if it wanted to.

3. Click **Create GitHub App**.
4. On the App's settings page, note **App ID** (a number, not the client ID).
5. Scroll to **Private keys** → **Generate a private key**. A `.pem` file
   downloads. This is the only copy; GitHub does not show it again.
6. Scroll to **Install App** → choose the account → **Install** → select
   **Only select repositories** → pick the consumer repository → **Install**.
7. The URL after install ends in `/installations/<number>`. That number is the
   **installation ID**.

You now have three values for the adjudicator:

```
APP_ID              the number from step 4
INSTALLATION_ID     the number from step 7
APP_PRIVATE_KEY     the contents of the .pem from step 5
```

## Create the merger App

Repeat the same seven steps with these differences:

| Field | Value |
|---|---|
| GitHub App name | `<repo>-change-harness-merger` |
| Repository permissions → Checks | **No access** |
| Repository permissions → Contents | **Read and write** |
| Repository permissions → Pull requests | **Read and write** |
| Repository permissions → Metadata | Read-only (mandatory) |

Everything else stays at **No access**.

## Store the six values as environment secrets

Two Apps × three values. Put them in the `admission` environment, not in
repository-wide secrets, and limit the environment to the `main` branch — the
runbook for that is [bootstrap.md](bootstrap.md).

| Secret | From |
|---|---|
| `CHANGE_HARNESS_APP_ID` | adjudicator, step 4 |
| `CHANGE_HARNESS_INSTALLATION_ID` | adjudicator, step 7 |
| `CHANGE_HARNESS_APP_PRIVATE_KEY` | adjudicator, step 5 |
| `CHANGE_HARNESS_MERGER_APP_ID` | merger, step 4 |
| `CHANGE_HARNESS_MERGER_INSTALLATION_ID` | merger, step 7 |
| `CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY` | merger, step 5 |

The remaining four of the ten secrets (evidence and permit signing keys) are
generated locally, not by GitHub. `bootstrap.md` lists all ten and is the
authoritative source. After both Apps are created through the local console
wizard, the backend can preview/confirm syncing these environment secrets from
the local SecretStore using the existing local `gh` credential; it reports any
missing evidence/permit signing names instead of inventing them, and existing
`scripts/bootstrap.py` remains the operator path for missing values and
repository-secret cleanup. See `bootstrap.md` and
[identity-provisioner.md](../../design/hosts/identity-provisioner.md).

The merger job receives the adjudicator's `CHANGE_HARNESS_APP_ID` and
`CHANGE_HARNESS_INSTALLATION_ID` as expected provenance (`app_id`,
`installation_id`) and refuses a `change-harness/verdict` check owned by any
other App/installation, a check with no external binding, or an unsigned
permit/report. Do not substitute the merger App's own id for these values.
Shadow previews publish `change-harness/shadow` with `neutral`; they are not
accepted as a verdict.

## Verify before moving on

There is **no automated check that an App exists, is installed, or carries the
right permissions** at this HEAD. `ch doctor` reads `root/apps.yaml` to confirm
it carries no leftover factory placeholders. With a token it contacts GitHub for
the admission environment, branch policy, and secret names; it never validates
the App installation.

So verify this step by hand, once per App:

| Check | How |
|---|---|
| App exists with the right permissions | Open the App's settings page and compare against the table above |
| App is installed on the repository | Open the App's **Install App** page; the repository should show as installed |
| Private key is the one you uploaded | `openssl rsa -in key.pem -pubout` and compare to the public half the signing tool reports |

Record both App IDs and both installation IDs in `root/apps.yaml`. Run
`scripts/init_consumer_root.py` first if that file does not exist yet; it
scaffolds `root/apps.yaml` from `root/apps.example.yaml` with placeholders you
replace.

If you skip this and move on, the first symptom is a `verdict` check-run that
never appears — the adjudicator has no installation to report into. That is a
slower way to learn the same thing.

## Backend manifest helper and local console flow

`change_harness.hosts.github_identity` can generate the prefilled manifest for
each role and exchange the create callback for the App ID, private key, client
secret, and webhook secret. It stores the material through an injected secret
store and returns only secret references. The local console wizard consumes
this helper through the loopback callback and local SecretStore; it never asks
the browser for App IDs, installation IDs, private keys, or tokens.

The helper still stops before installation. It returns status `created` with
the App install URL, and the same two install clicks above remain a human
action. Permission verification also needs the signer/installation-token
inspector from ADR 0044; without it the result stays `installed`, not
`verified`. The console backend also exposes a preview/confirm path for syncing
the `admission` environment secrets from the local SecretStore through the
local `gh` credential; see
[identity-provisioner.md](../../design/hosts/identity-provisioner.md) and
[ADR 0051](../../adr/0051-host-identity-provisioner.md).

## What this step cannot be automated to

GitHub exposes `GET /app/installations` to list installs and
`GET /app/installations/{id}` to read one, but **there is no endpoint that
installs an App onto a repository**. `POST /app-manifests/{code}/conversions`
returns `id`, `pem`, `webhook_secret`, and `client_secret`, and returns no
installation. The two install clicks above are a platform constraint, not a gap
in this project.

If you are onboarding many repositories and the clicking becomes the bottleneck,
the options are an organisation-wide install with **All repositories** selected
(one install, many repos) or a manifest-flow helper that still leaves the install
click to a human. Neither removes the click.
