# D10 Remote UI protected state — owner decision

Status: **owner-approved (2026-12-13)**.

Decision: the design constraint wins. Remote UI must **not** display
“保护已生效” from reviewer/grant/verification badges alone. It requires a fresh
protection snapshot, satisfied required checks, unexpired evidence, and matching
head/tree. The current derivation is an implementation gap; fix code and the
Playwright assertion without weakening the design rule.
