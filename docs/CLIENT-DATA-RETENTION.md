# Client data retention: impact map (Baseline)

Policy: deactivating a client starts a retention period (60 days, `CLIENT_RETENTION_DAYS`, defined once in `services/shared/client_retention.py`). During the period the client is read-only and can be restored by a Platform Admin. When `purge_after` passes, a daily job deletes everything linked to the client.

## How each area is affected while deactivated

| Area | What happens on deactivate | On restore |
| --- | --- | --- |
| Client row (`clients`) | `is_active=false`, `deactivated_at`, `deactivated_by`, `purge_after = now + 60 days` | Fields cleared, `is_active=true` |
| Users of the client | Sign-in, MFA completion, onboarding, refresh and API key exchange refused (DB function `baseline_client_is_active`). Existing access tokens refused everywhere through a Redis flag `auth:client_deactivated:<id>` checked in `token_denylist.is_revoked`. Every user's sessions revoked | Flag cleared, users can sign in again. Old refresh tokens stay revoked |
| API keys | Kept, but the key exchange refuses them | Work again |
| Collection (enrolment tokens, asset agents) | Revoked | Stay revoked. New tokens through the existing token flow |
| Alert evaluation, escalation, notifications | Skipped for the client (metric worker, escalation worker, manual escalation) | Resume |
| Scheduled reports | Skipped by `check_due_schedules`; schedule rows untouched | Resume. A schedule that came due while paused may run once on restore |
| Uploads | New uploads refused (409) | Allowed |
| Dashboards, overview stats, lists | Client hidden from default client list, assets list, alerts list, estate summary | Shown again |
| Clients page | Only under the new "Deactivated" status filter, with a "Deletes in N days" pill | Normal |
| Client detail | Platform Admins can open it read-only, with a notice and "Restore client". Writes to the client, its BUs, SGs, assets and collection settings return 409 | Editable |

## What the purge deletes (dependency order)

Metrics database (through the owner function `baseline_purge_client_metrics`, system context only): `live_samples`, `live_processes`, `metric_readings`, `metric_baselines` (and `metric_aggregates`/`metrics` if present), the materialized rows of the `live_samples_5m` and `live_samples_1h` continuous aggregates, and `metric_asset_tenants`.

Object storage (MinIO): every file referenced by the client's `upload_records`, `reports` and `scripts` (`minio_path`). A missing object counts as deleted; any other error stops that client's purge and rolls it back, so it is retried the next day.

Metadata database, one transaction per client:
1. Alerts: `alert_timeline`, `alerts`, `metric_alert_states`, `metric_silences`, `metric_alert_rules`, `maintenance_windows`, `oncall_schedules`, `alert_policies`
2. Analytics: `health_rules`, `check_results`, `synthetic_checks`, `discovered_hosts`, `live_logs`, `live_dashboards`, `health_scores`
3. Reports: `reports`, `report_schedules`, `report_layouts`
4. Uploads: `output_file_analyses`, `upload_records`
5. Collection: `collection_samples`, `asset_agents`, `asset_collection_settings`, `enrolment_tokens`, `collection_client_settings`, `collection_preferences`
6. Workspace: `scripts`, `rulebooks`, `workspace_report_templates`
7. Hierarchy: `assets`, `system_groups`, `business_units`
8. People: `api_keys`, `user_consents`, `member_invites`, `users`, `custom_roles`
9. `clients`

Then one audit event: action DELETE, resource `client`, `details.event = client_purged` with the client name, rows deleted per table, metric rows deleted and objects deleted.

## What is kept

- `audit_logs` for the client (tenant_id stays, `user_id` becomes NULL through the existing FK, `user_email` is kept), plus the final `client_purged` event.
- Global data: platform and system settings, system types and versions, global report templates, VIOS support dates, global (unowned) scripts.

## Surprises found

- Most client tables have no foreign key to `clients`, so a plain `DELETE FROM clients` would have left almost everything behind. The purge deletes each table explicitly.
- `scripts.client_id` is `ON DELETE SET NULL`: deleting a client would have turned its private scripts into shared scripts visible to every tenant. The purge deletes them first.
- `upload_records.client_id` and `asset_id` are VARCHAR, not UUID.
- Deleting raw hypertable rows does not clear continuous aggregate rows; the purge clears the materialization tables too.
- The app role has no access to the metrics tables (locked down by analytics migrate), so metric deletes go through an owner function that only runs in system context.
- `PATCH /clients/{id}` used to accept `is_active=false`, a soft delete with no retention. It now returns 422 and points to the deactivate action. `DELETE /clients/{id}` now deactivates.
- Clients made inactive before this change have no `purge_after`, so they are never purged automatically. They stay blocked; restore and deactivate again to start the clock.
- Zoho CRM: nothing is deleted in Zoho. Only the local client row (with its `zoho_account_id`) goes.

## Role decision

Deactivate and restore are Platform Admin only, the same as creating a client. A Client Admin deactivating their own client would lock out their whole organisation with no way back.

## Scheduling

Celery beat entry `purge_deactivated_clients_daily` runs `purge_deactivated_clients_task` every day at 03:30 (Celery time, UTC). It runs in the existing `celery-beat` and `celery-worker` containers, which `make up` and `docker compose up` already start. The job also re-checks the Redis block flags every day, so a Redis flush cannot unblock a deactivated client for more than a day.
