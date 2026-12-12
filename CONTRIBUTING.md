# Contributing

Thanks for reviewing Personal OS.

## Issues

- Use public issues for architecture, documentation, and reproducibility;
- do not include personal data, credentials, private logs, or account details;
- provide a small, redacted reproduction when reporting a problem.

## Pull requests

1. Keep changes focused on the affected component or repository-level
   engineering assets.
2. Preserve the ownership invariants in [ARCHITECTURE.md](ARCHITECTURE.md).
3. Distinguish verified facts from proposals, estimates, and unknowns.
4. Run available tests and include the exact command and result.
5. Run `node scripts/verify-docs.mjs` before requesting review.
6. Update `components.json` when component version, commit, public visibility or
   verification changes.
7. Run a secret and personal-information scan in addition to the deterministic
   validator.

## Public-content gate

A change is not mergeable if it includes:

- credentials or credential-shaped values;
- personal data stores;
- runtime databases, mail, attachments, or browser profiles;
- private-key material;
- local user-home or device-specific paths;
- a claim of successful external action without a receipt and evidence.
