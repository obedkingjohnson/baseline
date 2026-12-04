# Baseline: full disk recovery

Use this when the server's root disk is full. Typical signs: "Internal Server Error" at sign-in, the login page not loading, SSH refusing logins or hanging after the password.

Docker keeps everything under `/var/lib/docker` on the root disk: images, build cache, container logs and every data volume (databases, MinIO files, Elasticsearch, backups). So "the system is writing to the root directory" means one or more of those has grown.

Run every command from the repo folder on the server (for example `~/baseline`) unless it says otherwise. The compose project name is the folder name, so volumes are named `<folder>_backups`, `<folder>_timescaledb_data` and so on.

## Never run these

They delete the database, uploaded files and backups:

- `docker volume prune`
- `docker compose down -v`
- `docker system prune --volumes`
- `rm` anywhere under `/var/lib/docker/volumes/*_timescaledb*`, `*_pg_wal_archive` or `*_minio_data`
- deleting files under `/var/lib/docker/overlay2` by hand

## 1. Get a shell

SSH often fails on a full disk. Use the console instead: the physical keyboard and screen, the hypervisor console (VMware, Proxmox, Hyper-V) or the server's remote management card (iDRAC, iLO). Sign in as the admin user.

If even the console login fails, reboot into recovery mode (GRUB, "Advanced options", "recovery mode", "root shell"), then make the disk writable:

```
mount -o remount,rw /
```

## 2. Find what is full

```
df -h /
df -i /
sudo du -xh --max-depth=1 / 2>/dev/null | sort -h | tail -15
sudo du -sh /var/lib/docker/* 2>/dev/null | sort -h
sudo du -sh /var/lib/docker/volumes/* 2>/dev/null | sort -h | tail -15
sudo du -sh /var/log /var/log/journal
docker system df
```

Largest container logs, with the container they belong to:

```
sudo sh -c 'ls -lhS /var/lib/docker/containers/*/*-json.log | head -15'
docker ps -a --no-trunc --format '{{.ID}}  {{.Names}}'
```

The folder name under `/var/lib/docker/containers/` is the container ID; match it to the name with the second command.

If `docker` commands hang, free some space with step 3a first, then `sudo systemctl restart docker`.

## 3. Free space safely (in this order)

a. Empty the container logs (this only loses old log lines):

```
sudo sh -c 'truncate -s 0 /var/lib/docker/containers/*/*-json.log'
```

b. System journal and package cache:

```
sudo journalctl --vacuum-size=200M
sudo apt-get clean
```

c. Docker build cache and dangling images left by earlier builds:

```
docker builder prune -af
docker image prune -f
```

Only when every Baseline container is running (`make status`), `docker image prune -af` also removes old base images. Do not use `-a` while the stack is stopped: it would delete the stack's own images and they would have to be rebuilt.

d. Old backups, if the `*_backups` volume is large. Keep the newest two folders. List them, oldest first:

```
sudo ls -1 /var/lib/docker/volumes/*_backups/_data/base
```

Delete an old one together with its logical dump (same name):

```
sudo rm -rf /var/lib/docker/volumes/<folder>_backups/_data/base/<NAME> /var/lib/docker/volumes/<folder>_backups/_data/logical/<NAME>
```

Do not delete WAL files by hand. After step 4 the backup job trims the WAL archive to the oldest kept backup on its own.

e. Check whether the disk problem caused a database failover:

```
docker exec baseline-pg-failover cat /failover/promoted
```

"No such file" means no failover happened. If the file exists, the standby is now the primary; finish this runbook, then run `make failback` at a quiet time (DEPLOYMENT.md section 6.3).

f. Check that a stopped standby is not making the primary keep WAL (only if `*_timescaledb_data` is large and step e found no failover):

```
docker exec baseline-timescaledb du -sh /var/lib/postgresql/data/pg_wal
docker exec baseline-timescaledb psql -U baseline_admin -d postgres -c "select slot_name, active, pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn)) as held from pg_replication_slots"
docker exec baseline-timescaledb psql -U baseline_admin -d postgres -c "select archived_count, failed_count, last_failed_wal from pg_stat_archiver"
```

