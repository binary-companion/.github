# Binary Companion shared configuration

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/binary-companion/.github/badge)](https://scorecard.dev/viewer/?uri=github.com/binary-companion/.github)
[![OSPS Baseline](https://github.com/binary-companion/.github/actions/workflows/osps-baseline.yml/badge.svg?branch=main)](https://github.com/binary-companion/.github/actions/workflows/osps-baseline.yml)

Organization defaults and reusable workflows for Binary Companion repositories. Public: never put secrets or internal infrastructure detail here.

How work is tracked (issues, the TimeTug and Libraries projects, manual tasks): see the `tracking-work-in-issues` skill in [binary-companion/timetug](https://github.com/binary-companion/timetug/blob/master/.agents/skills/tracking-work-in-issues/SKILL.md). The sweeper (`.github/workflows/sweep.yml`) tracks every repository that has a `.github/tracking.yml`; a repository adds the `pr-check` workflow from `docs/pr-check-caller.yml` and the `track` workflow from `docs/track-caller.yml`, which updates the board and parent issues the moment an issue is opened, closed or reopened (the sweeper reconciles whatever events miss).

Release governance for the standalone Rust library `inference-connectors` (ownership, required checks, what is not authorized): see [`docs/library-release-governance.md`](docs/library-release-governance.md).

## This repository's own tracking

`.github/tracking.yml` routes issues in this repository to the [Repository Governance board (Project 4)](https://github.com/orgs/binary-companion/projects/4) and to nothing else. A project ref is matched by organization and project title (`binary-companion/Repository Governance`), never by project number, so the title is what has to stay right. Other repositories keep whatever their own `.github/tracking.yml` lists; changing this file changes only this repository.

`.github/workflows/track.yml` is the documented caller (`docs/track-caller.yml`) with the action pinned to `ceada9bfe72e417a457114c66d2d40ff3fa1240e`. It runs on issue events only, so it runs from `main`; it holds no key itself and reads `APP_ID`/`APP_PRIVATE_KEY` from the `tracking` environment, which is limited to `main`. The workflow reuses the existing tracking App. Verify its access to Project 4 during rollout without changing the App installation or permissions.

Existing cards are never removed or moved: the tracking code only adds items and sets fields. What a routing change does cause is backfill — the next sweep adds every issue of this repository it scans (open issues, plus issues completed in the last seven days, as Done) to the projects now listed here. On the first sweep after this change that backfills this repository's recent issues onto Repository Governance; cards those issues already have on other projects stay where they are.
