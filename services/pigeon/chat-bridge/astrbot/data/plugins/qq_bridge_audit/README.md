# QQ Bridge Audit Plugin

This local AstrBot plugin records sanitized lifecycle telemetry for the WebUI
and QQ Official Bot smoke tests.

## Provenance and license

This plugin was authored locally for the Pigeon workspace. The package metadata
declares `author: Personal OS` and `license: MIT`; redistribution follows the
repository-level MIT notice in `services/pigeon/LICENSE`. It is an AstrBot
plugin created against the public extension interface and does not embed a
third-party plugin implementation. See `PROVENANCE.md` in this directory for
the migration record.

It records only:

- correlation ID
- platform and message type
- lifecycle stage and status
- model name and provider response ID
- elapsed time and tool-call count

It does not record message content, sender IDs, app IDs, secrets, access
tokens, request bodies, or model responses. The JSONL log rotates at 2 MiB and
retains five backups.
