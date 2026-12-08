package change_harness.policy

fixture := {
	"default_risk": "C0",
	"c0": ["README.md", "root/**", "docs/design/**"],
	"r0": ["docs/**", "**/*.md"],
	"r1": ["tests/**"],
	"r2": [],
	"r3": [],
	"test_paths": ["tests/**"],
	"source_paths": [],
}

decide(paths) := out if {
	out := decision with input as {"paths": paths, "policy": fixture}
}

test_normalize_windows if {
	decide([".\\docs\\sub\\note.md"]).paths == ["docs/sub/note.md"]
}

test_normalize_dot_prefix if {
	decide(["././a.md"]).paths == ["a.md"]
}

test_docs_prefix_is_r0 if {
	out := decide(["docs/guide/intro.md"])
	out.risk == "R0"
	out.c0 == false
	out.matched_paths == ["docs/guide/intro.md"]
}

test_globstar_is_r0 if {
	out := decide(["notes/deep.md"])
	out.risk == "R0"
	out.matched_paths == ["notes/deep.md"]
}

test_c0_beats_r0 if {
	out := decide(["docs/design/adr.md"])
	out.risk == "C0"
	out.c0 == true
	out.matched_paths == ["docs/design/adr.md"]
}

test_tests_are_r1 if {
	out := decide(["tests/test_a.py"])
	out.risk == "R1"
	out.matched_paths == ["tests/test_a.py"]
}

test_unknown_is_default_c0 if {
	out := decide(["misc/unknown.bin"])
	out.risk == "C0"
	out.c0 == true
	out.matched_paths == []
}

test_multi_path_strictest_wins if {
	out := decide(["docs/a.md", "tests/a.py"])
	out.risk == "R1"
	out.matched_paths == ["tests/a.py"]
}

test_empty_paths_default_c0 if {
	out := decide([])
	out.risk == "C0"
	out.matched_paths == []
}
