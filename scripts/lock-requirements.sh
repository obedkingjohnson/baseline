set -e
cd /src
for s in auth core analytics upload alert report; do
  python -m venv /tmp/v-$s >/dev/null
  /tmp/v-$s/bin/pip install -q --disable-pip-version-check -r $s-service/requirements.txt
  { echo "# Generated from requirements.txt with Python 3.11 (pip freeze). Regenerate with: make lock"; /tmp/v-$s/bin/pip freeze --all --exclude pip --exclude setuptools --exclude wheel | sort -f; } > $s-service/requirements.lock
  echo "$s: $(wc -l < $s-service/requirements.lock) lines"
done
