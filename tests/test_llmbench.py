import json

import pytest

from o1evl import llmbench


def rec(**over):
    base = {
        "model_filename": "/home/gemstone/models/Qwen3-0.6B-Q4_0.gguf",
        "model_type": "qwen3 0.6B Q4_0",
        "model_size": 381_964_288,
        "model_n_params": 596_049_920,
        "n_threads": 4,
        "n_prompt": 128,
        "n_gen": 0,
        "n_depth": 0,
        "avg_ts": 21.5,
        "stddev_ts": 0.25,
    }
    base.update(over)
    return base


@pytest.mark.parametrize(
    ("p", "g", "d", "label"),
    [
        (128, 0, 0, "pp128"),
        (0, 64, 0, "tg64"),
        (128, 64, 0, "pp128+tg64"),
        (0, 64, 512, "tg64@d512"),
    ],
)
def test_test_label(p, g, d, label):
    assert llmbench.test_label(p, g, d) == label


@pytest.mark.parametrize(("p", "g", "d"), [(0, 0, 0), (-1, 5, 0), (5, 0, -2)])
def test_test_label_rejects_bad_counts(p, g, d):
    with pytest.raises(ValueError):
        llmbench.test_label(p, g, d)


@pytest.mark.parametrize(
    ("path", "stem"),
    [
        ("/home/gemstone/models/gemma-3-1b-it-Q4_K_M.gguf", "gemma-3-1b-it-Q4_K_M"),
        ("C:\\models\\Model.GGUF", "Model"),
        ("plain-name", "plain-name"),
    ],
)
def test_model_stem(path, stem):
    assert llmbench.model_stem(path) == stem


def test_parse_jsonl_and_json_array_agree():
    records = [rec(), rec(n_prompt=0, n_gen=64, avg_ts=6.1, stddev_ts=0.05)]
    jsonl = "\n".join(json.dumps(r) for r in records) + "\n"
    a = llmbench.parse_bench_output(jsonl)
    b = llmbench.parse_bench_output(json.dumps(records))
    assert a == b
    assert [r.test for r in a] == ["pp128", "tg64"]
    assert a[0].model == "Qwen3-0.6B-Q4_0"
    assert a[1].avg_ts == pytest.approx(6.1)


def test_parse_empty_output():
    assert llmbench.parse_bench_output("  \n") == []


def test_parse_missing_field_is_clear_error():
    bad = rec()
    del bad["avg_ts"]
    with pytest.raises(ValueError, match="avg_ts"):
        llmbench.parse_bench_output(json.dumps(bad))


def test_parse_invalid_json_raises():
    with pytest.raises(json.JSONDecodeError):
        llmbench.parse_bench_output("{not json")


def test_render_markdown_pivots_tests_and_threads():
    rows = llmbench.parse_bench_output(
        json.dumps(
            [
                rec(),
                rec(n_prompt=0, n_gen=64, avg_ts=6.123, stddev_ts=0.05),
                rec(n_threads=2, avg_ts=11.0),
            ]
        )
    )
    md = llmbench.render_markdown(rows, {"Qwen3-0.6B-Q4_0": 512_000})
    lines = md.strip().splitlines()
    assert lines[0] == (
        "| Model | Size (MB) | Threads | pp128 (tok/s) | tg64 (tok/s) | Peak RSS (MB) |"
    )
    assert lines[2] == "| Qwen3-0.6B-Q4_0 | 382 | 4 | 21.50 ± 0.25 | 6.12 ± 0.05 | 500 |"
    # 2-thread run has no tg64 measurement: shown as "-".
    assert lines[3] == "| Qwen3-0.6B-Q4_0 | 382 | 2 | 11.00 ± 0.25 | - | 500 |"


def test_render_markdown_comma_decimal_and_missing_rss():
    rows = llmbench.parse_bench_output(json.dumps(rec()))
    md = llmbench.render_markdown(rows, {}, decimal=",")
    assert "21,50 ± 0,25" in md
    assert md.strip().endswith("| - |")


def test_render_markdown_empty():
    assert llmbench.render_markdown([], {}) == "_no results_\n"


def test_load_results_and_main(tmp_path, capsys):
    (tmp_path / "Qwen3-0.6B-Q4_0.jsonl").write_text(json.dumps(rec()) + "\n", encoding="utf-8")
    (tmp_path / "Qwen3-0.6B-Q4_0.rss").write_text("max_rss_kb=409600\n", encoding="utf-8")
    other = rec(model_filename="/m/gemma-3-1b-it-Q4_0.gguf", model_size=720_000_000)
    (tmp_path / "gemma-3-1b-it-Q4_0.jsonl").write_text(json.dumps(other) + "\n", encoding="utf-8")

    rows, rss = llmbench.load_results(tmp_path)
    assert {r.model for r in rows} == {"Qwen3-0.6B-Q4_0", "gemma-3-1b-it-Q4_0"}
    assert rss == {"Qwen3-0.6B-Q4_0": 409600}

    assert llmbench.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "| Qwen3-0.6B-Q4_0 | 382 | 4 | 21.50 ± 0.25 | 400 |" in out
    assert "| gemma-3-1b-it-Q4_0 | 720 | 4 | 21.50 ± 0.25 | - |" in out


def test_main_rejects_missing_directory(tmp_path):
    with pytest.raises(SystemExit):
        llmbench.main([str(tmp_path / "nope")])
