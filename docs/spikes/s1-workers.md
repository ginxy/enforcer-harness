claude -p "Reply with the single word pong." exit 1 stdout contained pong: no
codex exec "Reply with the single word pong." exit 1 stdout contained pong: no
probe done

# Main session, after the lane window was closed
The grok3 process was already gone, so its exit code was not captured. The lane's own note supplies the command results:
- claude stdout: Credit balance is too low. Stderr also warned that a Write permission pattern in settings.json is not matched by file checks.
- codex stderr: Not inside a trusted directory and --skip-git-repo-check was not specified. This repo is not a git repo. The model was not reached.
- A retry of codex belongs to the main session, inside a trusted git directory or with that flag. Do not retry claude until the credit balance is restored.
