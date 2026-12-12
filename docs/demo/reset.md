# Demo Reset

1. Stop the local Cairn process.
2. Confirm `PLANNER_DATA_DIR` points to the disposable `.demo-data` directory.
3. Move or remove only that isolated directory using the operator's normal
   reversible file-management process.
4. Start Cairn again with a new empty data directory.

Do not use a broad recursive delete against a home directory, workspace root,
or an existing personal data store.

The repository contains component source but no live user runtime state. Do not
reset or clean a source component checkout; use only the explicit isolated demo
directory.
