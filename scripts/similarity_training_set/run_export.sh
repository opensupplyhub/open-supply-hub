#!/usr/bin/env bash
#
# Run export_similarity_training_set.py in the Django container: copy the
# script and the pairs CSV in, run the export, copy the enriched CSV and
# its README out, and remove everything it put in the container, whether
# the run succeeded or not.
#
# Usage:
#   run_export.sh <pairs.csv> <output folder> [export options...]
#
# The output is <pairs name>_v1.csv and <pairs name>_v1.README.md in the
# output folder, which must exist and be outside any git checkout.
# Options after the folder go to the export, e.g. --limit 200.
#
# Database: fill in DB_CONNECTION, DB_USER and DB_PASSWORD below to point
# the export at a database other than the container's own (see README.md).
#
# Environment:
#   PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD PGSSLMODE
#       When set, also passed into the container. The settings below take
#       precedence over them.
#   SERVICE
#       The docker compose service to run in (default: django).

set -euo pipefail

# Fill these in to connect to another database, e.g. production. Leave
# them empty to use the container's own database.
#
# NEVER COMMIT THEM FILLED IN: this repository is public. Empty them
# again when you are done, and check `git diff` before any commit.
#
# DB_CONNECTION is a PostgreSQL connection string, e.g.
#   DB_CONNECTION="host=... port=5432 dbname=... sslmode=require"
# When it is set, the container's own database settings are not used.
DB_CONNECTION=""
DB_USER=""
DB_PASSWORD=""

die() { echo "run_export.sh: $*" >&2; exit 2; }

[ $# -ge 2 ] || die "usage: run_export.sh <pairs.csv> <output folder> [export options...]"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd -P)"
SERVICE="${SERVICE:-django}"

pairs="$1"
out_dir="$2"
shift 2

[ -f "$pairs" ] || die "$pairs is not a file"
[ -d "$out_dir" ] || die "$out_dir is not a folder"
pairs="$(cd "$(dirname "$pairs")" && pwd -P)/$(basename "$pairs")"
out_dir="$(cd "$out_dir" && pwd -P)"

# The export is internal data: never let it land in a repository.
case "$out_dir/" in
  "$REPO"/*) die "$out_dir is inside the repository; choose a folder outside it" ;;
esac
if git -C "$out_dir" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  die "$out_dir is inside a git checkout; choose a folder outside it"
fi

pairs_name="$(basename "$pairs")"
out_name="${pairs_name%.csv}_v1"
container_dir="/tmp/similarity_training_set.$$"

# docker compose needs the folder that holds docker-compose.yml.
cd "$REPO"

cleanup() {
  docker compose exec -T "$SERVICE" rm -rf "$container_dir" || true
}
trap cleanup EXIT

docker compose up -d "$SERVICE"
docker compose exec -T "$SERVICE" mkdir -p "$container_dir"
docker compose cp "$HERE/export_similarity_training_set.py" \
  "$SERVICE:$container_dir/export_similarity_training_set.py"
docker compose cp "$pairs" "$SERVICE:$container_dir/$pairs_name"

# Pass connection settings by name only, so a password never appears on
# a command line.
export DB_CONNECTION DB_USER DB_PASSWORD
env_args=()
for name in DB_CONNECTION DB_USER DB_PASSWORD \
  PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD PGSSLMODE; do
  if [ -n "${!name:-}" ]; then
    env_args+=(-e "$name")
  fi
done

docker compose exec -T "${env_args[@]}" "$SERVICE" \
  python "$container_dir/export_similarity_training_set.py" \
  --pairs "$container_dir/$pairs_name" \
  --out "$container_dir/$out_name.csv" \
  "$@"

docker compose cp "$SERVICE:$container_dir/$out_name.csv" "$out_dir/$out_name.csv"
docker compose cp "$SERVICE:$container_dir/$out_name.README.md" \
  "$out_dir/$out_name.README.md"

echo "Copied to $out_dir/$out_name.csv and $out_dir/$out_name.README.md"
