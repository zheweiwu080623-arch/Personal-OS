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
`components.json`. The owner's publication decision of 2026-12-12 publishes
University OS, Agent Relay, Platform, F1, Dataset Recorder and UOS Metadata
Projection without a redistribution license (`LicenseRef-Owner-AllRightsReserved`;
each carries an all-rights-reserved `LICENSE` notice). The Pigeon
`t2i_templates` are excluded from the public candidate pending provenance and
license confirmation.
