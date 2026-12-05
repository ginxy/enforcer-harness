package lih.v2.work

# Deterministic work selection over the feature DAG. WIP = 1.

import rego.v1

features := input.features

status_of := {f.id: f.status | some f in features}

prerequisites(f) := {d | some d in array.concat(object.get(f, "depends_on", []), object.get(f, "extends", []))}

feature_graph := {f.id: [d | some d in prerequisites(f)] | some f in features}

ready contains f.id if {
	some f in features
	f.status == "pending"
	every d in prerequisites(f) {
		status_of[d] == "accepted"
	}
}

blocked[f.id] := sort([d |
	some d in graph.reachable(feature_graph, {f.id})
	d != f.id
	status_of[d] == "escalated"
]) if {
	some f in features
	f.status == "pending"
	some d in graph.reachable(feature_graph, {f.id})
	status_of[d] == "escalated"
}

active := [f.id | some f in features; f.status == "active"]

default active_feature := null

active_feature := active[0] if count(active) > 0

ordered_ready := [f.id | some f in features; f.id in ready]

next := ordered_ready[0] if count(active) == 0

default next := null

default state := "stuck"

state := "invalid" if count(active) > 1

state := "active" if count(active) == 1

state := "done" if {
	count(active) == 0
	every f in features {
		f.status == "accepted"
	}
}

state := "ready" if {
	count(active) == 0
	count(ordered_ready) > 0
}

# agentStop: a session may not end while a claimed feature is unsettled. In continuous mode it
# may not end while ready work remains either.
continuing if {
	active_feature == null
	object.get(input, "continuous", false) == true
	state == "ready"
}

stop := {"allow": false, "reason": sprintf(
	"Feature %s is not accepted yet. Run ./lih verify, fix every failing obligation (./lih explain <id>), then ./lih submit until it prints ACCEPTED.",
	[active_feature],
)} if {
	active_feature != null
}

stop := {"allow": false, "reason": "Ready work remains. Run ./lih next and implement the work package it prints."} if {
	continuing
}

stop := {"allow": true, "reason": sprintf("work state is %s", [state])} if {
	active_feature == null
	not continuing
}

decision := {
	"state": state,
	"active": active_feature,
	"next": next,
	"ready": ordered_ready,
	"blocked": blocked,
}
