package lih.v2.derive

# Layer A → obligations. Every law quantifies over map elements; every match is an
# obligation LAW@element. Nothing here is hand-listed per feature.

import rego.v1

element_index := {e.id: e | some e in input.elements}

law_index := {law.id: law | some law in input.laws}

matches(selector, element) if {
	selector.kind == element.kind
	every attr, allowed in object.get(selector, "where", {}) {
		object.get(element.attrs, attr, null) in allowed
	}
}

applies(law, element) if {
	some selector in law.applies_to
	matches(selector, element)
}

snake(text) := lower(replace(replace(text, "-", "_"), ".", "_"))

required_test_name(law, element) := name if {
	law.test
	template := object.get(input.profile, "test_name", "test_{law}__{element}")
	name := replace(replace(template, "{law}", snake(law.id)), "{element}", snake(element.id))
}

required_test_name(law, _) := null if not law.test

base[id] := {
	"id": id,
	"law": law.id,
	"element": element.id,
	"kind": element.kind,
	"feature": element.feature,
	"measure": law.measure,
	"predicate": law.predicate,
	"test": required_test_name(law, element),
	"isolation": isolation_obligation(law, element),
} if {
	some law in input.laws
	some element in input.elements
	applies(law, element)
	id := sprintf("%s@%s", [law.id, element.id])
}

isolation_obligation(law, _) if "isolation" in object.get(law, "tags", [])

isolation_obligation(_, element) if {
	element.kind == "scenario"
	element.attrs.isolation
}

default isolation_obligation(_, _) := false

targets(requirement, element) := {element.id} if requirement.on == "self"

root_id := [e.id | some e in input.elements; e.kind == "project"][0]

targets(requirement, _) := {root_id} if requirement.on == "project"

targets(requirement, element) := {element.feature} if {
	requirement.on == "feature"
	element.feature != null
}

targets(requirement, element) := {c | some c in object.get(element.attrs, "creators", [])} if {
	requirement.on == "creator"
}

targets(requirement, element) := {c | some c in object.get(element.attrs, "calls", [])} if {
	requirement.on == "calls"
}

required_ids(law, element, own) := {rid |
	some requirement in law.requires
	some target in targets(requirement, element)
	rid := sprintf("%s@%s", [requirement.law, target])
	rid != own
	present_or_mandatory(rid, requirement)
}

present_or_mandatory(rid, _) if base[rid]

present_or_mandatory(rid, requirement) if {
	not base[rid]
	not object.get(requirement, "optional", false)
}

obligations[id] := object.union(o, {"requires": sort([r | some r in required_ids(law, element, id)])}) if {
	some id, o in base
	law := law_index[o.law]
	element := element_index[o.element]
}

missing_requirements[id] := sort([r | some r in o.requires; not base[r]]) if {
	some id, o in obligations
}

required_tests := {o.test | some o in obligations; o.test != null}

isolation_tests := {o.test | some o in obligations; o.test != null; o.isolation}

# ---------------------------------------------------------------- scope of work

baseline := object.get(object.get(input, "context", {}), "baseline", {})

current := object.get(object.get(input, "context", {}), "current", null)

changed_elements contains e.id if {
	some e in input.elements
	e.kind in {"entity", "field", "endpoint", "scenario"}
	object.get(baseline, e.id, "") != e.sig
}

feature_record(f) := object.get(object.get(input.context, "features", {}), f, {})

scope_features contains current if current != null

scope_features contains f if {
	current != null
	some f in object.get(feature_record(current), "extends", [])
}

scope_features contains element_index[id].feature if {
	current != null
	some id in changed_elements
}

slug(f) := replace(f, "-", "_")

scope_globs contains replace(input.profile.layout.feature_glob, "{slug}", slug(f)) if {
	some f in scope_features
}

scope_globs contains replace(input.profile.layout.tests, "{slug}", slug(f)) if {
	some f in scope_features
}

scope_globs contains g if {
	current != null
	some g in object.get(input.profile, "always_writable", [])
}

new_obligations contains id if {
	some id, o in obligations
	o.element in changed_elements
}

new_obligations contains id if {
	some id, o in obligations
	o.kind in {"project", "feature"}
	not id in object.get(object.get(input, "context", {}), "baseline_obligations", [])
}

work := {
	"obligations": [obligations[id] | some id in sort(object.keys(obligations))],
	"missing": missing_requirements,
	"required_tests": sort([t | some t in required_tests]),
	"isolation_tests": sort([t | some t in isolation_tests]),
	"changed_elements": sort([e | some e in changed_elements]),
	"scope_features": sort([f | some f in scope_features]),
	"scope_globs": sort([g | some g in scope_globs]),
	"new_obligations": sort([o | some o in new_obligations]),
}
