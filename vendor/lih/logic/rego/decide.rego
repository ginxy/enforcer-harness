package lih.v2.decide

# Judgement. Python only measured; every PASS/FAIL below is decided here.

import data.lih.v2.derive
import rego.v1

obligations := derive.obligations

known_predicates := {
	"subject", "scope", "layers", "boots", "surface", "tests_inventory",
	"tests_no_skip", "tests_pass", "tests_red", "checks_equal", "checks_differ",
}

slug(f) := replace(f, "-", "_")

# ------------------------------------------------------------------ predicates

checks_equal(f) if {
	count(f.checks) > 0
	every c in f.checks {
		c.expected == c.actual
	}
}

checks_differ(f) if {
	count(f.checks) > 0
	every c in f.checks {
		c.role == "assert"
	}
	some c in f.checks
	c.expected != c.actual
}

checks_differ(f) if {
	count(f.checks) > 0
	setups := [c | some c in f.checks; c.role == "setup"]
	count(setups) > 0
	every c in setups {
		c.expected == c.actual
	}
	some c in f.checks
	c.role == "assert"
	c.expected != c.actual
}

failed_checks(f) := [sprintf("%s: expected %v, got %v", [c.label, c.expected, c.actual]) |
	some c in f.checks
	c.expected != c.actual
]

subject_reasons(f) := array.concat(
	[sprintf("engine-owned file changed: %s", [p]) | some p in f.kernel_mismatch],
	array.concat(
		[sprintf("engine-owned file missing: %s", [p]) | some p in f.missing],
		[r | not f.model_matches; r := "app/generated/model.py differs from the model derived from the map"],
	),
)

in_scope(path) if {
	some g in derive.scope_globs
	glob.match(g, ["/"], path)
}

protected(path) if {
	some g in input.profile.protected
	glob.match(g, ["/"], path)
}

scope_reasons(f) := array.concat(
	[sprintf("outside the write scope of %v: %s", [derive.current, p]) |
		some p in f.changed
		not in_scope(p)
		not protected(p)
	],
	[sprintf("engine-protected path changed: %s", [p]) | some p in f.changed; protected(p)],
)

feature_graph := {f: array.concat(object.get(r, "depends_on", []), object.get(r, "extends", [])) |
	some f, r in input.context.features
}

deps(feature) := {d | some d in graph.reachable(feature_graph, {feature}); d != feature}

layer_rules(file) := object.get(input.profile.layers, file.layer, {"may_import": []})

allowed_modules(file) := {m |
	some p in layer_rules(file).may_import
	not contains(p, "{dep}")
	m := replace(p, "{self}", slug(file.feature))
} | {m |
	some p in layer_rules(file).may_import
	contains(p, "{dep}")
	some d in deps(file.feature)
	m := replace(p, "{dep}", slug(d))
}

forbidden_tops(file) := input.profile.test_forbidden_modules if file.layer == "tests"

forbidden_tops(file) := input.profile.forbidden_modules if file.layer != "tests"

import_reasons(file, imp) := ({r |
	startswith(imp.module, "app")
	not imp.module in allowed_modules(file)
	r := sprintf("%s (%s) may not import %s", [file.path, file.layer, imp.module])
} | {r |
	not startswith(imp.module, "app")
	some forbidden in forbidden_tops(file)
	forbidden in {imp.module, split(imp.module, ".")[0]}
	r := sprintf("%s imports forbidden module %s", [file.path, imp.module])
}) | {r |
	not startswith(imp.module, "app")
	not imp.stdlib
	not imp.module in allowed_modules(file)
	r := sprintf("%s imports non-standard module %s", [file.path, imp.module])
}

layer_reasons(f) := array.concat(
	array.concat(
		[r | some file in f.files; some imp in file.imports; some r in import_reasons(file, imp)],
		[sprintf("%s contains SQL outside the store layer", [file.path]) |
			some file in f.files
			file.sql > 0
			not file.layer in input.profile.sql_layers
		],
	),
	array.concat(
		[sprintf("%s calls forbidden %s", [file.path, c]) |
			some file in f.files
			some c in file.calls
			c in input.profile.forbidden_calls
		],
		[sprintf("%s is not a module the profile layout allows", [file.path]) |
			some file in f.files
			file.layer == "other"
		],
	),
)

routes_module(feature) := replace(input.profile.layout.routes_module, "{slug}", slug(feature))

declared_routes := {sprintf("%s via %s", [e.id, routes_module(e.feature)]) |
	some e in input.elements
	e.kind == "endpoint"
}

served_routes(f) := {sprintf("%s via %s", [r.id, r.module]) | some r in f.routes}

surface_reasons(f) := array.concat(
	[sprintf("declared but not served: %s", [r]) | some r in (declared_routes - served_routes(f))],
	[sprintf("served but not declared: %s", [r]) | some r in (served_routes(f) - declared_routes)],
)

collected(f) := {t.name | some t in f.tests}

missing_tests(f) := derive.required_tests - collected(f)

skipped(f) := {t.name | some t in f.tests; t.outcome == "skipped"}

not_passed(f) := {t.name | some t in f.tests; t.outcome != "passed"}

