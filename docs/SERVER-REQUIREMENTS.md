# Baseline server requirements

This document sets out the hardware and software the production server needs, with the reasoning behind each figure. The numbers come from measuring the full stack (24 containers) running on Docker 29.7.2 with Compose 5.4.0 on 13 October 2026, after the smoke test (33/33) and the backup and failover test (16/16) had run against it.

## 1. Who needs to run the stack

Only the server. Developer laptops do not need to run the stack. The workflow is: push to GitHub, the server pulls, the server builds and runs. A laptop only needs Git and an editor. Running the full stack locally needs about 6 GB of free RAM and 20 GB or more of disk for images and build cache, which is why it is not part of the day to day workflow.

## 2. What was measured

### Memory at idle, per container

| Container | RAM |
|---|---|
| Kong (API gateway) | 972 MiB |
| Elasticsearch | 968 MiB (heap fixed at 512 MB by `ES_JAVA_OPTS`) |
| Kibana | 571 MiB |
| Six application services (auth, core, upload, analytics, alert, report) | 80 to 130 MiB each, about 615 MiB total |
| Celery worker and beat | 216 MiB |
| Filebeat | 137 MiB |
| TimescaleDB primary and replica | 154 MiB |
| MinIO | 95 MiB |
| Nginx, Grafana, Prometheus, Redis, exporters, backup and failover sidecars | about 200 MiB total |
| **Total** | **about 5.1 GB** |

Idle CPU is close to zero for everything except Elasticsearch and Filebeat, which spike to 1.8 to 1.9 cores each while indexing logs at startup.

### Disk

| Item | Size | Notes |
|---|---|---|
| Built images | about 6 GB | TimescaleDB image is 2.44 GB, each Python service 390 to 630 MB |
| All images including Elastic, Kibana, Kong, Grafana and others | about 16 GB | |
| Build cache after one full build | 3 to 4 GB | grows with every rebuild until pruned; it reached 76 GB on a dev machine |
| Metrics and metadata databases after tests | 22 MB | test data only |
| WAL archive after tests | 252 MB | grows with write volume |

### Built in retention

- Prometheus keeps 30 days (`--storage.tsdb.retention.time=30d`).
- Database backups keep 14 days, and never fewer than 2 base backups (`BACKUP_RETENTION_DAYS`, `BACKUP_KEEP_MIN`).
- Uploaded files keep 395 days (`UPLOAD_RETENTION_DAYS`), which covers a full year of audits plus a month of margin.

## 3. Specifications

### Minimum (single server, pilot or one small client)

| Resource | Figure | Why |
|---|---|---|
| CPU | 4 vCPU | Elasticsearch and Filebeat alone use almost 4 cores while indexing. Fewer cores make the API slow during log bursts and report generation. |
| RAM | 8 GB | The stack uses 5.1 GB at idle. The rest covers the OS, Postgres cache and report generation. Below 8 GB, Elasticsearch is the first thing the kernel kills. |
| Disk | 100 GB SSD, 3,000 IOPS or more | 16 GB of images, up to 10 GB of build cache between prunes, plus databases, WAL, logs and uploads. Postgres and Elasticsearch both do many small random writes, so spinning disks are not acceptable. |
| Backup storage | 100 GB, off the server | 14 days of base backups plus WAL. It must not live on the same disk it protects. |

### Recommended (production, several clients)

| Resource | Figure | Why |
|---|---|---|
| CPU | 8 vCPU | Leaves headroom for the ingestion queue, Celery workers and PDF reports to run alongside log indexing without slowing user requests. |
| RAM | 16 GB | Allows raising the Elasticsearch heap to 2 GB (`ES_JAVA_OPTS=-Xms2g -Xmx2g`) and giving Postgres 2 to 4 GB of `shared_buffers`, which is where most query speed comes from. |
| Disk | 250 GB NVMe SSD, 6,000 IOPS or more | Room for a year of metrics, logs and uploads (see section 6) with 30 percent free, because Postgres and Elasticsearch both slow down badly on a nearly full disk. Elasticsearch stops writing at 95 percent full. |
| Backup storage | 250 to 500 GB object storage (S3 compatible) in a different region | Backups survive the loss of the whole server or data centre. |

