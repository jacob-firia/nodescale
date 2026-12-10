#!/usr/bin/env bash
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# `nodescale-gateway update` against real Docker: a local registry:2, stand-in images
# (it/standin/) and a compose file with compose.yml's update-relevant shape
# (it/compose.update-it.yml). Off unless RUN_UPDATE_IT=1; it takes a few minutes.
#
#     RUN_UPDATE_IT=1 bash deploy/tests/it_update.sh
#
# Cases, on one stack in order:
#   1. caddy to a new image from the registry: pulled by digest, pinned, healthy
#   2. gateway-server h1 -> h2: the database backed up at h1 first
#   3. a gateway-server image that never turns healthy: rolled back by itself, the database
#      restored from the job's backup, .env byte for byte
#   4. an older gateway-server image (h1 on a database at h2): refused; then installed with
#      --restore-from the backup case 2 took; and an image whose migrations start from a
#      baseline of their own (b1): refused (lineage_mismatch), with or without --restore-from
#   5. the image a service already runs: skipped
#   6. kill -9 in the middle of a recreate, then `update recover`: finished on the new image
#   7. a release bundle with the registry unreachable: loaded, applied, and no tag the
#      gateway already had moved
#   8. a manifest changed after signing, and a bundle with no signature: refused before
#      anything is pulled or loaded
#   9. the Mac stack (tests/compose.mac-test.yml given after the fixture, as on Docker Desktop):
#      caddy and docker-proxy reach gateway-server on 127.0.0.1, an update of gateway-server
#      passes the drift check, and they still reach the new one after it
#   and throughout: every release is signed with a key made for the run (in its work folder,
#   deleted with it) that `update trust` made the gateway's, and the mesh-forming wisun-br (container wsbrd) is refused by name and never
#   restarted.
#
# Everything it creates carries the labels nodescale-test=1 and nodescale-run=<run> (the
# updater's own helper containers too, through UPDATE_HELPER_LABELS) and is removed at the
# end, with the base images if this run pulled them. Its names start with the run, imupd<pid>;
# IT_UPDATE_PREFIX replaces imupd, for a shared host whose jobs keep to a prefix of their own.
# Each check's condition is a string expect() evaluates, so its $ expands there.
# shellcheck disable=SC2016,SC2034
set -uo pipefail
if [ "${RUN_UPDATE_IT:-}" != 1 ]; then
    echo "it_update: SKIP (RUN_UPDATE_IT=1 runs it: real Docker, a few minutes)"
    exit 0
fi
DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CMD="$DEPLOY/host/nodescale-gateway"
RUN="${IT_UPDATE_PREFIX:-imupd}$$"
PORT="${IT_REGISTRY_PORT:-$((15000 + $$ % 1000))}"
REG="localhost:$PORT/im"
REG_CTR="$RUN-registry"
PY_BASE="python:3.12-alpine3.20"
REGISTRY_IMAGE="registry:2.8.3"
LABELS=(--label nodescale-test=1 --label "nodescale-run=$RUN")
WORK="$(mktemp -d)"
G="$WORK/gw"
fails=0
ok() { echo "ok   $*"; }
bad() { echo "FAIL $*"; fails=$((fails + 1)); }
expect() { if eval "$2"; then ok "$1"; else bad "$1"; sed 's/^/     | /' <<< "${OUT:-}" | tail -n 15; fi; }
had_py="$(docker image inspect "$PY_BASE" > /dev/null 2>&1 && echo 1)"
had_reg="$(docker image inspect "$REGISTRY_IMAGE" > /dev/null 2>&1 && echo 1)"

