# Workspace migration status

The standalone Together source was copied from the private Prismo Home development workspace on December 17, 2026. The subsequent scheduling, family records, printable report, and parent UI changes are now included here. Generic internal parent and child roles replace household identifiers in the distributable source and fictional demo.

| Area | Status |
| --- | --- |
| Standalone server, UI, models, tests, and sample data | In this repository |
| Scheduling and family records feature work | In this repository |
| Optional Home desktop adapter | Source copied to `integrations/home/`; installed Home still uses its own files |
| Live account, Home, and Supperlist databases | Remain outside Git on the owner's machine; not copied here |
| Installed Home app and local Together service | Still use the private workspace and its existing account identifiers |

The public code's generic internal roles use different IDs from the existing private installation. Pointing this checkout at the live Home database without a reviewed data migration would make old records inaccessible or conflict with SQLite checks. Keep the installed service on its current source until an offline, backed-up database migration and two-account readback are complete. No personal data is needed for someone else to run the standalone demo or start a new household.

The prior public Git history contained personal identifiers and artwork. The public `main` branch was replaced with a single clean-root commit. A prior commit was still accessible by its full SHA through GitHub's API immediately after the rewrite. GitHub Support may need to remove cached views; third-party clones cannot be recalled. This repository's current tree and reachable `main` history do not include the earlier content.
