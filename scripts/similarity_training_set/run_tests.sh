#!/usr/bin/env bash
#
# Run the export's tests in the Django container, against the local
# development database: copy the script and its tests in, run them, and
# remove everything it put in the container, whether they passed or not.
#
# Usage:
#   run_tests.sh [unittest options...]
#
# Environment:
#   SERVICE   The docker compose service to run in (default: django).

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd -P)"
SERVICE="${SERVICE:-django}"
container_dir="/tmp/similarity_training_set_tests.$$"

# docker compose needs the folder that holds docker-compose.yml.
cd "$REPO"

cleanup() {
  docker compose exec -T "$SERVICE" rm -rf "$container_dir" || true
}
trap cleanup EXIT

docker compose up -d "$SERVICE"
docker compose exec -T "$SERVICE" mkdir -p "$container_dir"
for file in export_similarity_training_set.py test_export_similarity_training_set.py; do
  docker compose cp "$HERE/$file" "$SERVICE:$container_dir/$file"
done

docker compose exec -T -w "$container_dir" "$SERVICE" \
  python -m unittest -v test_export_similarity_training_set "$@"
