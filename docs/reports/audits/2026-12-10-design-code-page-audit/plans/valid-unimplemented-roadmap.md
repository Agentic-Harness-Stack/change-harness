# Valid-unimplemented roadmap

Status: recommendations from page audit; Architecture Review Group decisions pending.


## Target-page recommendations (batch 4)

| Page | Recommendation | Primary blocker |
|---|---|---|
| ADR 0001 layout | implement-later (narrow Phase 1; defer moves) | root/gates.lock; owner ratification |
| ADR 0002 agent-native authority | implement-later | #672/root/quorum live path |
| ADR 0005 operating policy | redesign | R1-first vs R3-first conflict |
| ADR 0008 gh-aw | defer | no pin/acceptance/security review |
| ADR 0014 consumer risk policy | implement-later | overlay path/config mismatch |
| ADR 0033 establishment | defer | partial quarantine; ADR 0035 conflict |
| ADR 0041 managed control plane | implement-later | HSM/KMS, live publisher/merger, HA |
| ADR 0042 final rollout | implement-later | root, #672, stale current blockers |
| ADR 0043 hosted service | implement-later | tenancy/API/HA/HSM |
| ADR 0044 Managed App custody | implement-later | HSM/KMS and live merge authority |
| ADR 0045 local-first observation | implement-later | DecisionReceipt/ACA/trace objects absent |
| ADR 0046 root lifecycle | defer | RootManifest/checkpoint/threshold proof absent |
| ADR 0047 verifier provenance | implement-later | depends on 0045/0046/0048 |
| ADR 0048 evidence collection | defer | EvidenceCollection/policy/functionary absent |
| R1 live admission | implement-later | registry/root/quorum supplies absent |
| C0 standing grants | implement-later | live grant path/quorum verification absent |
| Landing authority | implement-later | LandingPort/lease/batch landing absent |
| Root manifest lifecycle | defer | full lifecycle target |
| Evidence collection | defer | full collection target |
| Verifier provenance | implement-later | observer/provenance target |
| gh-aw integration | implement-later | pin/acceptance/policy tier |
| Provisioning/onboarding | implement-later | full state machine |
| Upstream adoption | redesign | C0/R2 pin authority conflict |
| GitLab self-hosted | implement-later | no live validation |
| PPTForge pilot | implement-later | external activation evidence absent |
| Product | defer | HSM/HA/enterprise design absent |
| Service README | defer | target service covered by ADR 0043 |
| Roadmap | redesign | conflicts with ADR 0042 and live code |
