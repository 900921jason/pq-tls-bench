#!/usr/bin/env python3
"""Compare classical, hybrid and pure post-quantum TLS 1.3 key exchange.

Runs inside the client container (see README). For each key-exchange group it
measures:
  * handshake latency  -- curl's time_appconnect minus time_connect
  * handshake bytes    -- bytes read/written as reported by openssl s_client
for each server certificate (ECDSA P-256 on :443, ML-DSA-65 on :8443) and,
once, the raw speed of the primitives with `openssl speed`.

Results are printed as a Markdown table and saved as JSON under /results.
"""

import argparse
import datetime
import json
import re
import statistics
import subprocess
import sys

GROUPS = ["X25519", "X25519MLKEM768", "MLKEM768"]
CERTS = {"ecdsa": 443, "mldsa": 8443}   # certificate type -> server port


def run(cmd, stdin=None):
    return subprocess.run(cmd, input=stdin, capture_output=True, text=True)


def handshake_info(group, port):
    """Return (negotiated group, signature type, bytes read, bytes written)."""
    out = run(["openssl", "s_client", "-connect", f"server:{port}", "-tls1_3",
               "-groups", group, "-servername", "server"], stdin="").stdout
    # OpenSSL 3.5 reports hybrid/PQ groups as "Negotiated TLS1.3 group: X"
    # but classical ones as "Peer Temp Key: X, 253 bits".
    negotiated = re.search(r"(?:Negotiated TLS1\.3 group|Peer Temp Key): ([^\s,]+)", out)
    sizes = re.search(r"SSL handshake has read (\d+) bytes and written (\d+) bytes", out)
    sig = re.search(r"Peer signature type: (\S+)", out)
    if not negotiated or not sizes or not sig:
        sys.exit(f"s_client could not complete a {group} handshake on :{port}:\n{out}")
    return negotiated.group(1), sig.group(1), int(sizes.group(1)), int(sizes.group(2))


def handshake_ms(group, port):
    """Time one full TLS handshake (TCP connect excluded), in milliseconds."""
    res = run(["curl", "-sk", "--curves", group, "-o", "/dev/null",
               "-w", "%{time_connect} %{time_appconnect}", f"https://server:{port}/"])
    if res.returncode != 0:
        sys.exit(f"curl failed for {group}: {res.stderr}")
    connect, appconnect = map(float, res.stdout.split())
    return (appconnect - connect) * 1000


def latency_stats(group, port, n, warmup):
    for _ in range(warmup):
        handshake_ms(group, port)
    samples = sorted(handshake_ms(group, port) for _ in range(n))
    return {
        "n": n,
        "median_ms": statistics.median(samples),
        "mean_ms": statistics.fmean(samples),
        "p95_ms": samples[int(0.95 * (n - 1))],
        "stdev_ms": statistics.stdev(samples),
    }


def primitive_speed(seconds):
    """Raw ops/sec of the key-exchange primitives, from `openssl speed`."""
    res = run(["openssl", "speed", "-seconds", str(seconds), "-mlock",
               "ecdhx25519", "ML-KEM-768", "ecdsap256", "ML-DSA-65"])
    return res.stdout + res.stderr


def set_delay(ms):
    """Add `ms` of one-way delay on the client's egress (RTT grows by `ms`)."""
    if ms:
        run(["tc", "qdisc", "replace", "dev", "eth0", "root", "netem", "delay", f"{ms}ms"])
    else:
        run(["tc", "qdisc", "del", "dev", "eth0", "root"])


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-n", type=int, default=200, help="handshakes per group (default 200)")
    parser.add_argument("--warmup", type=int, default=10, help="untimed handshakes first (default 10)")
    parser.add_argument("--delay-ms", type=int, default=0,
                        help="extra one-way delay added with netem, to mimic a real network")
    parser.add_argument("--certs", default="ecdsa,mldsa",
                        help="comma-separated certificate types to test (default ecdsa,mldsa)")
    parser.add_argument("--speed-seconds", type=int, default=0,
                        help="also run `openssl speed` for this many seconds per primitive")
    args = parser.parse_args()

    set_delay(args.delay_ms)
    try:
        rows = []
        for cert in args.certs.split(","):
            port = CERTS[cert]
            for group in GROUPS:
                negotiated, sig, read, written = handshake_info(group, port)
                if negotiated != group:
                    sys.exit(f"asked for {group} but the server negotiated {negotiated}")
                rows.append({"cert": cert, "signature": sig, "group": group,
                             "bytes_read": read, "bytes_written": written,
                             **latency_stats(group, port, args.n, args.warmup)})
    finally:
        set_delay(0)

    speed = primitive_speed(args.speed_seconds) if args.speed_seconds else None

    print(f"\nTLS 1.3 full handshakes, n={args.n} per group, added delay={args.delay_ms} ms\n")
    print("| Certificate | Group | Median (ms) | p95 (ms) | Client sent (B) | Client received (B) |")
    print("|---|---|---:|---:|---:|---:|")
    for r in rows:
        print(f"| {r['signature']} | {r['group']} | {r['median_ms']:.3f} | {r['p95_ms']:.3f} "
              f"| {r['bytes_written']} | {r['bytes_read']} |")
    if speed:
        print("\nopenssl speed:\n" + speed)

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = f"/results/{stamp}-delay{args.delay_ms}ms.json"
    with open(path, "w") as f:
        json.dump({"args": vars(args), "openssl": run(["openssl", "version"]).stdout.strip(),
                   "results": rows, "openssl_speed": speed}, f, indent=2)
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
