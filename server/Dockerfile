# Debian 13 (trixie) ships OpenSSL 3.5, which has ML-KEM and the
# X25519MLKEM768 hybrid TLS group built in -- no extra provider needed.
FROM debian:trixie-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx openssl \
 && rm -rf /var/lib/apt/lists/*

# Self-signed ECDSA P-256 certificate. Only key exchange is post-quantum here;
# authentication stays classical (see README, "Limitations").
RUN mkdir -p /etc/nginx/tls \
 && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
      -keyout /etc/nginx/tls/server.key -out /etc/nginx/tls/server.crt \
      -days 365 -subj "/CN=server"

COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 443
CMD ["nginx", "-g", "daemon off;"]
