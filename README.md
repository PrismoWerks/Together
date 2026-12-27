# Together

Together is a local, two parent family planning pilot. It includes a month calendar, a parent-approved one- or two-week overnight rotation, shared plans and decisions, meal slots, child messages, schedule change and vacation requests, private or shared busy blocks, expenses, family information, journal entries, exchange handoffs, and parent scoped JSON and printable exports. See the [feature roadmap](FEATURE_ROADMAP.md) for the OFW comparison and Google integration order, and [scheduling research](SCHEDULING_RESEARCH.md) for the event planning needs.

**Status:** Public source preview. You can run the standalone fictional demo below. Packaged public beta downloads are still pending. Follow [Releases](https://github.com/PrismoWerks/Together/releases) for updates.

This repository contains source and fictional sample data. It does not contain a live family's database, credentials, messages, photos, or backups. Runtime data defaults to `~/.local/share/together/` (or `$XDG_DATA_HOME/together/`). Set `TOGETHER_DATA_DIR` to use another directory outside the checkout. The app serves on `127.0.0.1` by default.

Keep one household per private directory. The server pairs `together.sqlite` with `home_shared.sqlite` in that directory. If you pass a custom account filename such as `--data /path/demo.sqlite`, the records file is `/path/demo.sqlite.home_shared.sqlite`. Earlier versions of `--data` used the default records directory even when the account file was elsewhere. Back up both files and verify which household owns the records before upgrading a custom setup. Together does not move or merge old files automatically.

## Preview

Captured from the public Together source running with a fictional family calendar and sample plans.

![Together calendar showing fictional family plans and overnight rotations](docs/screenshots/overview.png)

### More screenshots

Select an image to view it at full size.

| Week calendar and daily plans | Agreed schedule and change requests |
| --- | --- |
| [![Week calendar and daily plans](docs/screenshots/weekly-calendar.png)](docs/screenshots/weekly-calendar.png) | [![Agreed schedule and change requests](docs/screenshots/overnight-rotation.png)](docs/screenshots/overnight-rotation.png) |
| **Fictional child messages and parent notes** | **Shared meal proposals** |
| [![Fictional child messages and parent notes](docs/screenshots/shared-messages.png)](docs/screenshots/shared-messages.png) | [![Shared meal proposals](docs/screenshots/shared-meals.png)](docs/screenshots/shared-meals.png) |

## Run a fictional demo

Use Python 3.12. From the repository root:

```sh
python3 -m pip install -r requirements.txt
python3 -m together.sample_data /tmp/together-demo
TOGETHER_DATA_DIR=/tmp/together-demo python3 -m together.server serve
```

The sample command prints random passwords once. Open `http://127.0.0.1:8767/`. Choose an empty directory; the command refuses to overwrite existing data.

## Start your own household

Choose an empty private data directory and start the service:

```sh
TOGETHER_DATA_DIR="$HOME/.local/share/together" python3 -m together.server serve
```

Open `http://127.0.0.1:8767/` and choose a sign-in name and password in the setup screen. There is no default password. The first parent creates a one-use invitation in the app. The other parent chooses their display name and password when accepting. An existing parent can sign in with their saved display name or internal role, then change their sign-in name under **More → Sign-in & recovery**. `parent_one` and `parent_two` remain internal roles; the current pilot supports two parent accounts and two child slots, `child_one` and `child_two`. Child-facing labels still use those generic slots. Do not commit a household's names or data to this repository. Check the audience shown on every entry before saving.

To pair a child’s browser, run `python3 -m together.server pair-child child_one` with the same data directory as the server and enter the one-use code at `/kids`. A successful pairing signs the parent out of that browser. Other devices stay signed in. The child preview on the parent calendar leaves the parent account unlocked.

Google Calendar links open reviewable event drafts; they do not write events automatically. Google Drive and Docs links are pointers and do not change the document's sharing permissions. Automatic Calendar or Tasks sync, independent Google connections for both parents, reliable emergency notification, and remote hosting are not implemented. Urgent requests require the contact method in the family's own plan.

[Kuche](https://github.com/PrismoWerks/Kuche) grew out of Supperlist, the optional local meal connection. Each parent must use their own Supperlist account. This pilot's connector expects a Supperlist service on the same computer at `127.0.0.1:8766`; a remote or two household deployment needs a separate integration design.

## [Prismo Home](https://github.com/PrismoWerks/Home) integration

`integrations/home/` contains an optional desktop view adapter. `PRISMO_HOME_CHECKOUT` can explicitly select a compatible Home checkout for read-only calendar context. Together's accounts, plans, and messages use its own SQLite store, including when Home is selected. The local Together service runs from a separate private development checkout; this public checkout is not the installed service. See [SOURCE_MIGRATION.md](SOURCE_MIGRATION.md) before moving an existing installation. The standalone demo is the supported path for trying this public source.

## Checks

```sh
python3 -m unittest discover -q -s together -t .
```

The HTTP tests bind a loopback socket. For an optional browser check, install Python Playwright and its Chromium browser, then run `python3 -m together.check_session_ui`. It uses temporary fictional accounts to check sign-out across tabs, switching parents, and pairing a child. `together/preview_parent_ui.py` is an optional GTK/WebKit visual check.

## Current limits

This is a pilot, not a hosted service or a replacement for a required communication channel. The overnight rotation is a shared baseline; it does not model exchange times, holidays, or one-off custody exceptions yet. The model has fixed internal roles, and child display names are not configurable yet. It has no general sign-up, tested multi-device deployment, automatic Google sync, or verified child device pairing on hardware. Exports are snapshots of visible records, not certified or tamper-proof records.

## Part of the PrismoWerks family

This illustrative Home ecosystem preview of Together uses fictional data and sample controls. The separate product-specific screenshots above remain unchanged.

[![Together in the Home ecosystem preview](docs/screenshots/ecosystem-preview.png)](https://prismowerks.github.io/Home/together.html)

[Explore the product website](https://prismowerks.github.io/Home/together.html) · [Prismo Kids](https://github.com/PrismoWerks/Kids) · [Inventor City prototype](https://prismowerks.github.io/Home/kids.html#inventor-city)

## More from PrismoWerks

Explore [Home, Together, Küche, Prismo Kids and Prismocade](https://prismowerks.github.io/Home/) in the PrismoWerks product family.
