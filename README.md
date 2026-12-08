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
- Two certificates: **ECDSA P-256** on port 443 and **ML-DSA-65** (FIPS 204, post-quantum
  signatures) on port 8443, so key exchange and authentication can be measured separately.
- For the load test the server is limited to **one CPU** and nginx to one worker.

## Run

Requires Docker.

```bash
docker compose up -d --build
docker compose exec client python3 bench.py                 # localhost, n=200
docker compose exec client python3 bench.py --delay-ms 25   # +25 ms RTT via netem
docker compose exec client python3 bench.py --speed-seconds 3   # + raw primitive speed
python3 loadtest.py                                           # concurrent handshakes, server CPU
docker compose exec client sh capture.sh 25 8443              # tcpdump one handshake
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
| Server cost | `loadtest.py`: 6 parallel `openssl s_time` clients for 10 s per configuration against a 1-CPU server; handshakes/s and server CPU time per handshake from the container's cgroup `cpu.stat` |
| Packets | `capture.sh`: tcpdump of one handshake, to see segments and round trips |

The negotiated group is checked on every run, so a silent fallback to
classical TLS would stop the benchmark.

## Results

Apple Silicon (arm64), Docker Desktop, OpenSSL 3.5.10, nginx 1.26.3.
n = 200 full handshakes per configuration after 10 warm-up runs. Raw data in `results/`.

### Handshake latency (median, ms)

| Added delay | ECDSA + X25519 | ECDSA + X25519MLKEM768 | ECDSA + MLKEM768 | **ML-DSA-65 + X25519MLKEM768** (fully PQ) |
|---|---:|---:|---:|---:|
| 0 ms (localhost) | 1.950 | 2.114 | 1.961 | 2.828 |
| 25 ms | 35.006 | 35.656 | 35.078 | 38.130 |
| 100 ms | 112.548 | 113.542 | 113.067 | 116.263 |

Hybrid key exchange adds about 0.2–1.0 ms; an ML-DSA certificate adds about 0.7–3.4 ms.
Neither overhead grows between 25 ms and 100 ms of added delay, so neither is an extra
round trip (confirmed by the packet capture below); it is processing and transmission time.

### Handshake size (bytes)

| Certificate | Group | Client sent | Client received |
|---|---|---:|---:|
| ECDSA | X25519 | 321 | 765 |
| ECDSA | X25519MLKEM768 | 1,497 (+1,176) | 1,842 (+1,077) |
| ECDSA | MLKEM768 | 1,465 | 1,821 |
| ML-DSA-65 | X25519 | 321 | 9,129 (+8,364) |
| ML-DSA-65 | X25519MLKEM768 | 1,497 | **10,205** |

The extra bytes match the standards: the hybrid key share adds an ML-KEM-768
encapsulation key (1,184 B) and ciphertext (1,088 B, FIPS 203); the ML-DSA-65
certificate adds a 1,952 B public key and two 3,309 B signatures (one on the
certificate, one in CertificateVerify, FIPS 204).

### Server cost under load (one CPU core)

| Certificate | Group | Handshakes/s | vs ECDSA+X25519 | Server CPU per handshake |
|---|---|---:|---:|---:|
| ECDSA | X25519 | 4,283–4,721 | — | 217–236 µs |
| ECDSA | X25519MLKEM768 | 3,466–3,824 | −19% | 270–291 µs |
| ECDSA | MLKEM768 | 3,676–4,952 | −14% to +5% | 205–236 µs |
| ML-DSA-65 | X25519 | 990–1,005 | −77 to −79% | 1,030–1,039 µs |
| ML-DSA-65 | X25519MLKEM768 | 915–966 | **−79 to −80%** | 1,078–1,112 µs |

Ranges are two independent runs; differences under ~10% are noise.

### Primitive speed (`openssl speed`, ops/s, one core)

| Operation | ops/s |
|---|---:|
| X25519 key agreement | 27,391 |
| ML-KEM-768 keygen / encaps / decaps | 27,857 / 41,637 / 26,722 |
| ECDSA P-256 sign / verify | 57,831 / 18,863 |
| **ML-DSA-65 sign** / verify | **1,313** / 7,271 |

### Packet capture: one fully post-quantum handshake (25 ms delay)

```
t (ms)  dir   TCP payload
  0.0   C→S   1,402  ClientHello (hybrid key share) - one segment, below the 1,460 B MSS
  4.0   S→C   2,896 + 1,200          ServerHello … Certificate (ML-DSA)
  5.5   S→C   2,896 + 1,200 + 2,009  … CertificateVerify, Finished  (10,201 B of payload)
 29.7   C→S   client Finished: one RTT (25 ms) after the server flight
```

The 10.2 KB server flight is ~7 full segments, inside TCP's initial congestion
window of 10 segments (≈14.5 KB), so it does not wait for an ACK.

### Findings

1. **Post-quantum key exchange is cheap.** Hybrid X25519MLKEM768 costs ~1 KB more in
   each direction, under 1 ms of latency, no extra round trip, and about 20% of server
   handshake capacity. This is why browsers and CDNs could deploy it by default.
2. **Post-quantum authentication is the expensive part.** An ML-DSA-65 certificate cuts
   a server core's handshake capacity by ~80% (≈1,000/s vs ≈4,500/s), because ML-DSA
   signing is ~44× slower than ECDSA (1,313 vs 57,831 signs/s) and every full handshake
   signs once. It also adds ~8.4 KB per handshake.
3. **The real risk is the congestion window, not the CPU.** A self-signed ML-DSA
   certificate still fits in the initial window. A real chain (leaf + intermediate, both
   ML-DSA-65) adds another ~5.3 KB: roughly 1.8 + 2 × (1.95 + 3.31) + 3.31 ≈ 15.6 KB,
   above ~14.5 KB, which would cost one extra round trip (an estimate from the measured
   sizes, not measured here). This is why approaches such as KEMTLS, certificate
   compression and Merkle Tree Certificates are being researched.
4. **A hypothesis refuted by measurement.** I expected the larger hybrid ClientHello to
   be split across two TCP segments; the capture shows 1,402 B in one segment, below the MSS.

## Limitations

- **Single machine.** Client and server share one host, so latency mostly reflects CPU
  time, not a real network. `--delay-ms` only adds fixed delay, not loss or bandwidth limits.
- **Self-signed ML-DSA certificate.** Public CAs do not issue ML-DSA certificates yet,
  so chain size and the extra-RTT estimate above are computed, not measured.
- **Load generator on the same host.** The server is capped at one CPU so the client is
  not the bottleneck, but absolute handshakes/s depend on this laptop.
- **curl timing** includes client-side process work; compare configurations with each
  other rather than reading the absolute numbers as server latency.
