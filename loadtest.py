#!/usr/bin/env python3
"""Server-side cost of each handshake type under concurrent load.

Run on the host (it drives both containers with `docker compose exec`):

    python3 loadtest.py [--seconds 10] [--clients 6]

The server container is limited to one CPU and nginx runs one worker
(see docker-compose.yml), so:
  * throughput at saturation = full handshakes per second per server core
  * server CPU time / handshakes = CPU cost of one handshake on the server
Each `openssl s_time` client opens new connections back to back (no
resumption); the key-exchange group is forced through an OPENSSL_CONF file.
"""
import argparse, datetime, json, re, subprocess, time

GROUPS = ["X25519", "X25519MLKEM768", "MLKEM768"]
CERTS = {"ecdsa": 443, "mldsa": 8443}


def sh(service, cmd):
    return subprocess.run(["docker", "compose", "exec", "-T", service, "sh", "-c", cmd],
                          capture_output=True, text=True, check=True).stdout


def server_cpu_usec():
    return int(re.search(r"usage_usec (\d+)", sh("server", "cat /sys/fs/cgroup/cpu.stat")).group(1))


def load(group, port, seconds, clients):
    conf = (f"printf 'openssl_conf=d\\n[d]\\nssl_conf=s\\n[s]\\nsystem_default=sd\\n[sd]\\nGroups={group}\\n'"
            f" > /tmp/{group}.cnf")
    sh("client", conf)
    one = (f"OPENSSL_CONF=/tmp/{group}.cnf openssl s_time -connect server:{port} -new -tls1_3 "
           f"-time {seconds} 2>/dev/null | grep 'connections in' | tail -1")
    cmd = " & ".join(f"({one})" for _ in range(clients)) + " & wait"
    cpu0, t0 = server_cpu_usec(), time.time()
    out = sh("client", cmd)
    wall, cpu = time.time() - t0, server_cpu_usec() - cpu0
    conns = sum(int(m) for m in re.findall(r"(\d+) connections in \d+ real", out))
    return {"handshakes": conns, "seconds": seconds,
            "handshakes_per_s": conns / seconds,
            "server_cpu_s": cpu / 1e6,
            "server_cpu_util": cpu / 1e6 / wall,
            "server_us_per_handshake": cpu / conns}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=int, default=10)
    ap.add_argument("--clients", type=int, default=6, help="parallel s_time processes")
    args = ap.parse_args()
    rows = []
    for cert, port in CERTS.items():
        for g in GROUPS:
            r = {"cert": cert, "group": g, **load(g, port, args.seconds, args.clients)}
            rows.append(r)
            print(f"{cert:6s} {g:15s} {r['handshakes_per_s']:8.0f} hs/s  "
                  f"server CPU {r['server_cpu_util']*100:5.1f}%  {r['server_us_per_handshake']:6.0f} us/hs", flush=True)
    base = rows[0]["handshakes_per_s"]
    print("\n| Certificate | Group | Handshakes/s (1 core) | vs ECDSA+X25519 | Server CPU per handshake (µs) |")
    print("|---|---|---:|---:|---:|")
    for r in rows:
        print(f"| {r['cert']} | {r['group']} | {r['handshakes_per_s']:,.0f} | "
              f"{r['handshakes_per_s']/base*100-100:+.0f}% | {r['server_us_per_handshake']:.0f} |")
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = f"results/{stamp}-loadtest.json"
    json.dump({"args": vars(args), "results": rows}, open(path, "w"), indent=2)
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
