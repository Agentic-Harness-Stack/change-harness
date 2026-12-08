package main

import data.change_harness.policy

# Conftest adapter: expose the shadow decision as a deny rule. This exercises
# the same policy.rego through Conftest's YAML/JSON input path. It is not the
# admission authority; the Python classifier remains the gate.
deny contains msg if {
	out := policy.decision
	out.risk == "C0"
	msg := sprintf("C0 change requires root: %v", [out.matched_paths])
}