Apply the WAL cap at once, without a restart (step 4 also makes it permanent):

```
docker exec baseline-timescaledb psql -U baseline_admin -d postgres -c "ALTER SYSTEM SET max_slot_wal_keep_size = '10GB'" -c "SELECT pg_reload_conf()"
```

If `held` is several GB and `active` is `f`, the standby has stopped streaming. Rebuild it once the primary is healthy (section 6 below).

Aim for at least 20% free (`df -h /`) before going on.

## 4. Apply the permanent fix

```
git pull
```

In `.env`, set the backup retention to 7 days (change the existing line, do not add a second one):

```
BACKUP_RETENTION_DAYS=7
```

Rebuild the two images whose files changed, stop the failover watchdog so it cannot promote the standby while the primary restarts, then recreate every container so the new log limits apply:

```
docker compose build timescaledb filebeat
docker compose stop pg-failover
docker compose up -d
make clean-disk
make status
```

`docker compose up -d` recreates every container (the log settings only apply to new containers). Expect one to two minutes of downtime. `docker compose restart` is not enough.

## 5. Verify

```
df -h /
make status
make disk
docker inspect --format '{{.Name}} {{.HostConfig.LogConfig.Config}}' $(docker ps -q)
docker logs baseline-elasticsearch-setup | tail -3
docker logs baseline-pg-backup | tail -5
curl -fsS http://localhost/health
```

Every container should show `max-file:3 max-size:10m`. The setup log should end with "log retention 14 days". Then sign in at https://baseline.example.com.

## 6. Rebuild a broken standby (developer only)

Only when `baseline-timescaledb` is the healthy primary and step 3e found no failover. This deletes the standby's copy only and clones it again from the primary:

```
docker compose stop pg-failover
docker compose rm -sf timescaledb-replica
docker volume rm <folder>_timescaledb_replica_data
docker compose up -d
```

Check the name with `docker volume ls` first; it must end in `_timescaledb_replica_data`, never `_timescaledb_data`.

## What now limits disk use

| Item | Limit | Setting in `.env` |
|---|---|---|
| Container logs | 3 files of 10 MB per container | `DOCKER_LOG_MAX_SIZE`, `DOCKER_LOG_MAX_FILE` |
| Elasticsearch log indices | deleted after 14 days | `LOG_RETENTION_DAYS` |
| Base and logical backups, WAL archive | 7 days, at least 2 backups kept | `BACKUP_RETENTION_DAYS`, `BACKUP_KEEP_MIN` |
| New backups | skipped while less than 15% of the disk is free | `BACKUP_MIN_FREE_PCT` |
| WAL held for the standby | 10 GB | `max_slot_wal_keep_size` in `timescaledb/postgresql.conf` |
| Prometheus | 30 days or 5 GB, whichever comes first | `PROMETHEUS_RETENTION_TIME`, `PROMETHEUS_RETENTION_SIZE` |
| Build cache and old images | removed by `make clean-disk` after every build | |

Still not capped: the MinIO mirror in the backups volume holds a second copy of every uploaded file, and the database itself. Size the disk for those (DEPLOYMENT.md section 1).

## If the disk is simply too small

Ubuntu's installer often gives the root volume only part of the disk. Check for unused space:

```
sudo vgs
lsblk
```

If `VFree` is not zero, the root volume can be grown online (agree this with the client's IT first):

```
sudo lvextend -r -l +100%FREE /dev/ubuntu-vg/ubuntu-lv
```

## Disk alert

Prometheus already has a `DiskSpaceLow` rule (85%). It reads MinIO's disk figures, which are the root disk when Docker lives there, but no Alertmanager is configured, so it only shows on the Prometheus Alerts page (http://127.0.0.1:9090/alerts on the server). Until notifications are set up, check `df -h /` weekly.