cleanup() {
    [ -z "${WATCHERS:-}" ] || kill $WATCHERS 2> /dev/null
    [ -f "$G/.env" ] && (cd "$G" && docker compose --ansi never --project-directory "$G" down -v --remove-orphans --timeout 1) > /dev/null 2>&1
    docker rm -f "$REG_CTR" > /dev/null 2>&1
    docker ps -aq --filter "label=nodescale-run=$RUN" | xargs docker rm -f > /dev/null 2>&1
    docker ps -aq --filter "label=com.docker.compose.project=$RUN" | xargs docker rm -f > /dev/null 2>&1
    docker volume ls -q --filter "label=com.docker.compose.project=$RUN" | xargs docker volume rm > /dev/null 2>&1
    docker network ls -q --filter "label=com.docker.compose.project=$RUN" | xargs docker network rm > /dev/null 2>&1
    docker images -q --filter "label=nodescale-run=$RUN" | sort -u | xargs docker rmi -f > /dev/null 2>&1
    [ -n "$had_py" ] || docker rmi "$PY_BASE" > /dev/null 2>&1
    [ -n "$had_reg" ] || docker rmi "$REGISTRY_IMAGE" > /dev/null 2>&1
    for i in ${mac_images:-}; do grep -qxF "$i" <<< "${had_mac:-}" || docker rmi "$i" > /dev/null 2>&1; done
    rm -rf "$WORK"
    local left
    left="$(docker ps -aq --filter "label=nodescale-run=$RUN"; docker ps -aq --filter "label=com.docker.compose.project=$RUN"; docker images -q --filter "label=nodescale-run=$RUN"
        docker volume ls -q --filter "label=com.docker.compose.project=$RUN"; docker network ls -q --filter "label=com.docker.compose.project=$RUN")"
    [ -z "$left" ] && echo "it_update: cleaned up" || echo "it_update: LEFT OVER: $left"
}
trap cleanup EXIT

wait_until() { # wait_until <seconds> <command...>
    local end=$(($(date +%s) + $1))
    shift
    until "$@" > /dev/null 2>&1; do [ "$(date +%s)" -lt "$end" ] || return 1; sleep 1; done
}
health() { docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$1" 2> /dev/null; }
healthy() { [ "$(health "$1")" = healthy ]; }
host_arch() { case "$(docker info --format '{{.Architecture}}')" in x86_64 | amd64) echo amd64 ;; *) echo arm64 ;; esac; }
sql() { docker exec "$RUN-gateway-server" python -c "import sqlite3, sys; c = sqlite3.connect('/data/iot_gateway.db'); r = c.execute(sys.argv[1]).fetchall(); c.commit(); print(' '.join(str(x[0]) for x in r))" "$1"; }
export UPDATE_HELPER_LABELS="${LABELS[*]}" # the updater's helper containers carry the run's labels too
run() {
    OUT="$(NODESCALE_DIR="$G" UPDATE_POLL_S=1 UPDATE_STEADY_S=3 UPDATE_VERIFY_TIMEOUT_S=60 UPDATE_MIN_FREE_MB=100 "$CMD" update "$@" 2>&1)"
    RC=$?
}
latest_job() { basename "$(ls -d "$G"/updates/*-"$1" "$G"/updates/*-"$1"-[0-9]* 2> /dev/null | sort | tail -n 1)"; }
job() { jq -r "$2" "$G/updates/$(latest_job "$1")/state.json"; }
image_of() { docker inspect --format '{{.Image}}' "$RUN-$1"; }
digest_of() { cat "$WORK/digests/$1-$2"; } # registry digest of <name>:<tag>

