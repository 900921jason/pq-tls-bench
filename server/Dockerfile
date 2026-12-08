# Debian 13 (trixie) ships OpenSSL 3.5, which has ML-KEM and the
# X25519MLKEM768 hybrid TLS group built in -- no extra provider needed.
FROM debian:trixie-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends nginx openssl \
 && rm -rf /var/lib/apt/lists/*

# Two self-signed certificates, so authentication can be compared too:
#   port 443  -> ECDSA P-256 (classical signature)
#   port 8443 -> ML-DSA-65  (post-quantum signature, FIPS 204)
RUN mkdir -p /etc/nginx/tls \
 && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
      -keyout /etc/nginx/tls/server.key -out /etc/nginx/tls/server.crt \
      -days 365 -subj "/CN=server" \
 && openssl req -x509 -newkey ML-DSA-65 -nodes \
      -keyout /etc/nginx/tls/mldsa.key -out /etc/nginx/tls/mldsa.crt \
      -days 365 -subj "/CN=server"

COPY nginx.conf /etc/nginx/nginx.conf

EXPOSE 443 8443
CMD ["nginx", "-g", "daemon off;"]
