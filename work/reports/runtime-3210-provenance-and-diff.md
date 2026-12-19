# Runtime 3210 Provenance and Diff

## Read-only process evidence

- Listener: `127.0.0.1:3210`; LAN/mobile listener on `3211`.
- PID `50768`, `node.exe`, command `node server.mjs`, started `2026-12-19 13:33:25`.
- Parent PID `19992`: `powershell.exe -File "D:\Personal OS establishment\cairn\tray.ps1"`.
- `cairn\tray.ps1:287` starts `node server.mjs` with `-WorkingDirectory $scriptDir`; `$scriptDir` is the tray script's parent, `D:\Personal OS establishment\cairn`.
- Therefore port 3210 is the non-Git resident copy, not any Git worktree. Read-only HTTP GET `/app.js` returned SHA-256 `14d5e2a1...6540`, identical to `D:\Personal OS establishment\cairn\public\app.js`, proving the served static asset comes from that directory.

## Hash comparison

| File | Resident 3210 copy | Git-backed snapshot |
| --- | --- | --- |
| `public/app.js` | `14d5e2a1a3e1b60bc4fcbfce3ad76dd2f6ed8c6ffba5125e02ffa2c995976540` | differs; adds initial `?tab=` and the full-workspace mode |
| `university_os/learning.py` | `40954f869cc9b8fe984757132f14a04cf60cabdadb8ed15175b55212f814cdcb` | differs; includes Learning Assignment/Examination validation |
| `apps/cairn/server.mjs` | same SHA-256 as snapshot before closure | same |
| `public/task-first-landing.js` | same as audit snapshot before closure | now changed only to add full-workspace button |
| `modules/learning-hub/learning-winter.js` | same as audit snapshot | now changed only to expose full-workspace button |

The `public/app.js` resident-vs-audit difference was limited to initial `?tab=` handling. The `learning.py` difference is an additive Assignment/Examination schema validation layer not present in the resident copy. The resident UI did not mix an old backend with new Git assets: its served `app.js` matches its own disk tree, and its parent launcher selects that tree.

## Safe verification decision

The resident 3210 copy was not overwritten, restarted or switched. The repair was started only from `work\fix-worktrees\intake-integrity-ui-reachability` on isolated port `35410` with synthetic data. No API key, cookie or real user record was printed or copied into evidence. A future switch requires a separately approved backup/diff/deployment plan; it is not part of this round.