tests_pass_reasons(f) := array.concat(
	array.concat(
		[sprintf("suite exited %d", [f.exit_code]) | f.exit_code != 0],
		[r | count(f.tests) == 0; r := "no tests ran"],
	),
	array.concat(
		[sprintf("not passing: %s", [t]) | some t in not_passed(f)],
		[sprintf("required test missing: %s", [t]) | some t in missing_tests(f)],
	),
)

not_red(f) := {t |
	some t in derive.isolation_tests
	not t in collected(f)
} | {t |
	some t in derive.isolation_tests
	some r in f.tests
	r.name == t
	r.outcome != "failure"
}

default reasons(_, _) := []

reasons(o, f) := [f.error] if f.error

reasons(o, f) := failed_checks(f) if {
	not f.error
	o.predicate in {"checks_equal"}
}

reasons(o, f) := ["the ownership guard was disabled, yet isolation still held (or setup failed): isolation bypasses app.core.access"] if {
	not f.error
	o.predicate == "checks_differ"
	not checks_differ(f)
}

reasons(o, f) := subject_reasons(f) if {
	not f.error
	o.predicate == "subject"
}

reasons(o, f) := scope_reasons(f) if {
	not f.error
	o.predicate == "scope"
}

reasons(o, f) := layer_reasons(f) if {
	not f.error
	o.predicate == "layers"
}

reasons(o, f) := surface_reasons(f) if {
	not f.error
	o.predicate == "surface"
}

reasons(o, f) := [sprintf("health probe answered %v", [f.health])] if {
	not f.error
	o.predicate == "boots"
	f.started
	f.health != 200
}

reasons(o, f) := [sprintf("the service did not start: %s", [f.reason])] if {
	not f.error
	o.predicate == "boots"
	f.started == false
}

reasons(o, f) := [sprintf("required test missing: %s", [t]) | some t in missing_tests(f)] if {
	not f.error
	o.predicate == "tests_inventory"
}

reasons(o, f) := [sprintf("skipped: %s", [t]) | some t in skipped(f)] if {
	not f.error
	o.predicate == "tests_no_skip"
}

reasons(o, f) := tests_pass_reasons(f) if {
	not f.error
	o.predicate == "tests_pass"
}

reasons(o, f) := [sprintf("still green with the guard disabled: %s", [t]) | some t in not_red(f)] if {
	not f.error
	o.predicate == "tests_red"
}

holds(o, f) if {
	o.predicate == "checks_equal"
	checks_equal(f)
}

holds(o, f) if {
	o.predicate == "checks_differ"
	checks_differ(f)
}

holds(o, f) if {
	o.predicate == "boots"
	f.started
	f.health == 200
}

holds(o, f) if {
	o.predicate in {"subject", "scope", "layers", "surface", "tests_inventory", "tests_no_skip", "tests_red", "tests_pass"}
	count(reasons(o, f)) == 0
}

# ------------------------------------------------------------------ verdicts

status(o) := "UNKNOWN" if not input.facts[o.id]

status(o) := "ERROR" if input.facts[o.id].error

status(o) := "ERROR" if {
	f := input.facts[o.id]
	not f.error
	not o.predicate in known_predicates
}

status(o) := "PASS" if {
	f := input.facts[o.id]
	not f.error
	o.predicate in known_predicates
	holds(o, f)
}

status(o) := "FAIL" if {
	f := input.facts[o.id]
	not f.error
	o.predicate in known_predicates
	not holds(o, f)
}

statuses := {id: status(o) | some id, o in obligations}

requirement_graph := {id: o.requires | some id, o in obligations}

blocked_by(id) := sort([r |
	some r in graph.reachable(requirement_graph, {id})
	r != id
	object.get(statuses, r, "MISSING") != "PASS"
])

verdict(id) := "PASS" if {
	statuses[id] == "PASS"
	count(blocked_by(id)) == 0
}

verdict(id) := "BLOCKED" if {
	statuses[id] == "PASS"
	count(blocked_by(id)) > 0
}

# Evidence that could not be collected because a prerequisite failed points at that root.
verdict(id) := "BLOCKED" if {
	statuses[id] in {"ERROR", "UNKNOWN"}
	count(blocked_by(id)) > 0
}

verdict(id) := statuses[id] if {
	statuses[id] != "PASS"
	not unmeasured_behind_failure(id)
}

unmeasured_behind_failure(id) if {
	statuses[id] in {"ERROR", "UNKNOWN"}
	count(blocked_by(id)) > 0
}

explanation(id) := reasons(obligations[id], input.facts[id]) if input.facts[id]

explanation(id) := ["no evidence was collected"] if not input.facts[id]

results := [{
	"id": id,
	"law": o.law,
	"element": o.element,
	"kind": o.kind,
	"feature": o.feature,
	"test": o.test,
	"status": statuses[id],
	"blocked_by": blocked_by(id),
	"verdict": verdict(id),
	"reasons": array.slice(explanation(id), 0, 12),
} |
	some id in sort(object.keys(obligations))
	o := obligations[id]
]

default allow := false

allow if {
	count(results) > 0
	every r in results {
		r.verdict == "PASS"
	}
}

decision := {
	"allow": allow,
	"obligations": results,
	"counts": {v: count([r | some r in results; r.verdict == v]) | some v in {"PASS", "FAIL", "BLOCKED", "UNKNOWN", "ERROR"}},
	"scope_globs": sort([g | some g in derive.scope_globs]),
}
