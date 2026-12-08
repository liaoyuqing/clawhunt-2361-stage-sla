# Sales stage SLA & overdue scan (ClawHunt order 2361)

A small FastAPI service that keeps a per-site table of stage time limits for the sales
pipeline and a background scan job that warns owners, marks leads overdue and escalates
when a lead sits in one stage for too long.

- Pipeline stages: `new`, `contacted`, `visit_scheduled`, `quoting`, `contracting`.
- Default limits: `new` 24h, `contacted` 7d, `visit_scheduled` 14d, `quoting` 14d, `contracting` 14d.
- Reminder threshold defaults to 80% of the limit and is configurable per stage.
- Notifications go through a stub notifier that persists one row per message in
  `notification_log`; the transport can be swapped later without touching the scan logic.

Stack: Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16 (SQLite is supported
for local runs and tests).

## Layout

```text
app/
  api/stage_sla.py          GET/PUT /api/sales/stage-sla, GET /api/sales/stage-sla/changes
  services/stage_sla.py     read defaults, replace the group, write the config change log
  services/stage.py         change_lead_stage(): stage log + overdue reset
  services/scan.py          scan_stage_overdue(): warn / overdue / escalation sweep
  deps.py                   identity header, role checks, site-manager check, clock
  notifications.py          stub notifier + NotificationMessage
  models.py                 sla, lead, stage log, reminder, change log, notification tables
  jobs/scan_stage_overdue.py  CLI: --once / --loop / --interval
migrations/                 0001_initial (7 tables, partial unique index, stage log index)
tests/                      pytest suite (AC1-AC4, scope, config, migrations)
scripts/demo_walkthrough.py end-to-end demo with a frozen clock
scripts/ac_evidence.py      HTTP evidence for the role check (AC4)
```

## Quickstart

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # Windows; use .venv/bin/pip on POSIX

# SQLite, no external database needed
set SALES_DATABASE_URL=sqlite+pysqlite:///./sales_dev.db
.venv/Scripts/alembic upgrade head
.venv/Scripts/uvicorn app.main:app --port 8000
```

PostgreSQL: set `SALES_DATABASE_URL` to a psycopg URL and optionally `SALES_DB_SCHEMA`
to keep every table inside one schema:

```bash
set SALES_DATABASE_URL=postgresql+psycopg://user:password@host:5432/database
set SALES_DB_SCHEMA=sales_2361
.venv/Scripts/alembic upgrade head
```

Environment variables:

| variable | meaning | default |
| --- | --- | --- |
| `SALES_DATABASE_URL` (or `DATABASE_URL`) | SQLAlchemy URL | `sqlite+pysqlite:///./sales_dev.db` |
| `SALES_DB_SCHEMA` | PostgreSQL schema, created by Alembic | none (public) |
| `SALES_SCAN_INTERVAL_SECONDS` | loop interval of the scan job | `1800` |
| `SALES_DEFAULT_REMIND_PCT` | fallback reminder threshold | `80` |

## API

All endpoints require the `X-User-Id` header with an existing, active user id.
Roles: `consultant`, `supervisor`, `site_manager`, `org_admin`.

### `GET /api/sales/stage-sla?site_id=<uuid>`

Returns the effective five rows for a site. Stages without a stored row are returned with
the defaults and `source="default"`; stored rows return `source="configured"`.
Every role can read.

### `PUT /api/sales/stage-sla`

Replaces the whole group for one site. The body must contain exactly the five stages, each
once (422 otherwise); `limit_hours` is 1..8760 and `remind_owner_at_pct` is 1..100.
Only the site manager of that site (or an org admin) may call it; anybody else gets 403,
including consultants and supervisors. The call soft-deletes the previous rows, inserts the
new five rows and appends one `config_change_log` row with before/after snapshots and the
actor id, all in one transaction.

```json
{"site_id": "<uuid>", "items": [
  {"stage": "new", "limit_hours": 36, "remind_owner_at_pct": 70, "enabled": true},
  {"stage": "contacted", "limit_hours": 168, "remind_owner_at_pct": 80, "enabled": true},
  {"stage": "visit_scheduled", "limit_hours": 336, "remind_owner_at_pct": 80, "enabled": true},
  {"stage": "quoting", "limit_hours": 336, "remind_owner_at_pct": 80, "enabled": true},
  {"stage": "contracting", "limit_hours": 336, "remind_owner_at_pct": 80, "enabled": true}]}
```

### `GET /api/sales/stage-sla/changes?site_id=<uuid>&limit=20`

Returns the newest configuration changes for the site (before/after JSON, actor, timestamp).

## Scan job

```bash
.venv/Scripts/python -m app.jobs.scan_stage_overdue --once
.venv/Scripts/python -m app.jobs.scan_stage_overdue --loop --interval 1800
```

One sweep:

1. Loads leads that are not in a terminal stage (`lost`, `signed`), not in the public pool
   and not soft-deleted.
2. Resolves the stage limit from the site's configured row; missing rows fall back to the
   defaults. Rows with `enabled = false` are skipped and counted.
3. Measures the dwell time from the newest stage log of the lead's *current* stage
   (`entered_at`, falling back to `created_at`).
4. Emits at most three levels per stage entry, each exactly once:
   - `sla_warn` at `remind_owner_at_pct` of the limit, to the lead owner (or the site
     manager when the lead has no owner);
   - `sla_overdue` at 100%, marks `overdue = true` / `overdue_since`, and notifies the
     owner's supervisor, else the site manager, else an org admin;
   - `sla_escalation` at 200%, one extra reminder to the same escalation chain.
5. Deduplicates on `(stage_log_id, level)` with a unique index: a sweep that runs again
   after the reminder was sent reports `duplicates_suppressed` instead of sending twice.
   The same guard makes concurrent sweeps safe.

Changing a lead's stage clears `overdue` and its `overdue_since` timestamp; the new stage
entry starts a fresh reminder budget. The sweep never touches `lost`, `signed` or
public-pool leads.

`--once` prints the report as JSON: `scanned`, `warned`, `overdue_marked`,
`overdue_notified`, `escalated`, `skipped_disabled`, `unrouted`, `duplicates_suppressed`.

The notifier is `DatabaseNotifier` (`channel="stub"`): it writes `notification_log` and
logs the message. Swap it for a real channel by implementing the `Notifier` protocol.

## Tests

```bash
# SQLite (fast, migration test skipped)
.venv/Scripts/python -m pytest -q

# PostgreSQL 16
set TEST_DATABASE_URL=postgresql+psycopg://user:password@host:5432/database
set TEST_DB_SCHEMA=clawhunt_2361_test
.venv/Scripts/python -m pytest -q
```

Tests use a `FrozenClock` injected through the FastAPI dependency, so every threshold is
checked at an exact simulated minute instead of by sleeping.

## Acceptance mapping

| AC | Evidence |
| --- | --- |
| AC1 80% warns the owner, 100% notifies the supervisor | `tests/test_scan_ac1.py`, `docs/checks/demo-pg16.log` |
| AC2 repeated sweeps do not resend a level for the same stage entry | `tests/test_scan_ac2.py` |
| AC3 a stage change clears `overdue` | `tests/test_scan_ac3.py` |
| AC4 a consultant's PUT is 403 | `tests/test_stage_sla_config.py`, `docs/checks/ac-states.log` |

`docs/checks/` also holds the raw pytest, Alembic and demo output captured on PostgreSQL 16.
