#!/usr/bin/env bash

set -eo pipefail

# This script deploys a local UTM interoperability ecosystem.
# For full documentation on parameters, usage, sizing limits, and troubleshooting, please refer to README.md.

if [[ -z $(command -v docker) ]]; then
  echo "docker is required but not installed.  Visit https://docs.docker.com/install/ to install."
  exit 1
fi

OS=$(uname)
if [[ "$OS" == "Darwin" ]]; then
	# OSX uses BSD readlink
	BASEDIR="$(dirname "$0")"
else
	BASEDIR=$(readlink -e "$(dirname "$0")")
fi

cd "${BASEDIR}" || exit 1

export NUM_USS=${NUM_USS:-2}
NUM_NODES=${NUM_NODES:-1}
DB_TYPE=${DB_TYPE:-crdb}

export DSS_IMAGE="${DSS_IMAGE:-interuss/dss:v0.25.0}"
export CORE_SERVICE_EXTRA_FLAGS="${CORE_SERVICE_EXTRA_FLAGS:---enable_time_based_notification_index}"

DC_COMMAND=$*

if [[ ! "$DC_COMMAND" ]]; then
  DC_COMMAND="up"
  DC_OPTIONS="--build -d"
elif [[ "$DC_COMMAND" == "down" ]]; then
  DC_OPTIONS="--volumes --remove-orphans"
elif [[ "$DC_COMMAND" == "debug" ]]; then
  DC_COMMAND=up
  DC_OPTIONS="-d"
  export DEBUG_ON=1
fi

