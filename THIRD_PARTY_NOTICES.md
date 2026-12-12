# Third-Party Notices

This repository is a mixed-source engineering monorepo, not a documentation-only
repository. Its root MIT license does not relicense imported components or
third-party assets. The migrated Cairn tree **does include** its vendored assets,
vendor license files and dependency lockfile. The component-level license status
is recorded in `docs/engineering/PUBLICATION_BOUNDARY_AUDIT.md` and
`LICENSE_SCOPE.md`.

Public Cairn `v1.2.0` declares no npm runtime dependencies. The protected local
Cairn working tree used for the broader dependency audit currently contains:

| Package | Verified version | License | Upstream |
| --- | --- | --- | --- |
| DOMPurify | `3.2.7` | `MPL-2.0 OR Apache-2.0` | <https://github.com/cure53/DOMPurify> |
| KaTeX | `0.16.22` | MIT | <https://github.com/KaTeX/KaTeX> |
| marked | `16.4.2` | MIT | <https://github.com/markedjs/marked> |

The migrated Cairn tree includes:

- `apps/cairn/public/vendor/dompurify/LICENSE`;
- `apps/cairn/public/vendor/katex/LICENSE`;
- `apps/cairn/public/vendor/marked/LICENSE.md`;
- `apps/cairn/package-lock.json` with the same three declared runtime dependencies.

Their upstream license terms apply. Cairn-owned code remains MIT; the aggregate
distribution expression in the Component Registry is
`MIT AND (MPL-2.0 OR Apache-2.0)`.

## Audit snapshot

`npm audit --omit=dev` on 2026-12-09 reports:

- one high-severity aggregate DOMPurify finding across multiple advisories;
- one low KaTeX finding;
- zero reported critical findings in the summary.

This is a Cairn runtime dependency issue. It is not fixed by monorepo migration
and requires a separately tested Cairn upgrade.

The screenshots are captures of the project UI. They were generated with the
local wallpaper layer disabled. Their provenance and publication boundary are
recorded in `screenshots/README.md`.
