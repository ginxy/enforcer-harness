package lih

import rego.v1

outcome(ok, message) := {"status": "PASS", "reason": message} if ok

else := {"status": "FAIL", "reason": message}

needed := {
	"subject": ["unchanged", "snapshot_matches"],
	"inventory": ["discovered", "executed"],
	"no_skips": ["skipped", "aborted"],
	"green": ["passed", "exit_code"],
	"red_proof": ["red_proofs", "subjects"],
	"case": ["cases", "subjects"],
	"equivalent": ["equivalent", "subjects"],
	"gate": ["cases"],
}

check(binding) := {"status": "UNKNOWN", "reason": "No observation exists for the required observer."} if {
	not input.observations[binding.observer]
} else := {"status": "UNKNOWN", "reason": observation.summary} if {
	observation := input.observations[binding.observer]
	observation.state == "UNKNOWN"
} else := {"status": "ERROR", "reason": observation.summary} if {
	observation := input.observations[binding.observer]
	observation.state != "OBSERVED"
} else := {"status": "ERROR", "reason": "Unknown policy check or incomplete observed facts."} if {
	facts := input.observations[binding.observer].facts
	not complete(binding, facts)
} else := evaluate_check(binding, input.observations[binding.observer].facts)

complete(binding, facts) if {
	fields := needed[binding.check]
	every field in fields {
		field in object.keys(facts)
	}
}

evaluate_check(binding, facts) := gate_result(binding, facts) if binding.check == "gate"

gate_result(binding, facts) := {"status": cases[0].status, "reason": cases[0].reason} if {
	input.bindings.observers[binding.observer].kind == "cockpit"
	cases := [item | item := facts.cases[_]; item.id == binding.case]
	count(cases) == 1
	cases[0].status in {"PASS", "FAIL", "UNKNOWN", "ERROR"}
	is_string(cases[0].reason)
} else := {"status": "ERROR", "reason": "Missing, duplicate, or malformed canonical gate measurement."}

required(binding) := input.bindings.observers[binding.observer].required_cases

observed_subjects(binding, facts) if {
	expected := {item.id | item := input.bindings.observers[binding.observer].implementations[_]}
	actual := {subject | subject := facts.subjects[_]}
	count(facts.subjects) == count(actual)
	actual == expected
	count(actual) >= 2
}

evaluate_check(binding, facts) := outcome(
	subject_ok(facts),
	"Source snapshot must match collection and remain unchanged.",
) if binding.check == "subject"

default subject_ok(_) := false

subject_ok(facts) if {
	facts.unchanged == true
	facts.snapshot_matches == true
}

evaluate_check(binding, facts) := outcome(
	inventory_ok(binding, facts),
	"Every approved test must be discovered and executed; the inventory must be nonempty.",
) if binding.check == "inventory"

default inventory_ok(_, _) := false

inventory_ok(binding, facts) if {
	count(required(binding)) > 0
	every name in required(binding) {
		name in facts.discovered
		name in facts.executed
	}
}

evaluate_check(binding, facts) := outcome(
	no_skips(binding, facts),
	"No required test may be skipped or aborted.",
) if binding.check == "no_skips"

default no_skips(_, _) := false

no_skips(binding, facts) if {
	every name in required(binding) {
		not name in facts.skipped
		not name in facts.aborted
	}
}

evaluate_check(binding, facts) := outcome(
	green(binding, facts),
	"The runner and every approved test must pass.",
) if binding.check == "green"

default green(_, _) := false

green(binding, facts) if {
	facts.exit_code == 0
	count(required(binding)) > 0
	every name in required(binding) {
		name in facts.passed
	}
}

evaluate_check(binding, facts) := outcome(
	cases_ok(binding, facts),
	sprintf("Observe the required case: %s.", [binding.case]),
) if binding.check == "case"

default cases_ok(_, _) := false

cases_ok(binding, facts) if {
	input.bindings.observers[binding.observer].kind == "workflow"
	count(facts.subjects) == 1
	cases := [item | item := facts.cases[_]; item.id == binding.case]
	count(cases) == 1
	cases[0].passed == true
}

cases_ok(binding, facts) if {
	input.bindings.observers[binding.observer].kind == "http"
	observed_subjects(binding, facts)
	every subject in facts.subjects {
		cases := [item | item := facts.cases[_]; item.id == binding.case; item.subject == subject]
		count(cases) == 1
		cases[0].passed == true
	}
}

evaluate_check(binding, facts) := outcome(
	red_ok(binding, facts),
	"Every weakened implementation must fail the intended assertion, without setup failure.",
) if binding.check == "red_proof"

default red_ok(_, _) := false

red_ok(binding, facts) if {
	observed_subjects(binding, facts)
	every subject in facts.subjects {
		proofs := [item | item := facts.red_proofs[_]; item.subject == subject]
		count(proofs) > 0
		every proof in proofs {
			proof.detected == true
			proof.expected_case == "foreign-owner-hidden"
			proof.source_changed == true
			proof.setup_ok == true
		}
	}
}

evaluate_check(binding, facts) := outcome(
	portable(binding, facts),
	"All declared implementations must produce identical scenario observations.",
) if binding.check == "equivalent"

default portable(_, _) := false

portable(binding, facts) if {
	observed_subjects(binding, facts)
	facts.equivalent == true
}