# release <file> <version> <name>=<tag>...: a gateway-release/1 manifest of registry images.
release() {
    local file="$1" version="$2" sep="" pair
    shift 2
    {
        printf '{"format": "gateway-release/1", "version": "%s", "arch": "%s", "images": [' "$version" "$(host_arch)"
        for pair in "$@"; do
            printf '%s{"name": "%s", "ref": "%s/%s:%s", "digest": "%s"}' "$sep" "${pair%%=*}" "$REG" "${pair%%=*}" "${pair#*=}" "$(digest_of "${pair%%=*}" "${pair#*=}")"
            sep=", "
        done
        printf ']}\n'
    } > "$file"
    sign "$file"
}
sign() { openssl dgst -sha256 -sign "$WORK/release-key.pem" -out "$1.sig" "$1"; }

echo "it_update: run $RUN, registry on 127.0.0.1:$PORT, work in $WORK"
docker pull -q "$PY_BASE" > /dev/null && docker pull -q "$REGISTRY_IMAGE" > /dev/null || { bad "pull the base images"; exit 1; }
base="$(docker image inspect --format '{{index .RepoDigests 0}}' "$PY_BASE")"
echo "it_update: base $base; $REGISTRY_IMAGE $(docker image inspect --format '{{index .RepoDigests 0}}' "$REGISTRY_IMAGE")"
docker run -d --name "$REG_CTR" "${LABELS[@]}" -p "127.0.0.1:$PORT:5000" "$REGISTRY_IMAGE" > /dev/null
wait_until 30 curl -fsS "http://localhost:$PORT/v2/" || { bad "the registry did not come up"; exit 1; }

# Stand-in builds: v1 (head h1), v2 (h2), bad (moves the database to h9, never healthy), cut
# (b1, on a revision line of its own). Each is pushed under every service's name; v1 also as
# each name's :latest.
mkdir -p "$WORK/digests"
for variant in v1:h1:0 v2:h2:0 bad:h1:1 cut:b1:0; do
    IFS=: read -r tag head isbad <<< "$variant"
    docker buildx build --load -q "${LABELS[@]}" --build-arg BASE="$base" --build-arg STANDIN_VERSION="$tag" \
        --build-arg STANDIN_HEAD="$head" --build-arg STANDIN_BAD="$isbad" -t "$RUN-standin:$tag" "$DEPLOY/tests/it/standin" > /dev/null \
        || { bad "build the $tag stand-in"; exit 1; }
    for name in gateway-server caddy tftpd-hpa wisun-br; do
        docker tag "$RUN-standin:$tag" "$REG/$name:$tag"
        docker push -q "$REG/$name:$tag" > /dev/null || { bad "push $name:$tag"; exit 1; }
        docker image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$REG/$name:$tag" \
            | sed -n "s|^$REG/$name@||p" | head -n 1 > "$WORK/digests/$name-$tag"
        if [ "$tag" = v1 ]; then docker tag "$REG/$name:v1" "$REG/$name:latest" && docker push -q "$REG/$name:latest" > /dev/null; fi
    done
    [ "$tag" != v1 ] || docker tag "$RUN-standin:v1" "$REG/docker-proxy:v1" # never updated: local only
done
V2_ID="$(docker image inspect --format '{{.Id}}' "$RUN-standin:v2")"
# Only v1 stays here: the updater has to pull the others.
for name in gateway-server caddy tftpd-hpa wisun-br; do docker rmi "$REG/$name:v2" "$REG/$name:bad" "$REG/$name:cut" > /dev/null; done
docker rmi "$RUN-standin:v2" "$RUN-standin:bad" "$RUN-standin:cut" > /dev/null
docker image inspect "$V2_ID" > /dev/null 2>&1 && bad "v2 is still here before the test"

mkdir -p "$G"
cp "$DEPLOY/tests/it/compose.update-it.yml" "$G/"
cat > "$G/.env" << EOF
COMPOSE_FILE=compose.update-it.yml
IT_NAME=$RUN
REGISTRY=$REG
DB_URL=sqlite:////data/iot_gateway.db
WISUN_BR_DIGEST=
GATEWAY_SERVER_DIGEST=
TFTPD_HPA_DIGEST=
CADDY_DIGEST=
EOF
chmod 640 "$G/.env"
openssl ecparam -name prime256v1 -genkey -noout -out "$WORK/release-key.pem" 2> /dev/null \
    && openssl ec -in "$WORK/release-key.pem" -pubout -out "$WORK/release-key.pub.pem" 2> /dev/null \
    && NODESCALE_DIR="$G" "$CMD" update trust "$WORK/release-key.pub.pem" || { bad "make and trust the run's release key"; exit 1; }
(cd "$G" && docker compose --ansi never --project-directory "$G" up -d --quiet-pull) > "$WORK/up.log" 2>&1 || { bad "start the stack: $(tail -n 3 "$WORK/up.log")"; exit 1; }
wait_until 60 healthy "$RUN-gateway-server" && wait_until 30 healthy "$RUN-caddy" || { bad "the stack did not turn healthy"; exit 1; }
sql "CREATE TABLE IF NOT EXISTS marker (v TEXT)" > /dev/null && sql "INSERT INTO marker VALUES ('keep-me')" > /dev/null
WSBRD_BEFORE="$(docker inspect --format '{{.Id}} {{.State.StartedAt}} {{.RestartCount}}' "$RUN-wsbrd")"
start=$(date +%s)
# Live watchers: the daemon keeps only its last 256 events, and a run makes far more.
docker events --filter type=container --filter event=create --filter label=nodescale-update-helper=1 \
    --format '{{index .Actor.Attributes "nodescale-test"}} {{index .Actor.Attributes "nodescale-run"}}' > "$WORK/helpers.txt" &
WATCHERS="$!"
docker events --filter type=image --filter event=pull --format '{{.Actor.ID}}' > "$WORK/pulls.txt" &
WATCHERS="$WATCHERS $!"

echo "== 1. caddy v1 -> v2 from the registry"
release "$WORK/caddy-v2.json" 2.0 caddy=v2
cp -p "$G/.env" "$WORK/env.0"
GS_BEFORE="$(docker inspect --format '{{.Id}} {{.State.StartedAt}}' "$RUN-gateway-server")"
run apply --manifest "file://$WORK/caddy-v2.json"
expect "exit 0, succeeded" '[ "$RC" = 0 ] && [ "$(job caddy .state)" = succeeded ]'
expect "states: checking pulling pinned recreating verifying succeeded" \
    '[ "$(jq -r "select(.service == \"caddy\") | .state" "$G/updates/history.jsonl" | paste -sd " " -)" = "checking pulling pinned recreating verifying succeeded" ]'
expect "caddy runs v2, pulled by digest" '[ "$(image_of caddy)" = "$V2_ID" ] && [ "$(docker inspect --format "{{.Config.Image}}" "$RUN-caddy")" = "$REG/caddy@$(digest_of caddy v2)" ]'
expect ".env: one line added, mode 640" '[ "$(diff "$WORK/env.0" "$G/.env" | grep -c "^>")" = 1 ] && [ "$(stat -c %a "$G/.env" 2> /dev/null || stat -f %Lp "$G/.env")" = 640 ]'
expect "gateway-server not recreated" '[ "$(docker inspect --format "{{.Id}} {{.State.StartedAt}}" "$RUN-gateway-server")" = "$GS_BEFORE" ]'

echo "== 2. gateway-server v1 (h1) -> v2 (h2)"
release "$WORK/gs-v2.json" 2.0 gateway-server=v2
run apply --manifest "file://$WORK/gs-v2.json"
J1="$(latest_job gateway-server)"
expect "succeeded" '[ "$RC" = 0 ] && [ "$(job gateway-server .state)" = succeeded ]'
expect "the database backed up at h1 first" 'grep -qx HEADS=h1 "$G/updates/$J1/db.bak.log" && [ "$(head -c 15 "$G/updates/$J1/db.bak")" = "SQLite format 3" ]'
expect "the database is at h2, the marker row kept" '[ "$(sql "SELECT version_num FROM alembic_version")" = h2 ] && [ "$(sql "SELECT v FROM marker")" = keep-me ]'
sql "INSERT INTO marker VALUES ('after-backup')" > /dev/null

echo "== 3. a gateway-server image that never turns healthy"
release "$WORK/gs-bad.json" 3.0 gateway-server=bad
cp -p "$G/.env" "$WORK/env.2"
run apply --manifest "file://$WORK/gs-bad.json"
expect "exit 1: unhealthy, rolled back" '[ "$RC" = 1 ] && [ "$(job gateway-server .error)/$(job gateway-server .rolled_back)" = unhealthy/true ]'
expect "back on v2 and healthy" '[ "$(image_of gateway-server)" = "$V2_ID" ] && healthy "$RUN-gateway-server"'
expect ".env byte for byte" 'cmp -s "$WORK/env.2" "$G/.env"'
expect "the database restored: head h2, both marker rows back" \
    '[ "$(sql "SELECT version_num FROM alembic_version")" = h2 ] && [ "$(sql "SELECT v FROM marker ORDER BY rowid")" = "keep-me after-backup" ]'

echo "== 4. an older gateway-server image"
release "$WORK/gs-v1.json" 1.0 gateway-server=v1
run apply --manifest "file://$WORK/gs-v1.json"
expect "h1 on a database at h2: refused (needs_restore), nothing changed" \
    '[ "$RC" = 1 ] && [ "$(job gateway-server .error)" = needs_restore ] && cmp -s "$WORK/env.2" "$G/.env" && [ "$(image_of gateway-server)" = "$V2_ID" ]'
run apply --manifest "file://$WORK/gs-v1.json" --service gateway-server --restore-from "$J1"
expect "with --restore-from the h1 backup: succeeded" '[ "$RC" = 0 ] && [ "$(job gateway-server .state)" = succeeded ]'
expect "the database is the backup: head h1, the later row gone" \
    '[ "$(sql "SELECT version_num FROM alembic_version")" = h1 ] && [ "$(sql "SELECT v FROM marker")" = keep-me ]'

echo "== 4. an image on another revision line"
release "$WORK/gs-cut.json" 1.1 gateway-server=cut
cp -p "$G/.env" "$WORK/env.4"
GS_BEFORE="$(docker inspect --format '{{.Id}} {{.State.StartedAt}}' "$RUN-gateway-server")"
run apply --manifest "file://$WORK/gs-cut.json"
expect "b1 on a database at h1: refused (lineage_mismatch), not sent to a restore" \
    '[ "$RC" = 1 ] && [ "$(job gateway-server .error)" = lineage_mismatch ] && ! grep -q needs_restore <<< "$OUT"'
expect "nothing changed: .env, the container, the database at h1" \
    'cmp -s "$WORK/env.4" "$G/.env" && [ "$(docker inspect --format "{{.Id}} {{.State.StartedAt}}" "$RUN-gateway-server")" = "$GS_BEFORE" ] && [ "$(sql "SELECT version_num FROM alembic_version")" = h1 ]'
run apply --manifest "file://$WORK/gs-cut.json" --service gateway-server --restore-from "$J1"
expect "--restore-from does not get past it" '[ "$RC" = 1 ] && [ "$(job gateway-server .error)" = lineage_mismatch ] && cmp -s "$WORK/env.4" "$G/.env"'

echo "== 5. the image it already runs"
run apply --manifest "file://$WORK/gs-v1.json"
expect "skipped" '[ "$RC" = 0 ] && [ "$(job gateway-server .state)" = skipped ]'

echo "== 6. kill -9 in the middle of a recreate"
release "$WORK/tftp-v2.json" 2.0 tftpd-hpa=v2
NODESCALE_DIR="$G" UPDATE_POLL_S=1 UPDATE_STEADY_S=3 UPDATE_VERIFY_TIMEOUT_S=60 UPDATE_MIN_FREE_MB=100 \
    "$CMD" update apply --manifest "file://$WORK/tftp-v2.json" > "$WORK/killed.log" 2>&1 &
main=$!
wait_until 90 sh -c "jq -e '.state == \"recreating\"' \"\$(ls -d '$G'/updates/*-tftpd-hpa | tail -n 1)/state.json\""
sleep 3 # compose is now stopping the old container, which takes its 15 s grace
victim="$(job tftpd-hpa .pid)"
expect "while it runs, status says alive" 'run status "$(latest_job tftpd-hpa)"; [ "$(jq -r .alive <<< "$OUT")" = true ]'
tree() { local p; for p in $(pgrep -P "$1"); do tree "$p"; done; echo "$1"; }
# shellcheck disable=SC2046 # one pid per word
kill -9 $(tree "$victim") 2> /dev/null
wait "$main" 2> /dev/null
expect "killed in recreating; status says not alive" \
    'run status "$(latest_job tftpd-hpa)"; [ "$(jq -r .state <<< "$OUT")/$(jq -r .alive <<< "$OUT")" = recreating/false ]'
sleep 16 # the daemon finishes the stop the killed compose asked for
run recover
expect "recover: finished on v2" '[ "$RC" = 0 ] && [ "$(job tftpd-hpa .state)" = succeeded ] && grep -q "finished at recovery" <<< "$(job tftpd-hpa .message)"'
expect "exactly one tftpd-hpa container, under its own name, on v2" \
    '[ "$(docker ps -aq --filter label=com.docker.compose.project=$RUN --filter label=com.docker.compose.service=tftpd-hpa | wc -l | tr -d " ")" = 1 ] && [ "$(image_of tftpd-hpa)" = "$V2_ID" ]'
run recover
expect "a second recover finds nothing" 'grep -q "recover: 0 interrupted" <<< "$OUT"'

echo "== 7. a release bundle, the registry unreachable"
B="localhost/$RUN" # the bundle's image names: never a name a real local build uses
docker buildx build --load -q "${LABELS[@]}" --build-arg BASE="$base" --build-arg STANDIN_VERSION=v3 --build-arg STANDIN_HEAD=h1 \
    -t "$B/caddy:v3" -t "$B/caddy:latest" "$DEPLOY/tests/it/standin" > /dev/null
V3_ID="$(docker image inspect --format '{{.Id}}' "$B/caddy:v3")"
mkdir -p "$WORK/bundle"
docker save -o "$WORK/bundle/images.tar" "$B/caddy:v3" "$B/caddy:latest"
printf '{"format": "gateway-release-bundle/1", "version": "3.0", "arch": "%s", "images_sha256": "%s", "images": [{"name": "caddy", "ref": "%s", "digest": "%s"}]}\n' \
    "$(host_arch)" "$(openssl dgst -sha256 -r "$WORK/bundle/images.tar" | cut -d' ' -f1)" "$B/caddy:v3" "$V3_ID" > "$WORK/bundle/manifest.json"
sign "$WORK/bundle/manifest.json"
docker rmi "$B/caddy:v3" "$B/caddy:latest" > /dev/null
V1_ID="$(docker image inspect --format '{{.Id}}' "$REG/caddy:latest")"
docker tag "$V1_ID" "$B/caddy:latest" # a tag this gateway already has
docker stop "$REG_CTR" > /dev/null
expect "the registry is unreachable" '! curl -fsS --max-time 3 "http://localhost:$PORT/v2/" > /dev/null 2>&1'
run apply --bundle "$WORK/bundle"
expect "applied from the bundle" '[ "$RC" = 0 ] && [ "$(job caddy .state)/$(job caddy .source)" = succeeded/bundle ]'
expect "caddy runs v3, pinned by its id" '[ "$(image_of caddy)" = "$V3_ID" ] && grep -qx "CADDY_IMAGE=$V3_ID" "$G/.env"'
expect "the bundle's :latest tag still names the image it named here" '[ "$(docker image inspect --format "{{.Id}}" "$B/caddy:latest")" = "$V1_ID" ]'

echo "== 8. a tampered manifest, an unsigned bundle"
cp -p "$G/.env" "$WORK/env.7"
release "$WORK/tampered.json" 4.0 caddy=v1
sed -i.x 's/"4.0"/"4.1"/' "$WORK/tampered.json"
pulls_before="$(wc -l < "$WORK/pulls.txt")"
run apply --manifest "file://$WORK/tampered.json"
expect "changed after signing: refused (bad_signature), .env as it was" '[ "$RC" = 3 ] && grep -q "refused (bad_signature)" <<< "$OUT" && cmp -s "$WORK/env.7" "$G/.env"'
rm "$WORK/bundle/manifest.json.sig"
run apply --bundle "$WORK/bundle"
expect "a bundle with no signature: refused (unsigned)" '[ "$RC" = 3 ] && grep -q "refused (unsigned)" <<< "$OUT" && cmp -s "$WORK/env.7" "$G/.env"'
expect "nothing pulled for either" 'sleep 1; [ "$(wc -l < "$WORK/pulls.txt")" = "$pulls_before" ]'

echo "== the mesh-forming service"
run apply --manifest "file://$WORK/caddy-v2.json" --service wisun-br
expect "--service wisun-br: refused" '[ "$RC" = 3 ] && grep -q "refused (mesh_service)" <<< "$OUT"'
expect "wsbrd never restarted (same container, start time, restart count)" \
    '[ "$(docker inspect --format "{{.Id}} {{.State.StartedAt}} {{.RestartCount}}" "$RUN-wsbrd")" = "$WSBRD_BEFORE" ]'
docker rmi "$B/caddy:latest" > /dev/null 2>&1

echo "== 9. the Mac stack"
docker start "$REG_CTR" > /dev/null # case 7 stopped it; gateway-server's v2 is pulled from it
wait_until 30 curl -fsS "http://localhost:$PORT/v2/" || bad "the registry did not start again"
mkdir -p "$G/tests" "$G/wsbrd/config" "$G/wsbrd/storage" "$G/wsbrd/backup"
cp "$DEPLOY/tests/compose.mac-test.yml" "$G/tests/"
printf '%s\n' 0123456789abcdef0123456789abcdef > "$G/.machine-id"
free_port() { python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
sed -i.x 's|^COMPOSE_FILE=.*|COMPOSE_FILE=compose.update-it.yml:tests/compose.mac-test.yml|' "$G/.env" && rm -f "$G/.env.x"
printf 'IT_PORT=%s\nIT_TLS_PORT=%s\n' "$(free_port)" "$(free_port)" >> "$G/.env"
mac_images="$(cd "$G" && docker compose --ansi never --project-directory "$G" config --images | grep -v "^$REG/")"
had_mac="$(for i in $mac_images; do docker image inspect "$i" > /dev/null 2>&1 && echo "$i"; done)"
OUT="$(cd "$G" && docker compose --ansi never --project-directory "$G" up -d 2>&1)"
reaches() { docker exec "$RUN-$1" python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/api/health', timeout=3)"; }
expect "up: caddy and docker-proxy reach gateway-server on 127.0.0.1" \
    'wait_until 60 healthy "$RUN-gateway-server" && reaches caddy && reaches docker-proxy'
run apply --manifest "file://$WORK/gs-v2.json"
expect "gateway-server v1 -> v2: no drift, succeeded" '[ "$RC" = 0 ] && [ "$(job gateway-server .state)" = succeeded ]'
expect "and caddy and docker-proxy reach the new gateway-server" \
    '[ "$(image_of gateway-server)" = "$V2_ID" ] && wait_until 30 reaches caddy && reaches docker-proxy'

echo "== nothing left behind by the updater"
sleep 1
helpers="$(cat "$WORK/helpers.txt")" # every helper container created since the cases began
expect "the updater's helper containers ($(wc -l <<< "$helpers" | tr -d " ")) each carried nodescale-test=1 and this run's label" \
    '[ -n "$helpers" ] && [ -z "$(grep -vx "1 $RUN" <<< "$helpers")" ]'
expect "and none is left" '[ -z "$(docker ps -aq --filter label=nodescale-update-helper=1)" ]'

echo "it_update: $fails failed ($(($(date +%s) - start)) s of cases)"
[ "$fails" -eq 0 ]
