# o1-edge-vision-llm

[Türkçe](#türkçe) · [English](#english)

## Türkçe

T3 Gemstone O1 (TI AM67A) üzerinde karma yapay zekâ: nesne tespiti Edge AI hızlandırıcıda (TIDL,
C7x + MMA), küçük bir dil modeli işlemcide (4x Cortex-A53, llama.cpp). Tespitler doğal dile
çevrilir, sahne hakkında soru cevaplanır. Bütün hız ve bellek rakamları O1'de ölçülür.

Durum: geliştiriliyor.

- [TIDL neden LLM çalıştırmıyor](docs/tidl-llm.md)
- [O1'de LLM ölçümleri](docs/llm-bench.md)

Ölçüm araçları (O1'de):

```bash
scripts/o1_llm_bench.sh ~/llama.cpp/build/bin ~/models results/llm   # llama-bench + tepe bellek
python3 -m o1evl.llmbench results/llm --decimal ,                     # Markdown tablo
```

Geliştirme: `pip install -e .[dev]`, kontroller `bash scripts/verify.sh` (ruff + pytest).

## English

Hybrid AI on the T3 Gemstone O1 (TI AM67A): object detection on the Edge AI accelerator (TIDL,
C7x + MMA), a small language model on the CPU (4x Cortex-A53, llama.cpp). Detections become
natural-language scene summaries and answers. Every speed and memory figure is measured on the O1.

Status: work in progress.

- [Why TIDL does not run the LLM](docs/tidl-llm.md)
- [LLM measurements on the O1](docs/llm-bench.md)

Development: `pip install -e .[dev]`, checks with `bash scripts/verify.sh` (ruff + pytest).

License: MIT.
