FROM debian:trixie-slim

# curl and openssl link the system OpenSSL 3.5; iproute2 provides tc/netem.
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl openssl python3 iproute2 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