if [[ "$DC_COMMAND" == up* ]]; then
  DC_COMMAND=${DC_COMMAND//--wait/}
  if [[ ! "$DC_COMMAND" =~ "-d" && ! "$DC_OPTIONS" =~ "-d" ]]; then
    DC_OPTIONS="${DC_OPTIONS} -d"
  fi
  echo "Creating networks..."
  docker network create --subnet=172.27.0.0/16 \
                        --ip-range=172.27.0.0/24 \
                        --gateway=172.27.0.1 \
                        dss_internal_network || true
  docker network create interop_ecosystem_network || true
  echo "Starting containers..."
fi

if [[ "$DC_COMMAND" == up* ]]; then
  echo "=== Local DSS pool configuration ==="
  echo "NUM_USS=${NUM_USS}"
  echo "NUM_NODES=${NUM_NODES}"
  echo "DB_TYPE=${DB_TYPE}"
  echo "DSS_IMAGE=${DSS_IMAGE}"
  echo "CORE_SERVICE_EXTRA_FLAGS=${CORE_SERVICE_EXTRA_FLAGS}"
  echo "INTER_USS_NETEM_CONF=${INTER_USS_NETEM_CONF}"
  echo "INTRA_USS_NETEM_CONF=${INTRA_USS_NETEM_CONF}"
  echo "DC_COMMAND=${DC_COMMAND}"
  echo "===================================="

  for ((i=1; i<=NUM_USS; i++)); do
    for ((j=1; j<=NUM_NODES; j++)); do
      export USS_IDX=$i
      export USS_NODE_IDX=$j
      NODE_IDX=$(( (i-1) * NUM_NODES + j ))
      PADDED_NODE_IDX=$(printf "%02d" "$NODE_IDX")
      export PADDED_NODE_IDX

      export COMPOSE_PROFILES=${DB_TYPE}
      if [ "$i" -eq 1 ] && [ "$j" -eq 1 ]; then
        export COMPOSE_PROFILES=${COMPOSE_PROFILES},oauth,lb
      fi
      if [ "$i" -eq "$NUM_USS" ] && [ "$j" -eq "$NUM_NODES" ] && [ "$DB_TYPE" != "raft" ]; then
        export COMPOSE_PROFILES=${COMPOSE_PROFILES},bootstrap-${DB_TYPE}
      fi

      # keep the DSS and the DB in the same subnet by using the first bit of the last byte of the IP
      # e.g. for USS 3 node 2 the IPs would be 172.27.3.2 for the DSS container and 172.27.3.130 for the DB container
      export DSS_IP="172.27.$USS_IDX.$USS_NODE_IDX"
      export DB_IP="172.27.$USS_IDX.$((2#10000000 | USS_NODE_IDX))" # '2#' is the binary syntax for bash arithmetic operations

      # shellcheck disable=SC2086
      docker compose -f docker-compose.yaml -p "local_infra_${USS_IDX}-${USS_NODE_IDX}" $DC_COMMAND $DC_OPTIONS &
      sleep 0.1 # reduce probability of race condition in joining network at container start
    done
  done
  wait
else
  PROJECTS=$(docker compose ls -a -q 2>/dev/null | grep '^local_infra_' || true)
  if [[ -n "$PROJECTS" ]]; then
    echo "=== Local DSS pool: executing '$DC_COMMAND' on discovered projects ==="
    echo "$PROJECTS"
    echo "======================================================================="
    for p in $PROJECTS; do
      if [[ "$p" =~ ^local_infra_([0-9]+)-([0-9]+)$ ]]; then
        export USS_IDX="${BASH_REMATCH[1]}"
        export USS_NODE_IDX="${BASH_REMATCH[2]}"
        export DSS_IP="172.27.$USS_IDX.$USS_NODE_IDX"
        export DB_IP="172.27.$USS_IDX.$((2#10000000 | USS_NODE_IDX))"
        export PADDED_NODE_IDX
        PADDED_NODE_IDX="$(printf "%02d" "$USS_NODE_IDX")"
        export NUM_USS=1
        export DSS_IMAGE="${DSS_IMAGE:-interuss/dss:v0.25.0}"
        export COMPOSE_PROFILES="*"

        # shellcheck disable=SC2086
        docker compose -f docker-compose.yaml --profile "*" -p "$p" $DC_COMMAND $DC_OPTIONS &
      fi
    done
    wait
  else
    echo "No deployed local DSS projects found to execute '$DC_COMMAND'."
  fi
fi

if [[ "$DC_COMMAND" == up* ]]; then
  echo "Verifying and repairing docker network connections..."

  check_and_connect() {
    local container=$1
    local network=$2
    if docker ps -a --format '{{.Names}}' | grep -q "^${container}$"; then
      if ! docker inspect "${container}" --format '{{json .NetworkSettings.Networks}}' | grep -q "\"${network}\""; then
        echo "Warning: Container ${container} is not connected to ${network}. Reconnecting and restarting so the entrypoint reapplies traffic shaping..."
        docker network connect "${network}" "${container}" || {
          docker stop -t 2 "${container}" >/dev/null 2>&1 || true
          docker network connect "${network}" "${container}"
        }
        docker restart "${container}"
      fi
    fi
  }

  for ((i=1; i<=NUM_USS; i++)); do
    for ((j=1; j<=NUM_NODES; j++)); do
      check_and_connect "local_infra_${i}-${j}-dss-1" "dss_internal_network"
      check_and_connect "local_infra_${i}-${j}-dss-1" "interop_ecosystem_network"
      if [ "$DB_TYPE" != "raft" ]; then
        check_and_connect "local_infra_${i}-${j}-${DB_TYPE}-1" "dss_internal_network"
      fi
    done
  done

  check_and_connect "local_infra_1-1-oauth-1" "interop_ecosystem_network"
  echo "Network verification complete."

  if [ "$DB_TYPE" == "raft" ]; then
    first_node="local_infra_1-1-dss-1"
    for ((i=1; i<=NUM_USS; i++)); do
      for ((j=1; j<=NUM_NODES; j++)); do
        container="local_infra_${i}-${j}-dss-1"
        nodes=""
        for _ in $(seq 1 60); do
          if nodes=$(docker exec "${container}" dssctl raft node 2>/dev/null); then
            break
          fi
          nodes=""
          sleep 2
        done
        if [[ -z "${nodes}" ]]; then
          echo "Error: the admin API of ${container} is not available."
          exit 1
        fi
        groups=$(echo "${nodes}" | awk '$2 == "waiting" {sub(":", "", $1); print $1}' | paste -s -d, -)
        if [[ -z "${groups}" ]]; then
          continue
        fi
        if [[ "${container}" == "${first_node}" ]]; then
          echo "Bootstrapping the ${groups} Raft groups on ${container}..."
          docker exec "${first_node}" dssctl raft bootstrap --groups "${groups}"
        else
          echo "Adding ${container} to the ${groups} Raft groups..."
          padded_node_idx=$(printf "%02d" "$(( (i-1) * NUM_NODES + j ))")
          docker exec "${first_node}" dssctl raft add --url "http://172.27.${i}.${j}:95${padded_node_idx}" --groups "${groups}" --voter
        fi
      done
    done
    echo "Raft groups formed."
  fi

  echo "Waiting for all containers to become healthy..."
  timeout=240
  interval=5
  elapsed=0
  all_healthy=true

  while [ $elapsed -lt $timeout ]; do
    all_healthy=true
    unhealthy_containers=()

    check_container_health() {
      local container=$1
      if ! docker ps --format '{{.Names}}' | grep -q "^${container}$"; then
        all_healthy=false
        unhealthy_containers+=("$container (not running)")
        return
      fi

      local health_status
      health_status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container")
      if [[ "$health_status" == "unhealthy" || "$health_status" == "starting" ]]; then
        all_healthy=false
        unhealthy_containers+=("$container ($health_status)")
      fi
    }

    for ((i=1; i<=NUM_USS; i++)); do
      for ((j=1; j<=NUM_NODES; j++)); do
        check_container_health "local_infra_${i}-${j}-dss-1"
        if [ "$DB_TYPE" != "raft" ]; then
          check_container_health "local_infra_${i}-${j}-${DB_TYPE}-1"
        fi
      done
    done
    check_container_health "local_infra_1-1-oauth-1"

    if [ "$all_healthy" = true ]; then
      echo "All containers are healthy!"
      break
    fi

    echo "Still waiting (elapsed ${elapsed}s)... Unhealthy/starting/not-running:"
    for uc in "${unhealthy_containers[@]}"; do
      echo "  - $uc"
    done

    sleep $interval
    elapsed=$((elapsed + interval))
  done

  if [ "$all_healthy" != true ]; then
    echo "Error: Timeout waiting for containers to become healthy."
    exit 1
  fi
fi

if [[ "$DC_COMMAND" == "down" ]]; then
  echo "Removing networks..."
  docker network rm dss_internal_network 2>/dev/null || true
  docker network rm interop_ecosystem_network 2>/dev/null || true
fi
