# pq-tls-bench

How much does post-quantum key exchange cost in TLS 1.3?

This project runs an nginx server and a client in Docker and compares three
TLS 1.3 key-exchange groups against the same server:

| Group | Type |
|---|---|
| `X25519` | Classical elliptic-curve Diffie-Hellman |
| `X25519MLKEM768` | Hybrid: X25519 + ML-KEM-768 (FIPS 203) |
| `MLKEM768` | Pure post-quantum ML-KEM-768 |

`X25519MLKEM768` is the hybrid group that major browsers and CDNs have deployed.
It stays secure as long as *either* X25519 or ML-KEM holds.

## Why

Data encrypted today can be recorded now and decrypted later, once a large
quantum computer exists ("harvest now, decrypt later"). Key exchange is
therefore the first thing to migrate. This project measures what that
migration costs in handshake latency and bytes on the wire.

## Setup

Both containers use Debian 13 (trixie), which ships **OpenSSL 3.5**. OpenSSL
3.5 implements ML-KEM and the hybrid TLS groups natively, so no extra
provider (such as oqs-provider) is needed.

```
client (curl, openssl, python3) ──TLS 1.3──▶ server (nginx, OpenSSL 3.5)
```

- nginx accepts all three groups. Each run forces one group from the client.
- Session resumption is off, so every connection is a full handshake.
- The certificate is ECDSA P-256. Only key exchange is post-quantum here.

## Run

Requires Docker.

```bash
docker compose up -d --build
docker compose exec client python3 bench.py                 # localhost, n=200
docker compose exec client python3 bench.py --delay-ms 25   # +25 ms RTT via netem
docker compose exec client python3 bench.py --speed-seconds 3   # + raw primitive speed
docker compose down
```

Results are printed as a Markdown table and saved as JSON in `results/`.

## What is measured

| Metric | How |
|---|---|
| Handshake latency | curl `time_appconnect − time_connect` (TLS only, TCP connect excluded); median and p95 over n runs after warm-up |
| Handshake bytes | `openssl s_client`: bytes the client sent and received during the handshake |
| Primitive speed | `openssl speed ecdhx25519 ML-KEM-768` |
| Network effect | `tc netem` adds one-way delay on the client to mimic a real network |

The negotiated group is checked on every run, so a silent fallback to
classical TLS would stop the benchmark.

## Results

Apple Silicon (arm64), Docker Desktop, OpenSSL 3.5.10, nginx 1.26.3.
n = 200 full handshakes per group after 10 warm-up runs. Raw data in `results/`.

### Handshake latency (median, ms)

| Added delay | X25519 | X25519MLKEM768 | MLKEM768 | Hybrid overhead |
|---|---:|---:|---:|---:|
| 0 ms (localhost) | 1.866 | 2.039 | 1.875 | +0.17 ms (+9.3%) |
| 25 ms | 33.577 | 34.277 | 33.684 | +0.70 ms (+2.1%) |
| 100 ms | 112.240 | 112.901 | 112.278 | +0.66 ms (+0.6%) |

### Handshake size (bytes)

| Group | Client sent | Client received |
|---|---:|---:|
| X25519 | 321 | 766 |
| X25519MLKEM768 | 1,497 (+1,176) | 1,841 (+1,075) |
| MLKEM768 | 1,465 | 1,821 |

The extra bytes match the ML-KEM-768 sizes in FIPS 203: the client's key
share adds a 1,184-byte encapsulation key, and the server's adds a 1,088-byte
ciphertext.

### Primitive speed (`openssl speed`, ops/s, one core)

| Operation | ops/s |
|---|---:|
| X25519 key agreement | 26,426 |
| ML-KEM-768 keygen | 27,869 |
| ML-KEM-768 encaps | 41,700 |
| ML-KEM-768 decaps | 26,721 |

### Findings

1. **No extra round trip.** The hybrid overhead stays under 1 ms whether the
   added delay is 25 ms or 100 ms, so it is a fixed cost, not an extra RTT.
   On a realistic network it is below 3% of handshake time.
2. **The cost is bandwidth, not CPU.** ML-KEM-768 runs as fast as X25519.
   The real change is about 1.1 KB more in each direction per handshake.
3. **Hybrid pays for both algorithms.** It is slightly slower than either
   X25519 or pure ML-KEM alone, because it runs both. That is the price of
   staying secure if either algorithm is broken.

## Limitations

- **Single machine.** Client and server share one host, so latency mostly
  reflects CPU time, not a real network. `--delay-ms` only adds fixed delay,
  not loss or bandwidth limits.
- **Authentication is still classical.** The certificate uses ECDSA. A full
  post-quantum TLS also needs ML-DSA certificates, which public CAs do not
  issue yet.
- **No load test yet.** Server CPU under many concurrent handshakes is not
  measured.
- **curl timing** includes client-side process work; compare groups with each
  other rather than reading the absolute numbers as server latency.
