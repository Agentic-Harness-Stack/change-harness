# OPA shadow policy for the change-harness parity corpus.
#
# This is deliberately a shadow, not the authority. It mirrors the observable
# path classification of src/change_harness/policy/policy.py for the checked-in corpus
# so a future authority switch has a tested reference. The Python classifier
# remains the gate until the shadow has been green long enough and the bundle is
# signed and pinned.
#
# Input:  {"paths": [...], "policy": <change-harness.policy.json>}
# Output: data.change_harness.policy.decision
package change_harness.policy

import future.keywords.if
import future.keywords.in

risk_rank := {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}
risk_order := ["r3", "r2", "r1", "r0"]
risk_labels := {"r3": "R3", "r2": "R2", "r1": "R1", "r0": "R0"}

normalize(path) := out if {
	replaced := replace(path, "\\", "/")
	out := regex.replace(replaced, `^(\./)+`, "")
}

under(path, prefix) if {
	path == prefix
}

under(path, prefix) if {
	path != prefix
	suffix := concat("", [trim_right(prefix, "/"), "/"])
	startswith(path, suffix)
}

matches(path, pattern) if {
	startswith(pattern, "/")
	anchored := substring(pattern, 1, count(pattern) - 1)
	endswith(anchored, "/**")
	under(path, substring(anchored, 0, count(anchored) - 3))
}

matches(path, pattern) if {
	startswith(pattern, "/")
	anchored := substring(pattern, 1, count(pattern) - 1)
	not endswith(anchored, "/**")
	path == anchored
}

matches(path, pattern) if {
	startswith(pattern, "/")
	anchored := substring(pattern, 1, count(pattern) - 1)
	not endswith(anchored, "/**")
	under(path, anchored)
}

matches(path, pattern) if {
	not startswith(pattern, "/")
	endswith(pattern, "/**")
	under(path, substring(pattern, 0, count(pattern) - 3))
}

matches(path, pattern) if {
	not startswith(pattern, "/")
	not endswith(pattern, "/**")
	startswith(pattern, "**/")
	rest := substring(pattern, 3, count(pattern) - 3)
	not contains(rest, "/")
	parts := split(path, "/")
	glob.match(rest, [], parts[count(parts) - 1])
}

matches(path, pattern) if {
	not startswith(pattern, "/")
	not endswith(pattern, "/**")
	startswith(pattern, "**/")
	rest := substring(pattern, 3, count(pattern) - 3)
	contains(rest, "/")
	glob.match(rest, [], path)
}

matches(path, pattern) if {
	not startswith(pattern, "/")
	not endswith(pattern, "/**")
	startswith(pattern, "**/")
	rest := substring(pattern, 3, count(pattern) - 3)
	contains(rest, "/")
	endswith(path, sprintf("%s%s", ["/", rest]))
}

matches(path, pattern) if {
	not startswith(pattern, "/")
	not endswith(pattern, "/**")
	not startswith(pattern, "**/")
	not contains(pattern, "/")
	parts := split(path, "/")
	glob.match(pattern, [], parts[count(parts) - 1])
}

matches(path, pattern) if {
	not startswith(pattern, "/")
	not endswith(pattern, "/**")
	not startswith(pattern, "**/")
	contains(pattern, "/")
	glob.match(pattern, [], path)
}

matches_any(path, patterns) if {
	some pattern in patterns
	matches(path, pattern)
}

c0_patterns(policy) := array.flatten([
	object.get(policy, "c0", []),
	object.get(policy, "protected_paths", []),
	object.get(policy, "truth_paths", []),
])

matched_risks(path, policy) := risks if {
	base := {label |
		some key in risk_order
		some pattern in object.get(policy, key, [])
		matches(path, pattern)
		label := risk_labels[key]
	}
	c0 := {"C0" | some pattern in c0_patterns(policy); matches(path, pattern)}
	tests := {object.get(policy, "test_risk", "R1") |
		some pattern in object.get(policy, "test_paths", [])
		matches(path, pattern)
	}
	sources := {object.get(policy, "source_risk", "R2") |
		some pattern in object.get(policy, "source_paths", [])
		matches(path, pattern)
	}
	risks := ((base | c0) | tests) | sources
}

explicit_risk(path, policy) := risk if {
	risks := matched_risks(path, policy)
	count(risks) > 0
	winning := max({risk_rank[r] | some r in risks})
	risk := [r | some r in risks; risk_rank[r] == winning][0]
}

explicit_risk(path, policy) := null if {
	count(matched_risks(path, policy)) == 0
}

effective_risk(path, policy) := risk if {
	risk := explicit_risk(path, policy)
	risk != null
}

effective_risk(path, policy) := risk if {
	explicit_risk(path, policy) == null
	risk := object.get(policy, "default_risk", "C0")
}

winning_rank(paths, policy) := rank if {
	count(paths) > 0
	rank := max({risk_rank[r] | some path in paths; r := effective_risk(path, policy)})
}

winning_risk(paths, policy) := r if {
	rank := winning_rank(paths, policy)
	some path in paths
	r := effective_risk(path, policy)
	risk_rank[r] == rank
}

normalized_paths(doc) := [normalize(p) | some p in doc.paths]

decision := {
	"risk": object.get(input.policy, "default_risk", "C0"),
	"c0": object.get(input.policy, "default_risk", "C0") == "C0",
	"matched_paths": [],
	"paths": [],
} if {
	count(input.paths) == 0
}

decision := {
	"risk": risk,
	"c0": risk == "C0",
	"matched_paths": matched,
	"paths": normalized_paths(input),
} if {
	count(input.paths) > 0
	paths := [normalize(p) | some p in input.paths]
	risk := winning_risk(paths, input.policy)
	rank := risk_rank[risk]
	matched := [p | some p in paths; r := explicit_risk(p, input.policy); r != null; risk_rank[r] == rank]
}
