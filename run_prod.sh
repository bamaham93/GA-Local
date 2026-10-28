#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/home/bamaham93/Documents/GA-Local"
PROJECT_DIR="$APP_DIR/greenacres"
VENV_BIN="$APP_DIR/venv/bin"
ENV_FILE="${CROSSCUT_ENV_FILE:-/etc/ga-local/env}"

# The environment file is read once, and never executed.
#
# Under systemd there is nothing to do here at all: crosscut.service declares
# EnvironmentFile=, so systemd has already parsed the file and placed every
# value in our environment before this script starts.
#
# This script used to `source` the same file anyway. That is how a secret key
# containing shell metacharacters took production down: `source` *executes* the
# file, so a ")" in a value is a syntax error and `set -e` killed the script
# before gunicorn ever started -- while the value systemd had parsed correctly
# sat in memory, unused. A later attempt with a key containing "$(...)" was
# worse: bash ran the contents as a command.
#
# A hand-run outside systemd still needs the variables, so parse the file
# literally instead: split each line on its first "=", strip one layer of
# matching quotes exactly as systemd does, and export the rest verbatim.
# Nothing in a value is ever expanded, substituted or run. Variables already
# present are left alone, so a second read can never overwrite the first.
load_env_file() {
  local file="$1"
  local line key value

  if [ ! -r "$file" ]; then
    return 0
  fi

  while IFS= read -r line || [ -n "$line" ]; do
    # Strip leading whitespace, then skip blanks and comments.
    line=${line#"${line%%[![:space:]]*}"}
    case "$line" in
      '' | '#'*) continue ;;
    esac

    # No "=" means this is not an assignment.
    key=${line%%=*}
    if [ "$key" = "$line" ]; then
      continue
    fi
    value=${line#*=}

    # Tolerate `export FOO=bar` and trailing space before the "=".
    key=${key#export }
    key=${key%"${key##*[![:space:]]}"}
    if ! [[ $key =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
      continue
    fi

    # systemd strips one layer of matching quotes; match that exactly so a
    # value is identical whether systemd or this function loaded it.
    if [ ${#value} -ge 2 ]; then
      case "$value" in
        \'*\') value=${value#\'} && value=${value%\'} ;;
        \"*\") value=${value#\"} && value=${value%\"} ;;
      esac
    fi

    # Never overwrite something already in the environment.
    if [ -n "${!key+set}" ]; then
      continue
    fi
    export "$key=$value"
  done <"$file"
}

load_env_file "$ENV_FILE"

# NGINX is the public listener for both :80 and :8000. Keeping Gunicorn on
# loopback means incomplete client requests cannot consume its workers.
exec "$VENV_BIN/gunicorn" --chdir "$PROJECT_DIR" greenacres.wsgi:application \
  --bind 127.0.0.1:8001 \
  --workers 2 \
  --timeout 60
