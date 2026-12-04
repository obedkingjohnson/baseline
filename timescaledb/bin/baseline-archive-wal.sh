#!/bin/sh
# archive_command: copy one WAL segment into /wal-archive atomically.
# Succeeds (so PostgreSQL can recycle the segment) only once the file is fully
# written; never overwrites a different file with the same name.
set -eu
src="$1"; name="$2"; dest="/wal-archive/$name"
if [ -f "$dest" ]; then
  cmp -s "$src" "$dest" && exit 0
  echo "archive: $name already archived with different content" >&2
  exit 1
fi
cp "$src" "$dest.tmp"
sync "$dest.tmp" 2>/dev/null || true
mv "$dest.tmp" "$dest"
