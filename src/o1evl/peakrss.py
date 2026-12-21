"""Run a command and report its peak resident memory (Linux/macOS).

The O1 image has no /usr/bin/time, so this replaces `time -v` for the benchmarks:

    python3 -m o1evl.peakrss --out run.rss -- ./llama-bench -m model.gguf

The child's stdout/stderr pass through unchanged. The peak RSS line goes to stderr
and, with --out, to a file as `max_rss_kb=<n>`.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

RSS_KEY = "max_rss_kb"


def format_rss_line(max_rss_kb: int) -> str:
    return f"{RSS_KEY}={max_rss_kb}"


def parse_rss_line(text: str) -> int | None:
    """Return the last `max_rss_kb=<n>` value found in text, or None."""
    value = None
    for line in text.splitlines():
        key, sep, raw = line.strip().partition("=")
        if sep and key == RSS_KEY and raw.strip().isdigit():
            value = int(raw.strip())
    return value


def ru_maxrss_to_kb(ru_maxrss: int, platform: str = sys.platform) -> int:
    """ru_maxrss is KiB on Linux but bytes on macOS."""
    return ru_maxrss // 1024 if platform == "darwin" else ru_maxrss


def run_with_peak_rss(cmd: list[str]) -> tuple[int, int]:
    """Run cmd, return (exit code, peak RSS of the child in KiB)."""
    import resource  # Unix only; imported here so the module loads on Windows.

    proc = subprocess.run(cmd, check=False)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return proc.returncode, ru_maxrss_to_kb(usage.ru_maxrss)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a command and report its peak RSS")
    parser.add_argument("--out", help="also write the peak RSS line to this file")
    parser.add_argument("cmd", nargs=argparse.REMAINDER, help="-- command [args...]")
    args = parser.parse_args(argv)
    cmd = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not cmd:
        parser.error("no command given")
    code, kb = run_with_peak_rss(cmd)
    line = format_rss_line(kb)
    print(line, file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(line + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
