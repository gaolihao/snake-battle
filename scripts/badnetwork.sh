#!/bin/sh
# How the game holds up on bad connections. Needs the game running: docker compose up
# Linux's network simulator (netem) delays and loses packets in both directions.
set -e
export MSYS_NO_PATHCONV=1  # for Git Bash on Windows
game=$(docker compose ps -q game)
network=$(docker inspect "$game" --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}')
only=${1:-}  # run one test, by the start of its name
tools=snake-badnetwork
printf 'FROM alpine\nRUN apk add -q iproute2-tc\n' | docker build -q -t "$tools" - > /dev/null
tc() { docker run --rm --cap-add NET_ADMIN --network "container:$1" "$tools" tc "$2" "$3" dev eth0 root $4; }

try() {
  case "$1" in "$only"*) ;; *) return ;; esac
  echo "== $1"
  client=$(docker run -d --user root --network "$network" snakebattle-game sleep 120)
  docker cp -q scripts/loadtest.py "$client:/tmp/loadtest.py"
  if [ -n "$2" ]; then tc "$game" qdisc add "netem $2"; tc "$client" qdisc add "netem $2"; fi
  docker exec "$client" python /tmp/loadtest.py --url ws://game:8200/ws --people 12 --seconds 22 --processes 1 || true
  if [ -n "$2" ]; then tc "$game" qdisc del ""; fi
  docker rm -f "$client" > /dev/null
}

try "same building" ""
try "home Wi-Fi, other side of the country: 60 ms there and back" "delay 30ms 5ms 25% loss 0.1%"
try "poor mobile signal: 160 ms there and back, 2% of packets lost" "delay 80ms 20ms 25% loss 2%"
