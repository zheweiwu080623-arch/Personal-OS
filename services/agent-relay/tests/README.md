# Relay Test Prerequisites

The deterministic test suite requires:

- Python 3.11 or newer with UTF-8 support.
- Git available on `PATH`.
- A writable system temporary directory.
- No Codex or DSH executable is required.
- No developer-specific `CODEX_BIN`, `DSH_BIN`, `CODEX_HOME`,
  `DSH_AUTH_PATCH`, or `RELAY_*` override is required.

Run the clean-environment suite:

```powershell
python -X utf8 run_phase4_tests.py
```

Run the tests with the caller's environment for diagnosis:

```powershell
python -X utf8 -m unittest discover -s tests -v
```

Run the deterministic Phase A pipeline acceptance scenario:

```powershell
python -X utf8 run_phase_a_pipeline_e2e.py
```

That scenario intentionally enables the synthetic provider shims. It proves
pipeline and review-contract behavior only. It is not evidence that real DSH
has OS-level read isolation.

The tests create disposable repositories under the system temporary directory.
They do not modify production Cairn, University OS, Pigeon, or Research Runner
state.
