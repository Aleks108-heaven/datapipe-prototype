#!/bin/sh
# Start datapipe (Mac, Linux). Your files go in ~/datapipe/files ; results are written to ~/datapipe/work
# The first start installs datapipe into its own folder, ~/datapipe/program (needs Python and the internet, about a minute). That folder is set
# up again when Python was updated and the old one no longer runs. Newest version:  sh start-datapipe.sh update
# Nothing is run from the folder this is started in (a Downloads folder may hold a file named like a Python module).
export PYTHONSAFEPATH=1
ROOT="$HOME/datapipe"
ENV="$ROOT/program"
RUN="$ENV/bin/python"
TRY="import sys, datapipe, duckdb, openpyxl, pptx, xlrd"
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$ROOT/files"
cd "$ROOT" || exit 1

stop() {
  echo "$1"
  if [ -t 0 ]; then printf "Press Enter to close. "; read -r _; fi
  exit 1
}

# is this file inside a copy of datapipe? A file named pyproject.toml above a downloaded launcher may belong to anything.
is_copy() {
  [ "$(basename "$HERE")" = "launchers" ] && grep -q '^name = "datapipe"' "$HERE/../pyproject.toml" 2>/dev/null &&
    [ -f "$HERE/../requirements/runtime.txt" ]
}

setup() {
  PY=""
  for P in python3.15 python3 python python3.14 python3.13 python3.12 python3.11; do
    if "$P" -c "import sys; sys.exit(sys.version_info < (3, 11))" >/dev/null 2>&1; then PY="$P"; break; fi
  done
  [ -n "$PY" ] || stop "Python 3.11 or newer was not found. Install Python 3.15 (https://www.python.org/downloads/), then start this file again."
  # The libraries come from a list that records the SHA-256 of every file, so a replaced upload is refused. The program itself comes from
  # this folder when it is a copy of the repository, else from GitHub.
  REPO="Aleks108-heaven/datapipe-prototype"
  SRC="https://github.com/$REPO/archive/refs/heads/main.zip"
  LOCK="https://raw.githubusercontent.com/$REPO/main/requirements/runtime.txt"
  if is_copy; then SRC="$HERE/.."; LOCK="$HERE/../requirements/runtime.txt"; echo "Installing from the copy in $(cd "$HERE/.." && pwd)"; fi
  if [ -e "$ENV" ] && [ ! -f "$ENV/pyvenv.cfg" ]; then stop "$ENV exists and was not made by this launcher. Rename or move it, then start this file again."; fi
  echo "Setting up datapipe (once, about a minute)..."
  if "$PY" -m venv --clear "$ENV" &&
     "$RUN" -m pip install --disable-pip-version-check --quiet --only-binary duckdb --require-hashes -r "$LOCK" &&
     "$RUN" -m pip install --disable-pip-version-check --quiet --no-deps --no-build-isolation "$SRC" &&
     "$RUN" -c "$TRY"; then
    echo "Done."
  else
    stop "datapipe could not be set up. The reason is in the lines above: usually no internet, a missing python3-venv package (Debian, Ubuntu), or a Python so new that DuckDB has no build for it yet (then install the Python version before it)."
  fi
}

if [ "$1" = "update" ]; then setup; exit 0; fi
if ! "$RUN" -c "$TRY" >/dev/null 2>&1; then
  if [ -f "$ENV/pyvenv.cfg" ]; then
    echo "datapipe or Python has changed since the last start, so datapipe has to be set up again. Your files and results are not touched."
    if ! is_copy && [ -t 0 ]; then
      echo "This downloads datapipe from github.com/Aleks108-heaven/datapipe-prototype."
      printf "Press Enter to go on, or Ctrl+C to stop. "; read -r _
    fi
    setup
  else
    for P in python3 python; do                      # a copy that was installed by hand is used as it is
      if "$P" -c "$TRY" >/dev/null 2>&1; then RUN="$P"; break; fi
    done
    case "$RUN" in "$ENV"/*) setup ;; esac
  fi
fi
exec "$RUN" -m datapipe --workdir "$ROOT/work" app --data-dir "$ROOT/files" "$@"