### High availability (two servers)

The failover built into the stack moves the database to the replica if the primary fails. Today both copies run on the same server, so if that machine dies, both copies die with it. Real protection needs the replica on a second server.

| Item | Figure | Why |
|---|---|---|
| Server A (primary) | Recommended spec above | Runs the full stack. |
| Server B (standby) | 4 vCPU, 8 GB RAM, same disk size as A | Runs the replica database and a second copy of the application services, ready to take traffic. Its disk must match A because it holds a full copy of the database. |
| Link between them | Private network, 1 Gbit/s, under 5 ms latency | Streaming replication sends every write to B. A slow link means more data at risk at the moment A fails. |
| Load balancer or floating IP | One | Moves user traffic to B without a DNS change. |
| Backup storage | As recommended, in a third location | |

## 4. Software

| Item | Version | Why |
|---|---|---|
| OS | Ubuntu Server 24.04 LTS (or 22.04 LTS), 64 bit | Long term security support to 2029 or later, and it is what Docker documents first. |
| Docker Engine | 27 or newer (tested on 29.7.2) | Needed for the health check conditions and build features the compose file uses. |
| Docker Compose | v2.24 or newer (tested on 5.4.0) | Older versions do not support every option in the compose file. |
| Kernel setting | `vm.max_map_count=262144` | Elasticsearch refuses to start in production mode without it. |
| Time sync | chrony or systemd-timesyncd enabled | MFA codes, JWT expiry and point in time restore all depend on an accurate clock. |

## 5. Network and ports

| Port | Exposure | Purpose |
|---|---|---|
| 80, 443 | Public | Nginx (web app, API, certificate renewal) |
| 22 | Restricted to admin IPs | SSH |
| 5432 | Localhost only, or private network to Server B in HA | Postgres and replication |
| 3000, 5601, 9001, 9090, 9200 | Localhost only | Grafana, Kibana, MinIO console, Prometheus, Elasticsearch. Reach them through an SSH tunnel, never open them publicly. |

Outbound access is needed to smtp.zoho.eu (or smtp.zoho.com) on port 465 or 587 for report email, to mail.zoho.eu and accounts.zoho.eu (or the .com equivalents) on port 443 for alert email through the Zoho Mail API and token renewal, to the SMS provider API (api.twilio.com), to www.zohoapis.eu or .com for Zoho CRM, to login.microsoftonline.com for Microsoft sign-in, and to the SIEM endpoint if one is configured (TLS syslog on port 6514 by default).

## 6. Growth estimates

These are estimates, not measurements, because the test data is too small to extrapolate from. They assume 200 monitored machines reporting every 60 seconds with about 30 values each.

| Data | Assumption | Per year |
|---|---|---|
| Metrics (TimescaleDB) | about 50 bytes per row raw, 5 to 10 times smaller after Timescale compression | about 30 to 60 GB compressed |
| WAL archive | roughly equal to 14 days of writes | 5 to 15 GB at any time |
| Logs (Elasticsearch) | 1 to 2 GB per month without a delete policy | 12 to 24 GB, so set an index lifecycle policy |
| Uploads (MinIO) | depends on documents per audit | measure after the first month |

Revisit these figures after the first month in production using `docker system df -v` and `SELECT pg_size_pretty(pg_database_size('baseline_metrics'))`.

## 7. Housekeeping

- Run `docker builder prune -af` after every `make deploy` and every `make build && make up`. Build cache is never cleaned up on its own and was the cause of the disk filling up during development.
- This deployment's public name is `baseline.example.com`. The application server is `192.168.7.191` behind gateway `192.168.7.1` (public IP `197.149.89.158`). Forward only TCP 80 and 443 to that host. Full TLS steps are in `DEPLOYMENT.md` section 3.
- Alert at 80 percent disk use. Prometheus and Grafana already collect this.
