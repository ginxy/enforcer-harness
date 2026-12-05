package lih_test

import data.lih
import rego.v1

fixture := {
	"contract": {"rules": [
		{"id": "INVENTORY", "requires": []},
		{"id": "GREEN", "requires": ["INVENTORY"]},
	]},
	"bindings": {
		"observers": {"tests": {"kind": "junit", "required_cases": ["owner", "foreign"]}},
		"rules": {
			"INVENTORY": {"observer": "tests", "check": "inventory"},
			"GREEN": {"observer": "tests", "check": "green"},
		},
	},
	"observations": {"tests": {
		"state": "OBSERVED", "summary": "Real runner report",
		"facts": {
			"discovered": ["owner", "foreign"], "executed": ["owner", "foreign"],
			"passed": ["owner", "foreign"], "exit_code": 0,
		},
	}},
}

test_valid_run_can_pass if {
	result := lih.decision with input as fixture
	result.allow
	count(result.rules) == 2
}

test_missing_measurement_is_unknown if {
	candidate := object.union(object.remove(fixture, {"observations"}), {"observations": {}})
	result := lih.decision with input as candidate
	not result.allow
	every rule in result.rules { rule.status == "UNKNOWN" }
}

test_empty_suite_never_passes if {
	candidate := object.union(fixture, {"observations": {"tests": {
		"state": "OBSERVED", "facts": {
			"discovered": [], "executed": [], "passed": [], "exit_code": 0,
		},
	}}})
	result := lih.decision with input as candidate
	not result.allow
}

test_missing_binding_never_waives_rule if {
	bindings := object.union(object.remove(fixture.bindings, {"rules"}), {"rules": {
		"GREEN": fixture.bindings.rules.GREEN,
	}})
	candidate := object.union(object.remove(fixture, {"bindings"}), {"bindings": bindings})
	result := lih.decision with input as candidate
	not result.allow
}

test_empty_contract_never_passes if {
	candidate := object.union(fixture, {"contract": {"rules": []}})
	result := lih.decision with input as candidate
	not result.allow
}

test_partial_inventory_blocks_descendants if {
	observations := {"tests": {
		"state": "OBSERVED", "facts": {
			"discovered": ["owner"], "executed": ["owner"],
			"passed": ["owner", "foreign"], "exit_code": 0,
		},
	}}
	candidate := object.union(fixture, {"observations": observations})
	result := lih.decision with input as candidate
	not result.allow
	some rule in result.rules
	rule.id == "GREEN"
	rule.status == "PASS"
	rule.blocked_by == ["INVENTORY"]
}

test_incomplete_facts_are_error if {
	candidate := object.union(object.remove(fixture, {"observations"}), {"observations": {"tests": {
		"state": "OBSERVED", "facts": {},
	}}})
	result := lih.decision with input as candidate
	not result.allow
	every rule in result.rules { rule.status == "ERROR" }
}
