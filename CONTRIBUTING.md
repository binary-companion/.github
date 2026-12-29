# Contributing to Binary Companion shared configuration

Thanks for helping improve organization defaults and shared workflows. This is a public
repository: never put secrets or internal infrastructure detail in issues, pull requests or
workflow files.

## Checks

```sh
python -m pip install -r scripts/tracking/requirements-test.txt
python -m pytest scripts/tracking/tests -q
```

## Pull requests

- Open pull requests against `main`; do not push directly to `main`.
- Keep each pull request focused, and explain the reason for the change.
- Pin third-party actions to a full commit SHA, and keep workflow permissions minimal.
- Do not add secrets to pull request workflows. Use environments with access limited to
  the branches that need them.
- Test tracking changes with the tests above before merge.
- All required CI checks must pass before merge.
