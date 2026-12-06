# Security

## Reporting

Please do not open a public issue for a credential leak or a vulnerability.
Contact the repository owner privately with reproduction steps and the affected
version.

## Repository hygiene

- Never commit `.env`, cookies, session IDs, logs, screenshots or state files.
- Never commit `assets/res/`, `assets/v2/jarx/`, `assets/v2/classes/` or
  `assets/v2/template.bin`.
- Rotate any credential that was exposed before opening a report.
- The send path must only be used with an account and target you are authorized
  to automate.

## Supported versions

Only the latest commit on `main` is supported.
