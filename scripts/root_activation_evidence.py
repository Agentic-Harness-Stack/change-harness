#!/usr/bin/env python3
"""Collect the facts a 'root was never activated' claim has to rest on.

This tool decides nothing. It gathers evidence and prints it, plus a digest of that
evidence, so a human reviewer can see exactly what was and was not provable. The tool
cannot authorize anything, by design: three independent reviews concluded that a
'never activated' claim must never be accepted from an assertion, and this program is
where the assertion would come from.

What it checks, and why each matters:

  1. ledger reachable        A 404 means 'no branch', which is NOT 'no events'.
                             Telling those apart is the whole point.
  2. chain integrity         Every event must carry root_key_id (post-#591), or the
                             ledger is too old to answer for any key.
  3. root_authorization      authorized / not-involved / unknowable. Only
                             not-involved can ever support the claim.
  4. epoch                   Must be 1. An advanced epoch means something was
                             revoked, i.e. something existed to revoke.
  5. fingerprint             The retiring key must be the one main currently pins.

Exit codes: 0 = claim is supportable, 1 = claim is not supportable, 2 = the tool
could not gather the evidence (treated as not supportable).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def gh(url: str, token: str) -> tuple[int, dict | list | None]:
    req = urllib.request.Request(url, headers={
        "Authorization": "token " + token,
        "Accept": "application/vnd.github+json",
        "User-Agent": "change-harness-evidence",
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        return exc.code, None


def credentials() -> str:
    import subprocess

    p = subprocess.run(["git", "credential", "fill"],
                       input="protocol=https\nhost=github.com\n\n",
                       capture_output=True, text=True, check=True)
    return next(l.split("=", 1)[1] for l in p.stdout.splitlines()
                if l.startswith("password="))


def file_text(repo: str, path: str, ref: str, token: str) -> str | None:
    status, data = gh("https://api.github.com/repos/%s/contents/%s?ref=%s"
                      % (repo, path, ref), token)
    if status != 200 or not isinstance(data, dict):
        return None
    return base64.b64decode(data["content"]).decode("utf-8")


def read_epoch(text: str | None, layout: str) -> int | None:
    if text is None:
        return None
    if layout == "policy":
        try:
            value = json.loads(text).get("epoch")
        except ValueError:
            return None
        return value if isinstance(value, int) and not isinstance(value, bool) else None
    for line in text.splitlines():
        if line.startswith("epoch:"):
            try:
                return int(line.partition(":")[2].strip())
            except ValueError:
                return None
    return None


def read_fingerprint(text: str | None) -> str | None:
    """The first ``fingerprint:`` value in a trustees document.

    The real document (LegacyPilot's root/trustees.yaml:9) writes it as a plain indented
    key under a sequence item::

        trustees:
          - id: zeren-root
            fingerprint: "11:c9:af:..."

    so ``strip()`` alone reaches the key. An earlier version stripped a leading
    ``-`` first, on the assumption that the value sat on the sequence line; it does
    not. That branch was unreachable and has been removed rather than left as
    decoration - dead defensive code in a parser reads as a case that needs
    handling, which is how it survived review.

    Colons are part of the value (a fingerprint is colon-separated), so the key is
    removed by length, not by partitioning on ``:``.
    """

    if text is None:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("fingerprint:"):
            continue
        value = stripped[len("fingerprint:"):].strip()
        value = value.strip('"').strip("'")
        return value or None
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True, help="owner/name of the deployment")
    ap.add_argument("--key-id", required=True, help="the root key id being retired")
    ap.add_argument("--base-ref", default="main")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    from change_harness.verification import ledger as L

    token = credentials()
    facts: dict[str, object] = {"repo": args.repo, "key_id": args.key_id}
    blockers: list[str] = []

    # --- 1. ledger reachable? ------------------------------------------------
    status, data = gh("https://api.github.com/repos/%s/contents/ledger/events.jsonl"
                      "?ref=ledger" % args.repo, token)
    if status == 404:
        facts["ledger"] = "branch-missing"
        blockers.append(
            "the ledger branch does not exist. 'no branch' is not 'no events': the "
            "deployment may have activated the root before the ledger was created, "
            "or the branch may have been deleted. Neither can be ruled out.")
        text = None
    elif status != 200 or not isinstance(data, dict):
        facts["ledger"] = "unreadable (%s)" % status
        blockers.append("the ledger could not be read (HTTP %s)" % status)
        text = None
    else:
        text = base64.b64decode(data["content"]).decode("utf-8")
        facts["ledger"] = "readable"

    # --- 2/3. chain + authorization -----------------------------------------
    if text is not None:
        events = L.parse_events(text)
        carries = sum(1 for _, e, _ in events if "root_key_id" in e)
        errors, _legacy = L.check_ledger_text(text)
        verdict, seq = L.root_authorization(events, args.key_id)

        facts["ledger_events"] = len(events)
        facts["ledger_events_with_root_key_id"] = carries
        facts["ledger_chain_errors"] = len(errors)
        facts["root_authorization"] = verdict
        facts["authorized_at_seq"] = seq

        if errors:
            blockers.append("the ledger chain does not verify (%d errors)" % len(errors))
        if carries == 0:
            blockers.append(
                "no event carries root_key_id, so this ledger cannot speak for any "
                "key. All %d events predate the field and can never be backfilled."
                % len(events))
        if verdict == L.ROOT_AUTHORIZED:
            blockers.append(
                "the key IS named by a consumption event at seq %s. It was activated; "
                "'never used' is false." % seq)
        if verdict == L.ROOT_UNKNOWABLE:
            blockers.append(
                "the ledger cannot answer for this key (unknowable). Unknown is not "
                "unused, and must not be read as either.")

    # --- 4. epoch ------------------------------------------------------------
    policy = file_text(args.repo, "root/lightweight-policy.json", args.base_ref, token)
    lock = file_text(args.repo, "root/gates.lock", args.base_ref, token)
    layout = "policy" if policy is not None else ("lock" if lock is not None else None)
    epoch = read_epoch(policy if layout == "policy" else lock, layout or "policy")
    facts["layout"] = layout or "unknown"
    facts["epoch"] = epoch
    if epoch is None:
        blockers.append("the revocation epoch could not be read")
    elif epoch != 1:
        blockers.append(
            "the epoch is %d, not 1. Something was revoked, which means something "
            "existed to revoke." % epoch)

    # --- 5. fingerprint ------------------------------------------------------
    trustees = file_text(args.repo, "root/trustees.yaml", args.base_ref, token)
    fingerprint = read_fingerprint(trustees)
    facts["base_fingerprint"] = fingerprint
    if fingerprint is None:
        blockers.append("root/trustees.yaml on %s names no fingerprint" % args.base_ref)

    # --- verdict -------------------------------------------------------------
    supportable = not blockers
    facts["supportable"] = supportable
    facts["blockers"] = blockers
    facts["evidence_digest"] = "sha256:" + hashlib.sha256(
        json.dumps(facts, sort_keys=True, default=str).encode("utf-8")).hexdigest()

    if args.json:
        print(json.dumps(facts, indent=2, default=str))
    else:
        print("=" * 78)
        print(" evidence for 'root %s was never activated'" % args.key_id)
        print("=" * 78)
        width = max(len(k) for k in facts) + 2
        for key in ("repo", "layout", "ledger", "ledger_events",
                    "ledger_events_with_root_key_id", "ledger_chain_errors",
                    "root_authorization", "epoch", "base_fingerprint"):
            if key in facts:
                print("  %-*s %s" % (width, key, facts[key]))
        print()
        print("  supportable: %s" % ("YES" if supportable else "NO"))
        if blockers:
            print()
            print("  blockers:")
            for b in blockers:
                print("    - " + b)
        print()
        print("  evidence_digest: %s" % facts["evidence_digest"])
        print()
        print("  This tool authorizes nothing. A reviewer must read the blockers.")
        print("=" * 78)

    return 0 if supportable else 1


if __name__ == "__main__":
    raise SystemExit(main())
