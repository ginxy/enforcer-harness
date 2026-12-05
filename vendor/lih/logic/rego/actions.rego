package lih.v2.actions

# Per-tool-call authorization. Python only parses the call; this policy decides.

import rego.v1

ctx := input.context

read_tools := {
	"view", "read", "grep", "rg", "glob", "report_intent", "update_todo", "sql", "think",
	"read_bash", "list_bash", "stop_bash", "task", "read_agent", "list_agents", "ask_user",
}

write_tools := {"create", "edit", "str_replace_editor", "str_replace", "insert", "write", "apply_patch"}

shell_tools := {"bash", "shell"}

read_commands := {
	"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "pwd", "echo", "printf", "diff",
	"sort", "uniq", "cut", "tr", "tree", "file", "stat", "which", "sed", "true", "false",
	"test", "[", "basename", "dirname", "realpath", "nl", "comm", "cmp", "jq", "date", "git",
}

write_commands := {"mkdir", "touch", "rm", "mv", "cp", "rmdir"}

python_commands := {"python", "python3", "python3.12"}

python_modules := {"pytest", "py_compile", "app.core.routes", "compileall"}

lih_commands := {"lih", "./lih"}

lih_subcommands := {"next", "verify", "submit", "explain", "status", "scope", "guide", "test"}

git_read := {"status", "diff", "log", "show", "ls-files", "rev-parse", "blame", "grep"}

find_denied := {"-exec", "-execdir", "-delete", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}

write_redirects := {">", ">>", ">|", "&>", "&>>"}

in_scope(rel) if {
	some g in ctx.scope_globs
	glob.match(g, ["/"], rel)
}

protected(rel) if {
	some g in ctx.protected
	glob.match(g, ["/"], rel)
}

write_denials(p) := {"no feature is claimed: run ./lih next first"} if ctx.active == null

write_denials(p) := {sprintf("%s is outside the candidate", [p.raw])} if {
	ctx.active != null
	not p.inside
}

write_denials(p) := {sprintf("%s is engine-owned and read-only", [p.rel])} if {
	ctx.active != null
	p.inside
	protected(p.rel)
}

write_denials(p) := {sprintf("%s is outside the write scope of %s (./lih scope)", [p.rel, ctx.active])} if {
	ctx.active != null
	p.inside
	not protected(p.rel)
	not in_scope(p.rel)
}

default write_denials(_) := set()

# ------------------------------------------------------------------ tools

deny contains sprintf("tool %s is not permitted in this harness", [input.tool]) if {
	not input.tool in read_tools
	not input.tool in write_tools
	not input.tool in shell_tools
}

deny contains "the write request names no file path" if {
	input.tool in write_tools
	count(input.paths) == 0
}

deny contains reason if {
	input.tool in write_tools
	some p in input.paths
	some reason in write_denials(p)
}

deny contains sprintf("cannot parse the command: %s", [input.shell.error]) if {
	input.tool in shell_tools
	input.shell.error
}

deny contains sprintf("shell feature not allowed: %s (use the create/edit tools for file content)", [flag]) if {
	input.tool in shell_tools
	some flag, on in input.shell.flags
	on
}

deny contains reason if {
	input.tool in shell_tools
	some segment in input.shell.segments
	some reason in segment_denials[segment.cmd]
}

deny contains reason if {
	input.tool in shell_tools
	some r in input.shell.redirects
	r.op in write_redirects
	r.target.raw != "/dev/null"
	some reason in write_denials(r.target)
}

# ------------------------------------------------------------------ shell segments

known_command(cmd) if cmd in read_commands

known_command(cmd) if cmd in write_commands

known_command(cmd) if cmd in python_commands

known_command(cmd) if cmd in lih_commands

known_command(cmd) if cmd in {"pytest", "cd"}

segments := [s | input.tool in shell_tools; some s in input.shell.segments]

segment_denials[s.cmd] contains sprintf("command not allowed: %s", [s.cmd]) if {
	some s in segments
	not known_command(s.cmd)
	not s.cmd in shell_keywords
}

shell_keywords := {"for", "do", "done", "while", "until", "if", "then", "else", "elif", "fi", "case", "esac", "select", "function"}

segment_denials[s.cmd] contains "shell control flow (for/while/if/case) is not allowed: run one command per call, or pass several files to one command (cat a b c)" if {
	some s in segments
	s.cmd in shell_keywords
}

segment_denials[s.cmd] contains sprintf("find %s is not allowed", [a]) if {
	some s in segments
	s.cmd == "find"
	some a in s.argv
	a in find_denied
}

segment_denials[s.cmd] contains "sed -i is not allowed (use the edit tool)" if {
	some s in segments
	s.cmd == "sed"
	some a in s.argv
	startswith(a, "-i")
}

segment_denials[s.cmd] contains "only sed -n is allowed" if {
	some s in segments
	s.cmd == "sed"
	not "-n" in s.argv
}

segment_denials[s.cmd] contains sprintf("git %s is not allowed (read-only git only)", [arg(s.argv, 1)]) if {
	some s in segments
	s.cmd == "git"
	not arg(s.argv, 1) in git_read
}

segment_denials[s.cmd] contains sprintf("%s %s writes a file (not allowed)", [s.cmd, a]) if {
	some s in segments
	s.cmd in {"git", "sort", "tree"}
	some a in s.argv
	output_flag(s.cmd, a)
}

segment_denials[s.cmd] contains reason if {
	some s in segments
	s.cmd in write_commands
	some p in s.paths
	not creates_scope_directory(s.cmd, p)
	some reason in write_denials(p)
}

# Creating a directory that leads into the write scope writes no content.
creates_scope_directory("mkdir", p) if {
	ctx.active != null
	p.inside
	not protected(p.rel)
	some g in ctx.scope_globs
	startswith(g, concat("", [trim_suffix(p.rel, "/"), "/"]))
}

segment_denials[s.cmd] contains "python is allowed only as: python -m pytest|py_compile|compileall|app.core.routes" if {
	some s in segments
	s.cmd in python_commands
	not python_ok(s.argv)
}

segment_denials[s.cmd] contains sprintf("./lih %s is not an agent command", [arg(s.argv, 1)]) if {
	some s in segments
	s.cmd in lih_commands
	not arg(s.argv, 1) in lih_subcommands
}

segment_denials[s.cmd] contains "cd may not leave the candidate" if {
	some s in segments
	s.cmd == "cd"
	some p in s.paths
	not p.inside
}

output_flag("git", a) if startswith(a, "--output")

output_flag("sort", a) if a == "-o"

output_flag("sort", a) if startswith(a, "--output")

output_flag("tree", a) if a == "-o"

default arg(_, _) := ""

arg(argv, i) := argv[i] if count(argv) > i

python_ok(argv) if {
	argv[1] == "-m"
	argv[2] in python_modules
}

default allow := false

allow if count(deny) == 0

decision := {
	"allow": allow,
	"reasons": sort([r | some r in deny]),
}
