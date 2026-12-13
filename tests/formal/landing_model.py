"""Bounded executable model of landing authorization.

This is a design-assurance model, not production code. It explores a small
state space to check the invariants in docs/design/design-contract.md and
docs/design/admission/landing-authority.md:

- one live permit per subject-only landing object;
- authorization at LEASE_ACQUIRED, not after merge;
- CONSUMED only after a forge-confirmed landing;
- takeover only after the lease deadline with a higher fence;
- freeze invalidates permits from older freeze_seq and blocks new work;
- SUPERSEDED reissue only for an unexpired, unchanged subject;
- checkpoint sequence never moves backwards.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field


class ActionError(Exception):
    """A modelled action is refused with a stable reason code."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


@dataclass(frozen=True)
class Subject:
    repo: str
    base: str
    head: str
    candidate: str
    policy: str

    def object_id(self) -> str:
        payload = {
            "repo": self.repo,
            "base": self.base,
            "head": self.head,
            "candidate": self.candidate,
            "policy": self.policy,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class Permit:
    permit_id: str
    object_id: str
    subject: Subject
    status: str = "active"  # active|superseded|consumed|invalidated
    freeze_seq: int = 0
    expires_at: int = 0
    attempt: int = 0
    fence: int = 0


@dataclass
class Lease:
    object_id: str
    permit_id: str
    owner: str
    attempt: int
    fence: int
    deadline: int


@dataclass
class State:
    now: int = 0
    freeze_seq: int = 0
    frozen: bool = False
    epoch: int = 1
    checkpoint_seq: int = 0
    ledger_checkpoint_seq: int = 0
    ledger_checkpoint_digest: str = "sha256:genesis"
    checkpoint_history: dict[int, str] = field(default_factory=lambda: {0: "sha256:genesis"})
    root_anchor_seq: int = 0
    root_anchor_digest: str = "sha256:genesis"
    subjects: dict[str, Subject] = field(default_factory=dict)
    permits: dict[str, Permit] = field(default_factory=dict)
    leases: dict[str, Lease] = field(default_factory=dict)
    landed: dict[str, str] = field(default_factory=dict)
    consumed: dict[str, str] = field(default_factory=dict)
    incidents: set[str] = field(default_factory=set)
    events: list[tuple] = field(default_factory=list)
    next_permit: int = 1

    def clone(self) -> "State":
        return copy.deepcopy(self)

    # ----- actions -----------------------------------------------------
    def issue(self, subject: Subject, *, ttl: int = 10) -> Permit:
        if self.frozen:
            raise ActionError("FROZEN")
        object_id = subject.object_id()
        if any(
            permit.object_id == object_id and permit.status == "active"
            for permit in self.permits.values()
        ):
            raise ActionError("ONE_LIVE_PERMIT")
        permit = Permit(
            permit_id=f"permit-{self.next_permit}",
            object_id=object_id,
            subject=subject,
            freeze_seq=self.freeze_seq,
            expires_at=self.now + ttl,
        )
        self.next_permit += 1
        self.permits[permit.permit_id] = permit
        self.subjects[object_id] = subject
        self.events.append(("PERMIT_ISSUED", permit.permit_id, object_id))
        return permit

    def _active(self, permit_id: str) -> Permit:
        permit = self.permits.get(permit_id)
        if permit is None or permit.status != "active":
            raise ActionError("PERMIT_NOT_ACTIVE")
        if self.now >= permit.expires_at:
            permit.status = "invalidated"
            self.leases.pop(permit.object_id, None)
            raise ActionError("PERMIT_EXPIRED")
        if permit.freeze_seq != self.freeze_seq:
            permit.status = "invalidated"
            self.leases.pop(permit.object_id, None)
            raise ActionError("STALE_FREEZE")
        return permit

    def acquire(self, permit_id: str, owner: str, *, lease_seconds: int = 5) -> Lease:
        permit = self._active(permit_id)
        if self.frozen:
            raise ActionError("FROZEN")
        if permit.object_id in self.landed:
            raise ActionError("ALREADY_LANDED")
        if permit.object_id in self.leases:
            raise ActionError("LEASE_EXISTS")
        lease = Lease(
            object_id=permit.object_id,
            permit_id=permit_id,
            owner=owner,
            attempt=1,
            fence=1,
            deadline=min(self.now + lease_seconds, permit.expires_at),
        )
        self.leases[permit.object_id] = lease
        permit.attempt = lease.attempt
        permit.fence = lease.fence
        self.events.append(("LEASE_ACQUIRED", permit_id, lease.attempt, lease.fence))
        return lease

    def takeover(self, permit_id: str, owner: str, *, lease_seconds: int = 5) -> Lease:
        permit = self._active(permit_id)
        if self.frozen:
            raise ActionError("FROZEN")
        lease = self.leases.get(permit.object_id)
        if lease is None:
            raise ActionError("NO_LEASE")
        if lease.permit_id != permit_id:
            raise ActionError("LEASE_PERMIT_MISMATCH")
        if self.now < lease.deadline:
            raise ActionError("LEASE_NOT_EXPIRED")
        new = Lease(
            object_id=lease.object_id,
            permit_id=permit_id,
            owner=owner,
            attempt=lease.attempt + 1,
            fence=lease.fence + 1,
            deadline=min(self.now + lease_seconds, permit.expires_at),
        )
        self.leases[permit.object_id] = new
        permit.attempt = new.attempt
        permit.fence = new.fence
        self.events.append(("LEASE_TAKEOVER", permit_id, new.attempt, new.fence))
        return new

    def land(self, permit_id: str, owner: str, tree: str) -> None:
        permit = self._active(permit_id)
        if self.frozen:
            raise ActionError("FROZEN")
        lease = self.leases.get(permit.object_id)
        if lease is None or lease.permit_id != permit_id:
            raise ActionError("NO_LEASE")
        if lease.owner != owner:
            raise ActionError("STALE_OWNER")
        if self.now > lease.deadline:
            raise ActionError("LEASE_EXPIRED")
        if tree != permit.subject.candidate:
            raise ActionError("WRONG_TREE")
        if permit.object_id in self.landed:
            raise ActionError("ALREADY_LANDED")
        self.landed[permit.object_id] = tree
        self.events.append(("LANDED", permit_id, tree))

    def consume(self, permit_id: str, owner: str) -> str:
        permit = self.permits.get(permit_id)
        if permit is None:
            raise ActionError("UNKNOWN_PERMIT")
        if permit_id in self.consumed:
            return "IDEMPOTENT"
        if permit.status != "active":
            raise ActionError("PERMIT_NOT_ACTIVE")
        if self.frozen:
            raise ActionError("FROZEN")
        landed = self.landed.get(permit.object_id)
        if landed is None:
            raise ActionError("NOT_LANDED")
        lease = self.leases.get(permit.object_id)
        if lease is None or lease.permit_id != permit_id or lease.owner != owner:
            raise ActionError("LEASE_MISMATCH")
        if landed != permit.subject.candidate:
            self.incidents.add(permit.object_id)
            raise ActionError("LANDED_TREE_MISMATCH")
        permit.status = "consumed"
        self.consumed[permit_id] = permit.object_id
        self.events.append(("CONSUMED", permit_id, permit.object_id))
        return "CONSUMED"

    def freeze(self) -> None:
        if self.frozen:
            raise ActionError("ALREADY_FROZEN")
        self.frozen = True
        self.freeze_seq += 1
        for permit in self.permits.values():
            if permit.status == "active" and permit.freeze_seq < self.freeze_seq:
                permit.status = "invalidated"
        self.leases.clear()
        self.events.append(("FROZEN", self.freeze_seq))

    def unfreeze(self) -> None:
        if not self.frozen:
            raise ActionError("NOT_FROZEN")
        self.frozen = False
        self.freeze_seq += 1
        self.events.append(("UNFROZEN", self.freeze_seq))

    def reissue(self, permit_id: str, *, ttl: int = 10) -> Permit:
        permit = self._active(permit_id)
        if self.frozen:
            raise ActionError("FROZEN")
        if permit.object_id in self.landed:
            raise ActionError("ALREADY_LANDED")
        permit.status = "superseded"
        self.leases.pop(permit.object_id, None)
        self.events.append(("PERMIT_SUPERSEDED", permit_id))
        replacement = Permit(
            permit_id=f"permit-{self.next_permit}",
            object_id=permit.object_id,
            subject=permit.subject,
            freeze_seq=self.freeze_seq,
            expires_at=self.now + ttl,
        )
        self.next_permit += 1
        self.permits[replacement.permit_id] = replacement
        self.events.append(("PERMIT_ISSUED", replacement.permit_id, replacement.object_id))
        return replacement

    def checkpoint(self) -> int:
        self.checkpoint_seq += 1
        self.events.append(("CHECKPOINT", self.checkpoint_seq))
        return self.checkpoint_seq

    def advance_ledger_checkpoint(self, digest: str) -> int:
        self.ledger_checkpoint_seq += 1
        self.ledger_checkpoint_digest = digest
        self.checkpoint_history[self.ledger_checkpoint_seq] = digest
        self.events.append(("LEDGER_CHECKPOINT", self.ledger_checkpoint_seq, digest))
        return self.ledger_checkpoint_seq

    def set_root_anchor(self, seq: int, digest: str) -> None:
        if seq > self.ledger_checkpoint_seq:
            raise ActionError("ANCHOR_AHEAD")
        if self.checkpoint_history.get(seq) != digest:
            raise ActionError("ANCHOR_DIGEST_MISMATCH")
        self.root_anchor_seq = seq
        self.root_anchor_digest = digest
        self.events.append(("ROOT_ANCHOR", seq, digest))

    def truncate(self, seq: int) -> None:
        if seq < self.checkpoint_seq:
            raise ActionError("CHECKPOINT_ROLLBACK")
        if seq < self.root_anchor_seq:
            raise ActionError("TRUNCATE_BELOW_ANCHOR")
        self.checkpoint_seq = seq
        for old_seq in [value for value in self.checkpoint_history if value > seq]:
            del self.checkpoint_history[old_seq]
        self.events.append(("CHECKPOINT_TRUNCATE", seq))

    def rotate_root(self) -> None:
        self.epoch += 1
        for permit in self.permits.values():
            if permit.status == "active":
                permit.status = "invalidated"
        self.leases.clear()
        self.events.append(("ROOT_ROTATED", self.epoch))

    # ----- invariants --------------------------------------------------
    def invariant_errors(self) -> list[str]:
        errors: list[str] = []
        active_by_object: dict[str, list[str]] = {}
        for permit in self.permits.values():
            if permit.status == "active":
                active_by_object.setdefault(permit.object_id, []).append(permit.permit_id)
            if permit.object_id != permit.subject.object_id():
                errors.append("permit object_id does not equal subject id")
            if permit.attempt < 0 or permit.fence < 0:
                errors.append("negative attempt/fence")
        for object_id, ids in active_by_object.items():
            if len(ids) > 1:
                errors.append(f"multiple active permits for {object_id}")
        for object_id, lease in self.leases.items():
            permit = self.permits.get(lease.permit_id)
            if permit is None or permit.status not in ("active", "consumed"):
                errors.append(f"lease without active/consumed permit for {object_id}")
            if permit and permit.object_id != object_id:
                errors.append("lease/permit object mismatch")
            if lease.fence < 1 or lease.attempt < 1:
                errors.append("invalid fence/attempt")
        for object_id, tree in self.landed.items():
            permit = next(
                (p for p in self.permits.values() if p.object_id == object_id), None
            )
            if permit is None or tree != permit.subject.candidate:
                errors.append("landed tree is not the authorized candidate")
        for permit_id, object_id in self.consumed.items():
            permit = self.permits.get(permit_id)
            if permit is None or permit.status != "consumed":
                errors.append("consumed map has no consumed permit")
            if self.landed.get(object_id) != permit.subject.candidate:
                errors.append("consumed without matching landed candidate")
        if self.frozen:
            for permit in self.permits.values():
                if permit.status == "active" and permit.freeze_seq >= self.freeze_seq:
                    errors.append("active permit survives freeze")
        if self.checkpoint_seq < 0:
            errors.append("negative checkpoint")
        if self.ledger_checkpoint_seq < 0:
            errors.append("negative ledger checkpoint")
        if self.root_anchor_seq > self.ledger_checkpoint_seq:
            errors.append("root anchor is ahead of ledger checkpoint")
        if self.checkpoint_history.get(self.root_anchor_seq) != self.root_anchor_digest:
            errors.append("root anchor digest does not match the ledger checkpoint")
        if self.checkpoint_history.get(self.ledger_checkpoint_seq) != self.ledger_checkpoint_digest:
            errors.append("current ledger checkpoint digest is not in history")
        return errors


def explore(max_depth: int = 5) -> tuple[list[State], int]:
    """Breadth-first exploration with invariant checks; returns states and count."""
    subject_a = Subject("owner/repo", "a" * 40, "b" * 40, "c" * 40, "sha256:" + "1" * 64)
    subject_b = Subject("owner/repo", "a" * 40, "b" * 40, "d" * 40, "sha256:" + "1" * 64)
    initial = State()
    frontier = [initial]
    seen: set[str] = set()
    all_states: list[State] = []

    def key(state: State) -> str:
        return json.dumps(
            {
                "now": state.now,
                "freeze_seq": state.freeze_seq,
                "frozen": state.frozen,
                "checkpoint": state.checkpoint_seq,
                "permits": {
                    k: (v.status, v.object_id, v.freeze_seq, v.attempt, v.fence)
                    for k, v in sorted(state.permits.items())
                },
                "leases": {
                    k: (v.permit_id, v.owner, v.attempt, v.fence, v.deadline)
                    for k, v in sorted(state.leases.items())
                },
                "landed": sorted(state.landed.items()),
                "consumed": sorted(state.consumed.items()),
            },
            sort_keys=True,
        )

    for _ in range(max_depth):
        next_frontier: list[State] = []
        for state in frontier:
            all_states.append(state)
            if state.invariant_errors():
                raise AssertionError(state.invariant_errors())
            actions = []
            if not state.frozen:
                actions.append(lambda s: s.issue(subject_a))
                actions.append(lambda s: s.issue(subject_b))
                for permit in list(state.permits.values()):
                    if permit.status == "active":
                        actions.append(lambda s, p=permit.permit_id: s.acquire(p, "owner-a"))
                        actions.append(lambda s, p=permit.permit_id: s.reissue(p))
                        if permit.object_id in state.landed:
                            actions.append(lambda s, p=permit.permit_id: s.consume(p, "owner-a"))
            else:
                actions.append(lambda s: s.unfreeze())
            actions.append(lambda s: s.freeze())
            actions.append(lambda s: s.checkpoint())
            actions.append(lambda s: s.advance_ledger_checkpoint("sha256:cp"))
            actions.append(lambda s: s.set_root_anchor(s.ledger_checkpoint_seq, s.ledger_checkpoint_digest))
            actions.append(lambda s: s.rotate_root())
            for permit in list(state.permits.values()):
                lease = state.leases.get(permit.object_id)
                if lease and lease.permit_id == permit.permit_id and not state.frozen:
                    actions.append(lambda s, p=permit.permit_id: s.takeover(p, "owner-b"))
                    actions.append(lambda s, p=permit.permit_id, lease=lease: s.land(p, lease.owner, permit.subject.candidate))
            for action in actions:
                child = state.clone()
                try:
                    action(child)
                except ActionError:
                    continue
                child_key = key(child)
                if child_key in seen:
                    continue
                seen.add(child_key)
                next_frontier.append(child)
        frontier = next_frontier
        if not frontier:
            break
    return all_states, len(seen)
