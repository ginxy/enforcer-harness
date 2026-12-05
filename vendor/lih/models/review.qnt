module review {
  var lane: str
  var revision: int
  var approved: int
  var independent: bool

  action init = all {
    lane' = "Spec",
    revision' = 0,
    approved' = -1,
    independent' = false,
  }

  action build = all {
    lane == "Spec",
    lane' = "Build",
    revision' = revision,
    approved' = approved,
    independent' = independent,
  }

  action submit = all {
    lane == "Build",
    lane' = "Review",
    revision' = revision,
    approved' = approved,
    independent' = independent,
  }

  action approve = all {
    lane == "Review",
    lane' = lane,
    revision' = revision,
    approved' = revision,
    independent' = true,
  }

  action revise = all {
    lane.in(Set("Build", "Review")),
    revision < 2,
    lane' = "Build",
    revision' = revision + 1,
    approved' = -1,
    independent' = false,
  }

  action merge = all {
    lane == "Review",
    approved == revision,
    independent,
    lane' = "Done",
    revision' = revision,
    approved' = approved,
    independent' = independent,
  }

  action idle = all {
    lane' = lane,
    revision' = revision,
    approved' = approved,
    independent' = independent,
  }

  action step = any { build, submit, approve, revise, merge, idle }

  val mergeIsAuthorized = lane != "Done" or (approved == revision and independent)

  run validMergeTest = init
    .then(build).then(submit).then(approve).then(merge)
    .expect(lane == "Done" and mergeIsAuthorized)

  run changedRevisionTest = init
    .then(build).then(submit).then(approve).then(revise)
    .expect(lane == "Build" and approved == -1 and not(independent))
}
