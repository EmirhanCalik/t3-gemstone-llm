"""Summarise llama-bench results measured on the O1.

Input: a directory with, per model run, `<name>.jsonl` (llama-bench `-o jsonl`)
and optionally `<name>.rss` (from o1evl.peakrss). Output: a Markdown table.

    python -m o1evl.llmbench results/llm            # dot decimals
    python -m o1evl.llmbench results/llm --decimal ,
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from o1evl.peakrss import parse_rss_line


@dataclass(frozen=True)
class BenchRow:
    model: str  # GGUF file name without extension
    model_type: str  # e.g. "qwen3 0.6B Q4_0"
    size_bytes: int
    n_params: int
    n_threads: int
    test: str  # e.g. "pp128", "tg64", "pp128+tg64", "tg64@d512"
    avg_ts: float  # tokens per second
    stddev_ts: float


def test_label(n_prompt: int, n_gen: int, n_depth: int = 0) -> str:
    if n_prompt < 0 or n_gen < 0 or n_depth < 0:
        raise ValueError("token counts must be non-negative")
    parts = []
    if n_prompt:
        parts.append(f"pp{n_prompt}")
    if n_gen:
        parts.append(f"tg{n_gen}")
    if not parts:
        raise ValueError("test has neither prompt nor generated tokens")
    label = "+".join(parts)
    return f"{label}@d{n_depth}" if n_depth else label


def model_stem(filename: str) -> str:
    # llama-bench writes the path as given on the target (POSIX), but accept both styles.
    name = PureWindowsPath(filename).name if "\\" in filename else PurePosixPath(filename).name
    return name[:-5] if name.lower().endswith(".gguf") else name


def row_from_record(rec: dict) -> BenchRow:
    try:
        return BenchRow(
            model=model_stem(str(rec["model_filename"])),
            model_type=str(rec.get("model_type", "")),
            size_bytes=int(rec["model_size"]),
            n_params=int(rec["model_n_params"]),
            n_threads=int(rec["n_threads"]),
            test=test_label(int(rec["n_prompt"]), int(rec["n_gen"]), int(rec.get("n_depth", 0))),
            avg_ts=float(rec["avg_ts"]),
            stddev_ts=float(rec.get("stddev_ts", 0.0)),
        )
    except KeyError as exc:
        raise ValueError(f"llama-bench record lacks field {exc}") from exc


def parse_bench_output(text: str) -> list[BenchRow]:
    """Parse llama-bench `-o json` (array) or `-o jsonl` (one object per line)."""
    stripped = text.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        records = json.loads(stripped)
    else:
        records = [json.loads(line) for line in stripped.splitlines() if line.strip()]
    return [row_from_record(r) for r in records]


def load_results(directory: Path) -> tuple[list[BenchRow], dict[str, int]]:
    """Read every *.jsonl in directory and the matching *.rss peak memory files.

    The RSS map is keyed by the run file's stem, which the bench script names after the model.
    """
    rows: list[BenchRow] = []
    rss: dict[str, int] = {}
    for path in sorted(directory.glob("*.jsonl")):
        rows.extend(parse_bench_output(path.read_text(encoding="utf-8")))
        rss_path = path.with_suffix(".rss")
        if rss_path.exists():
            kb = parse_rss_line(rss_path.read_text(encoding="utf-8"))
            if kb is not None:
                rss[path.stem] = kb
    return rows, rss


def _num(value: float, digits: int, decimal: str) -> str:
    return f"{value:.{digits}f}".replace(".", decimal)


def render_markdown(rows: list[BenchRow], rss_kb: dict[str, int], decimal: str = ".") -> str:
    """One line per (model, threads); one column per test, in first-seen order."""
    if not rows:
        return "_no results_\n"
    tests: list[str] = []
    for r in rows:
        if r.test not in tests:
            tests.append(r.test)
    keys: list[tuple[str, int]] = []
    cells: dict[tuple[str, int, str], BenchRow] = {}
    for r in rows:
        key = (r.model, r.n_threads)
        if key not in keys:
            keys.append(key)
        cells[(r.model, r.n_threads, r.test)] = r

    header = ["Model", "Size (MB)", "Threads", *[f"{t} (tok/s)" for t in tests], "Peak RSS (MB)"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for model, threads in keys:
        first = next(r for r in rows if r.model == model)
        row = [model, _num(first.size_bytes / 1e6, 0, decimal), str(threads)]
        for t in tests:
            c = cells.get((model, threads, t))
            row.append(
                "-"
                if c is None
                else f"{_num(c.avg_ts, 2, decimal)} ± {_num(c.stddev_ts, 2, decimal)}"
            )
        kb = rss_kb.get(model)
        row.append("-" if kb is None else _num(kb / 1024, 0, decimal))
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarise llama-bench results as Markdown")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--decimal", default=".", choices=[".", ","])
    args = parser.parse_args(argv)
    if not args.directory.is_dir():
        parser.error(f"not a directory: {args.directory}")
    rows, rss = load_results(args.directory)
    print(render_markdown(rows, rss, args.decimal), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
