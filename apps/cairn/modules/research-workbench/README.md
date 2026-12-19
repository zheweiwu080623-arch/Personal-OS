# Research Workbench P0

This module implements the front-end architecture for **Winter Agent Systems
Research**: one shared Experiment / Run / Trace / Finding kernel with three
domain-specific monitors.

## Pages

- Control Room
- Experiments
- Experiment detail: Overview, Design, Live Monitor, Runs, Compare, Findings,
  Artifacts
- Runs & Compare
- Workflow Studio (read-only runtime view; the full editor is P1)
- Datasets
- Findings
- Resources
- Settings

The Research Entries use hash routes under `#research-workbench/` so a selected
Experiment tab, Run drawer or Finding drawer survives reload and browser Back.

## Data boundary

This P0 slice uses the static `demo-data.js` snapshot because no real Research
Control Plane, Worker heartbeat stream or Provider Gateway API exists yet.
Every screen is visibly labelled `DEMO SNAPSHOT · Control Plane not connected`.
Controls with side effects are disabled and never claim success. The UI only
performs local, reversible view interactions: navigation, filtering, selecting
runs for Compare, opening Trace/Finding drawers and copying a config snapshot.

No API key, Authorization header or unmasked secret is stored or rendered.

## Themes

The module reads the existing classic app theme (`body[data-theme="p5"]` or
`body[data-theme="p3r"]`) and switches with `window.__cairnApplyTheme`. Both
themes share the same DOM, component states and information hierarchy.
