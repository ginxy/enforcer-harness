@echo off
title GROK3 enforcer-s2-calls
set "GROK_HOME=%USERPROFILE%\.grok3"
if not exist "%GROK_HOME%\auth.json" ( echo third account not signed in & exit /b 4 )
cd /d "C:\Users\espos\Documents\enforcer-harness"
"C:\Users\espos\.grok\bin\grok.exe" --always-approve --no-plan --reasoning-effort xhigh --cwd "C:\Users\espos\Documents\enforcer-harness" "Read and execute docs\lanes\grok3-s2-calls.md exactly. Write only the output file it names, then append the one board line it names. Stop when that board line is the last line of docs\board\inbox.log."
