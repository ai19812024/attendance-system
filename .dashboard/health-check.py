#!/usr/bin/env python3
"""
health-check.py — probe the running attendance system.

Exits 0 if every required endpoint is reachable and well-shaped.
Exits 1 on any failure (CI-friendly).

Usage:
    python3 .dashboard/health-check.py
    python3 .dashboard/health-check.py --backend http://127.0.0.1:5000 \
                                       --frontend http://127.0.0.1:3000
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import urllib.error
import urllib.request
from contextlib import closing
from dataclasses import dataclass
from typing import Optional


# ── tiny ANSI helpers (no deps) ───────────────────────────────────────────
def _ansi(code: str) -> str:
    return f"\033[{code}m"


def green(s: str) -> str:  return f"{_ansi('1;32')}{s}{_ansi('0')}"
def red(s: str) -> str:    return f"{_ansi('1;31')}{s}{_ansi('0')}"
def blue(s: str) -> str:   return f"{_ansi('1;34')}{s}{_ansi('0')}"
def dim(s: str) -> str:    return f"{_ansi('2')}{s}{_ansi('0')}"


@dataclass
class Probe:
    name: str
    url: str
    timeout: float = 3.0
    expect_status: tuple[int, ...] = (200, 401, 302)
    expect_json: bool = False

    def run(self) -> tuple[bool, str]:
        req = urllib.request.Request(self.url, headers={"User-Agent": "health-check/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                code = r.status
                body = r.read(4096)
        except urllib.error.HTTPError as e:
            code = e.code
            body = b""
        except (urllib.error.URLError, socket.timeout, ConnectionError) as e:
            return False, f"{type(e).__name__}: {e}"

        if code not in self.expect_status:
            return False, f"HTTP {code} (expected one of {self.expect_status})"

        if self.expect_json and body:
            try:
                json.loads(body)
            except ValueError:
                return False, "non-JSON response"

        return True, f"HTTP {code}"


def port_open(host: str, port: int, timeout: float = 1.5) -> bool:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as s:
        s.settimeout(timeout)
        try:
            s.connect((host, port))
            return True
        except OSError:
            return False


def split_origin(origin: str) -> tuple[str, int]:
    # Naive split that handles http://host:port (no path).
    s = origin.replace("http://", "").replace("https://", "").rstrip("/")
    if ":" in s:
        host, port = s.split(":", 1)
        return host, int(port)
    return s, 80


def main() -> int:
    parser = argparse.ArgumentParser(description="Attendance system health probe.")
    parser.add_argument("--backend",  default="http://127.0.0.1:5000")
    parser.add_argument("--frontend", default="http://127.0.0.1:3000")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    probes = [
        # Flask side.
        Probe("backend: root",          f"{args.backend}/",                 expect_status=(200,)),
        Probe("backend: /api/v1/tenant", f"{args.backend}/api/v1/tenant",   expect_json=True),
        Probe("backend: /api/v1/me",     f"{args.backend}/api/v1/me",       expect_status=(200, 401)),
        # Next.js side (optional — frontend may be off in backend-only mode).
        Probe("frontend: root",          f"{args.frontend}/",
              expect_status=(200, 302, 404), timeout=4.0),
    ]

    # Pre-check ports so we get clean messages instead of cryptic errors.
    b_host, b_port = split_origin(args.backend)
    f_host, f_port = split_origin(args.frontend)

    print(blue("Attendance health probe"))
    print(dim(f"  backend:  {args.backend}"))
    print(dim(f"  frontend: {args.frontend}"))
    print()

    if not port_open(b_host, b_port):
        print(red(f"  ✗ backend port {b_host}:{b_port} unreachable — Flask not running"))
        print(dim("    start it:   bash run.sh backend"))
        return 1

    frontend_alive = port_open(f_host, f_port)
    if not frontend_alive:
        print(dim(f"  · frontend port {f_host}:{f_port} closed — skipping frontend checks"))

    failures = 0
    for p in probes:
        if p.name.startswith("frontend") and not frontend_alive:
            continue
        ok, detail = p.run()
        mark = green("✓") if ok else red("✗")
        line = f"  {mark} {p.name:<32} {detail}"
        print(line)
        if not ok:
            failures += 1

    print()
    if failures:
        print(red(f"  {failures} check(s) failed"))
        return 1
    print(green("  all checks passed"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
