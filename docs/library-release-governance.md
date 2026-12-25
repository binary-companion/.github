# Release governance: inference-connectors

Scope: [binary-companion/inference-connectors](https://github.com/binary-companion/inference-connectors), the standalone Rust library. Provisioning is tracked in [binary-companion/.github#33](https://github.com/binary-companion/.github/issues/33). This document records the current state and what is still undecided. It grants no permission to publish anything.

## Release ownership

Release ownership is a named, recorded responsibility, not an implicit one. No owner is named here yet; the owner is to be recorded in this document when decided.

Producing a GitHub release is a separate gate from merging a pull request. A merged pull request is not a release.

## Current release procedure

The repository has no dedicated release workflow. Its workflows are `ci.yml`, `pr-check.yml` and `track.yml`. Today a release is a manual tag plus a GitHub release; the one release so far is `0.1.0`.

Adding an automated release workflow requires its own decision. It is undecided.

## crates.io

Publishing to crates.io is not authorized. It is a separate future gate that requires explicit approval from the owner. Nothing in this document or in issue #33 grants it.

## Required checks on `main`

The "Protect main" ruleset requires these status checks, with branches up to date before merging:

- `linux`
- `macos`
- `windows-x64`
- `rust-lint`

The ruleset requires zero approving reviews, by design: the organization has a single maintainer. Review is therefore a process norm, not an enforced gate.

## Tags and downstream pins

Downstream consumers should pin exact released versions. In this organization the existing libraries are consumed that way: `timetug` pins `timetug-shared` by `exactVersion`, and `timetug-shared` pins `calendar-connectors` by exact version. `inference-connectors` has no downstream consumer yet — adopting it from TimeTug is tracked separately, so its pin style is not yet established.

A published tag must therefore never be moved, deleted and recreated, or re-published. A fix ships as a new version.

See also [README.md](../README.md) for how work in this organization is tracked.
