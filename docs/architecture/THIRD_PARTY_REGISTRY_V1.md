# Third-Party Component Registry v1

## Purpose

`third_party/registry.toml` is the authoritative machine-readable register of
external code and libraries considered by the project. `THIRD_PARTY.md` remains
the human-readable reuse review, while the registry is the source checked by
tests and the validation CLI.

## Required component fields

Each component has a stable id, display name, HTTPS upstream URL, SPDX licence
expression (or `NOASSERTION` / `LicenseRef-Varies`), reuse mode, and notes.
Reviewed commits and local adapter paths are recorded whenever available.

Allowed modes are `DEPENDENCY`, `VENDOR_ADAPT`, `REFERENCE`, `REJECT`, and
`EVALUATE`. A `DEPENDENCY` or `VENDOR_ADAPT` entry must have an explicit licence
expression and a reviewed Git commit or tag. Unlicensed code is necessarily
`REFERENCE`, `REJECT`, or `EVALUATE` until its licence is clarified.

## Validation

Run from the repository root:

```powershell
conda run -n reconstellate-py312 python -m reconstellate_services.third_party_registry
```

The validation is also part of the test suite. Before an external component is
installed, vendored, or adapted, update the registry with its exact reviewed
commit, licence evidence, adapter path, and any local modifications.
