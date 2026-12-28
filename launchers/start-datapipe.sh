#!/bin/sh
# Start datapipe (Mac, Linux). Your files go in ~/datapipe/files ; results are written to ~/datapipe/work
# The first start installs datapipe into its own folder, ~/datapipe/program (needs Python and the internet, about a minute). That folder is set
# up again by itself when Python was updated and the old one no longer runs. Newest version:  sh start-datapipe.sh update
ROOT="$HOME/datapipe"
ENV="$ROOT/program"
RUN="$ENV/bin/python"
TRY="import sys, datapipe, duckdb, openpyxl"
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$ROOT/files"

stop() {
  echo "$1"
  if [ -t 0 ]; then printf "Press Enter to close. "; read -r _; fi
  exit 1
}

setup() {
  PY=""
  for P in python3.15 python3 python python3.14 python3.13 python3.12 python3.11; do
    if "$P" -c "import sys; sys.exit(sys.version_info < (3, 11))" >/dev/null 2>&1; then PY="$P"; break; fi
  done
  [ -n "$PY" ] || stop "Python 3.11 or newer was not found. Install Python 3.15 (https://www.python.org/downloads/), then start this file again."
  SRC="https://github.com/Aleks108-heaven/datapipe-prototype/archive/refs/heads/main.zip"
  [ -f "$HERE/../pyproject.toml" ] && SRC="$HERE/.."
  if [ -e "$ENV" ] && [ ! -f "$ENV/pyvenv.cfg" ]; then stop "$ENV exists and was not made by this launcher. Rename or move it, then start this file again."; fi
  echo "Setting up datapipe (once, about a minute)..."
  if "$PY" -m venv --clear "$ENV" && "$RUN" -m pip install --disable-pip-version-check --quiet --only-binary duckdb "$SRC" && "$RUN" -c "$TRY"; then
    echo "Done."
  else
    stop "datapipe could not be set up. The reason is in the lines above: usually no internet, a missing python3-venv package (Debian, Ubuntu), or a Python so new that DuckDB has no build for it yet (then install the Python version before it)."
  fi
}

if [ "$1" = "update" ]; then setup; exit 0; fi
if ! "$RUN" -c "$TRY" >/dev/null 2>&1; then
  if [ -f "$ENV/pyvenv.cfg" ]; then
    echo "Python has changed since the last start: setting datapipe up again. Your files and results are not touched."
    setup
  else
    for P in python3 python; do                      # a copy that was installed by hand is used as it is
      if "$P" -c "$TRY" >/dev/null 2>&1; then RUN="$P"; break; fi
    done
    case "$RUN" in "$ENV"/*) setup ;; esac
  fi
fi
exec "$RUN" -m datapipe --workdir "$ROOT/work" app --data-dir "$ROOT/files" "$@"
