# Personal OS Word Companion Bridge

This folder is a read-only Office Add-in bridge for Microsoft Word Desktop. It is not the Personal OS main GUI. The independent `PersonalOSCompanion.exe` window remains the only Companion overlay; this task pane exists only to keep Office.js connected to the authenticated loopback bridge.

## Boundary

- Reads document URI/name, optional file properties, selection length and a locally computed SHA-256 selection hash.
- Hashes selected text locally and discards it. Automatic context publication never includes selection text.
- Sends actual selected text only after the user clicks **Share Selection with Personal OS…** and confirms the browser modal.
- Never requests full-document content, writes the document, opens arbitrary files, reads credentials or stores the session token.
- Keeps the session token in the current page's JavaScript memory only. Reloading the task pane requires the token again.

## Package

- `manifest.xml`: classic Office Add-in manifest, `ReadDocument`, loopback source `http://127.0.0.1:38974/word-companion/taskpane.html`.
- `taskpane.html/css/js`: minimal connection and privacy controls.
- `src/context-provider.js`: Office.js/Word context observation and optional member probes.
- `src/bridge-client.js`: authenticated loopback client using `personal-os-word-extension`.
- `test/`: Node tests for schema, privacy, explicit sharing and client isolation.

## Run tests

```powershell
cd "<PERSONAL_OS_ROOT>\work\task-branches\cross-app-peer-overlay\apps\cairn\extensions\personal-os-word-companion"
node --test test\*.test.js
```

## Developer sideload on Windows

Real Word validation requires a trusted HTTPS origin in production. This isolated preview deliberately uses the loopback HTTP bridge at port 38974 and must not weaken Office's production trust policy.

1. Start the isolated R3.1 preview and keep the native Companion bridge running.
2. Open Word Desktop → **File → Options → Trust Center → Trust Center Settings → Trusted Add-in Catalogs**.
3. Register a trusted catalog containing this package's `manifest.xml`. For local development Microsoft's supported route is a trusted network share or a developer-sideload policy; do not disable Protected View or global security controls.
4. Open **Insert → My Add-ins → Shared Folder**, choose **Personal OS Word Bridge**, and open the task pane.
5. Read the loopback URL and one-time token from `work\tmp\task1-r31-preview\companion-session.json`; enter them in the pane. Do not paste the token into logs or screenshots.
6. Verify document name, selection length/hash, modified state, explicit sharing, disconnect/reconnect and that the document remains unchanged.

If Office policy, a trusted certificate, or the catalog UI blocks activation, record `BLOCKED_REAL_HOST_ACTIVATION`. Passing Node tests is **not** a real Word host pass.

## Supported API observations

The provider uses stable `Word.run`, `document.getSelection()` and range metadata. Optional members (`getFileProperties`, `document.url`, `saved`, `mode`, `selection.paragraphs`) are probed independently and reported in `capabilities.read_support`. A rejected optional member becomes `UNKNOWN_UNSUPPORTED`; it is never guessed. Heading outline probing is an explicit on-demand function and is not part of automatic publication.
