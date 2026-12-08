FROM debian:trixie-slim

# curl and openssl link the system OpenSSL 3.5; iproute2 provides tc/netem;
# tcpdump shows how the handshake is split into TCP segments.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl openssl python3 iproute2 tcpdump ca-certificates \
 && rm -rf /var/lib/apt/lists/*
