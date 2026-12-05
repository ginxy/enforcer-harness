package lih.v2.work_test

import data.lih.v2.work
import rego.v1

dag := [
	{"id": "a", "depends_on": [], "status": "accepted"},
	{"id": "b", "depends_on": ["a"], "status": "pending"},
	{"id": "c", "depends_on": ["a"], "extends": ["b"], "status": "pending"},
	{"id": "d", "depends_on": ["a"], "status": "pending"},
]

test_next_is_first_ready_in_map_order if {
	d := work.decision with input as {"features": dag}
	d.state == "ready"
	d.next == "b"
	d.ready == ["b", "d"]
}

test_extends_is_a_prerequisite if {
	not "c" in work.ready with input as {"features": dag}
}

test_no_new_claim_while_active if {
	features := array.concat([object.union(dag[1], {"status": "active"})], [dag[0], dag[3]])
	d := work.decision with input as {"features": features}
	d.state == "active"
	d.active == "b"
	d.next == null
}

test_escalation_blocks_dependents_only if {
	features := [dag[0], object.union(dag[1], {"status": "escalated"}), dag[2], dag[3]]
	d := work.decision with input as {"features": features}
	d.blocked == {"c": ["b"]}
	d.next == "d"
}

test_stuck_when_nothing_can_proceed if {
	features := [object.union(dag[0], {"status": "escalated"}), dag[1]]
	work.state == "stuck" with input as {"features": features}
}

test_done if {
	work.state == "done" with input as {"features": [dag[0]]}
}

test_stop_blocked_while_feature_active if {
	features := [dag[0], object.union(dag[1], {"status": "active"})]
	s := work.stop with input as {"features": features}
	not s.allow
	contains(s.reason, "Feature b is not accepted yet")
}

test_stop_allowed_between_features if {
	s := work.stop with input as {"features": dag}
	s.allow
}

test_continuous_mode_keeps_going_while_work_is_ready if {
	s := work.stop with input as {"features": dag, "continuous": true}
	not s.allow
	work.stop.allow with input as {"features": [dag[0]], "continuous": true}
}
