#!/bin/sh
# Show how one handshake of each group is split into TCP segments.
# Usage (inside the client container): sh capture.sh [delay_ms] [port]
# Port 443 = ECDSA certificate, 8443 = ML-DSA-65 certificate.
# With a delay, timestamps reveal whether any segment waits for an extra RTT.
set -e
DELAY=${1:-0}
PORT=${2:-443}
if [ "$DELAY" -gt 0 ]; then tc qdisc replace dev eth0 root netem delay "${DELAY}ms"; fi
trap 'tc qdisc del dev eth0 root 2>/dev/null || true' EXIT
ip link show eth0 | grep -o 'mtu [0-9]*'
for g in X25519 X25519MLKEM768; do
  f=/results/capture-$PORT-$g-delay${DELAY}ms.pcap
  tcpdump -i eth0 -nn -w "$f" "tcp port $PORT" 2>/dev/null &
  pid=$!; sleep 1
  echo | openssl s_client -connect server:$PORT -tls1_3 -groups "$g" >/dev/null 2>&1
  sleep 1; kill $pid; wait $pid 2>/dev/null || true
  echo "== $g (port $PORT, added delay ${DELAY} ms): relative time, direction, TCP payload length"
  tcpdump -r "$f" -nn -ttttt 2>/dev/null | awk '{
    split($0,a," length "); len=a[2]+0;
    dir = ($5 ~ /\.(443|8443):$/) ? "C->S" : "S->C";
    flags=""; if (match($0,/Flags \[[^]]*\]/)) flags=substr($0,RSTART+6,RLENGTH-6);
    print $1, dir, flags, len }'
done
