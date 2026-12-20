# Workspace migration status

The standalone Together source was copied from the private Prismo Home development workspace on December 17, 2026. The subsequent scheduling, family records, printable report, and parent UI changes are now included here. Generic internal parent and child roles replace household identifiers in the distributable source and fictional demo.

| Area | Status |
| --- | --- |
| Standalone server, UI, models, tests, and sample data | In this repository |
| Scheduling and family records feature work | In this repository |
| Optional Home desktop adapter | Source copied to `integrations/home/`; installed Home still uses its own files |
| Live account, Home, and Supperlist databases | Remain outside Git on the owner's machine; Together's own records use a separate private data directory |
| Installed Home app and local Together service | Home remains on its existing source; Together runs from a separate private development checkout with generic internal roles |

A local Together installation was moved to the private development checkout after SQLite backups, a role migration, and parent and child projection checks. Home supplies read-only calendar context; Together no longer writes its records into Home's database. The earlier source and databases remain outside Git for rollback. This public checkout is not the installed service. For another existing installation, back up both stores and verify parent and child views before changing its service source. No personal data is needed for someone else to run the standalone demo or start a new household.

The prior public Git history contained personal identifiers and artwork. The public `main` branch was replaced with a single clean-root commit. A prior commit was still accessible by its full SHA through GitHub's API immediately after the rewrite. GitHub Support may need to remove cached views; third-party clones cannot be recalled. This repository's current tree and reachable `main` history do not include the earlier content.
