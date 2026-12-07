@echo off
title GROK2 enforcer-final-review
set "GROK_HOME=%USERPROFILE%\.grok2"
if not exist "%GROK_HOME%\auth.json" ( echo second account not signed in & exit /b 4 )
cd /d "C:\Users\espos\Documents\enforcer-harness"
"C:\Users\espos\.grok\bin\grok.exe" --always-approve --no-plan --reasoning-effort xhigh --cwd "C:\Users\espos\Documents\enforcer-harness" "Read and execute docs\lanes\grok2-final-review.md exactly. Write only the output file it names. Stop when that file ends with the line review done and the board line is appended."
