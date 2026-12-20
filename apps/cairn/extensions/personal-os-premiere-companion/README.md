# Personal OS Premiere Pro Companion Bridge

This UXP panel is a lightweight, read-only context provider for Adobe Premiere Pro. It is not the Personal OS main interface. The one shared `PersonalOSCompanion.exe` overlay remains the only Companion GUI.

## Editing boundary

The plugin only reads official Premiere project, sequence and selected TrackItem metadata. It never deletes, moves or inserts clips, changes effects or settings, moves the playhead, exports, saves a project, reads media bytes or uploads an asset library. `proposeEdit` and `applyApprovedEdit` remain unsupported.

Every optional member is runtime-probed. If a member is missing or throws, its field stays `null`/`UNKNOWN_UNSUPPORTED` and `capabilities.api_probe` records why. Nothing is guessed from a sequence or file name.

## Package

- `manifest.json`: UXP manifest v5, PPRO host, one dockable connection panel, network permission limited to `http://127.0.0.1:38974`.
- `plugin.js` / `index.html` / `panel.css`: connect, refresh, disconnect and two-step explicit timeline sharing.
- `src/context-provider.js`: official-object probing and typed video context.
- `src/bridge-client.js`: authenticated client using `personal-os-premiere-uxp` and unique request IDs.
- `test/`: contract, privacy, least privilege and client isolation tests.

## Tests

```powershell
cd "<PERSONAL_OS_ROOT>\work\task-branches\cross-app-peer-overlay\apps\cairn\extensions\personal-os-premiere-companion"
node --test test\*.test.js
```

These tests use a deterministic host mock. They are **not** a real Premiere UXP host pass.

## Load in Premiere Pro

1. Install Adobe UXP Developer Tool separately; it was not present in the audited environment.
2. Enable Developer Mode in the UXP Developer Tool.
3. Choose **Add Plugin**, select this folder's `manifest.json`, then **Load** or **Load & Watch**.
4. Open the plugin's **Personal OS Bridge** panel in Premiere Pro 2026 (installed version audited: `26.0.0.72`).
5. Start the isolated R3.1 preview, read the loopback URL and one-time token from `work\tmp\task1-r31-preview\companion-session.json`, and enter them in the panel. The token stays in panel memory only.
6. Verify active project/sequence, runtime probe results, selected clips, explicit timeline sharing, disconnect/reconnect and that the project remains unchanged.

Do not install this development package into a production user profile automatically. If the UXP Developer Tool is absent or the host rejects the manifest/API members, record `BLOCKED_BY_MISSING_UXP_DEVELOPER_TOOL` or `BLOCKED_REAL_HOST_TEST`; do not treat mock tests as host acceptance.

## Supported version matrix

| Premiere version | Package status | API status | Evidence |
| --- | --- | --- | --- |
| 26.0.0.72 (installed) | Package schema prepared | `NOT_RUN`: UXP Developer Tool absent | Installation audit only |
| 25.0.0 and later declared by manifest | Declared minimum | Per-member runtime probes | No real host execution recorded |
| Earlier than 25.0.0 | Unsupported by manifest | Unknown | Not tested |

The runtime probe is deliberately conservative across minor releases. Fields rely only on members that are callable in the running host; unsupported members are surfaced instead of substituted.
