package lih

import rego.v1

raw := {rule.id: check(input.bindings.rules[rule.id]) |
	rule := input.contract.rules[_]
}

dependencies := {rule.id: rule.requires | rule := input.contract.rules[_]}

results := [result |
	some index
	rule := input.contract.rules[index]
	checked := raw[rule.id]
	ancestors := graph.reachable(dependencies, {rule.id})
	blocked := sort([ancestor |
		ancestor := ancestors[_]
		ancestor != rule.id
		raw[ancestor].status != "PASS"
	])
	result := object.union(rule, {
		"status": checked.status,
		"reason": checked.reason,
		"blocked_by": blocked,
		"observer": input.bindings.rules[rule.id].observer,
	})
]

default allow := false

allow if {
	count(results) > 0
	count(results) == count(input.contract.rules)
	every result in results {
		result.status == "PASS"
		count(result.blocked_by) == 0
	}
}

decision := {
	"allow": allow,
	"rules": results,
}
