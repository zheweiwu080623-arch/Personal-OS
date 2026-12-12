# License Scope

The root MIT license applies to the existing Personal-OS repository files and to
components that explicitly declare MIT or a compatible license.

Cairn-owned code is MIT. The migrated Cairn distribution also contains vendored
DOMPurify under `MPL-2.0 OR Apache-2.0`, and MIT-licensed KaTeX and marked
assets. Their own license files are retained under `apps/cairn/public/vendor/`.

It does not automatically relicense:

- University OS;
- Agent Relay;
- Personal OS Platform;
- F1 Contract Baseline;
- Dataset Recorder;
- UOS Metadata Projection;
- CWP;
- third-party templates or runtimes with separate terms.

Every migrated component must have an explicit license entry in
`components.json`. Public distribution remains blocked for components marked
`Unlicensed` or `Unknown`.
