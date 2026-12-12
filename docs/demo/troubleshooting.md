# Demo Troubleshooting

## `node` is too old

Check:

```bash
node --version
```

Cairn requires Node.js 22 or newer.

## Port 3210 is occupied

Identify the process using the port, or stop the previously running Cairn
instance. Do not kill unrelated processes blindly.

## Tests fail in an unusual checkout path

Use a realistic repository checkout path. Some tests inspect whether local
runtime paths contain words such as `public`; use a private audit note when a
diagnostic worktree name causes a false failure, and rerun in a neutral path.

## University OS panel is unavailable

The source is present under `systems/university-os`, but the panel also requires
an explicitly configured local data directory and bridge. Never point a demo at
the real personal store.

## Dependency audit reports findings

This is a real Cairn dependency issue, not a documentation-site failure.
Record the resolved versions and audit date. Upgrade in a separate, tested code
change.
