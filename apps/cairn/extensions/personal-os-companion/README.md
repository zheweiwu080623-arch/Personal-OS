# Personal OS Companion — VS Code Extension

Local-only context adapter for R3.

## Commands

- `Personal OS: Connect Companion`
- `Personal OS: Disconnect Companion`
- `Personal OS: Refresh Context`
- `Personal OS: Share Selection with Personal OS`

The default context contains workspace roots, repository, branch/commit, active file metadata,
selection range/length/hash and diagnostic counts. It never sends terminal history,
environment variables, credentials or full file content. Selection text is sent only after an
explicit confirmation command.

The extension reads the authenticated loopback session from `personalOS.sessionFile` or
`PERSONAL_OS_COMPANION_SESSION_FILE`. The runtime file contains a short-lived random token and
must never be committed.
