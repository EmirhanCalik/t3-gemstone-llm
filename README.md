# T3 Gemstone LLM

[Türkçe](#türkçe) · [English](#english)

![T3 Gemstone LLM sohbet ekranı](docs/img/chat-dark.png)

## Türkçe

T3 Gemstone O1 (TI AM67A) üzerinde bulutsuz yapay zekâ. Küçük bir dil modeli kartın işlemcisinde
(4× Cortex-A53, llama.cpp) çalışır. Aynı ağdaki her cihaz tarayıcıdan sohbet edebilir. Sıradaki adım:
Edge AI hızlandırıcıda (C7x + MMA) çalışan nesne tespiti ve bu tespitleri doğal dile çeviren model.
Bütün hız ve bellek rakamları O1'de ölçüldü.

**Neler var**

- Kartın sunduğu, bağımlılıksız tek dosyalık sohbet arayüzü (`web/chat.html`): akışlı cevap, Markdown,
  her cevabın altında istem okuma ve token üretimi zaman çizgisi, hız ve süre ölçümleri, kayıtlı sohbet,
  yeniden üretme, açık ve koyu tema, mobil görünüm.
- Kartın içinde çevrimdışı Türkçe Vikipedi (687 bin madde, 512 MB): soru önce aranır, model cevabı
  bulunan maddeden yazar, kaynak cevabın altında görünür. O1'de 10 bilgi sorusunda doğru cevap 5'ten 9'a
  çıktı; bedeli ilk tokenden önce yaklaşık 10 sn ([ölçüm](docs/llm-bench.md#vikipedi-bilgi-tabanı-2026-12-21)).
- O1'de 7 modelin ölçümü: hız, tepe bellek, çekirdek ölçeklemesi, nicemleme ve repack etkisi,
  Türkçe/İngilizce örnek cevaplar ([sonuçlar](docs/llm-bench.md)).
- TIDL hızlandırıcının neden LLM çalıştıramadığının belgelerle incelemesi ([docs/tidl-llm.md](docs/tidl-llm.md)).

**O1'de ölçülen özet** (4 çekirdek, llama.cpp `f8437be`)

| Model | İstem okuma | Üretim | Tepe bellek |
|---|---|---|---|
| gemma-3-1b-it-Q4_0 (sohbet varsayılanı) | 16,3 token/sn | 5,8 token/sn | 1427 MB |
| Qwen3-0.6B-Q4_0 (en hızlı) | 26,2 token/sn | 6,9 token/sn | 688 MB |
| Qwen3-1.7B-Q4_0 (en doğru) | 8,6 token/sn | 3,0 token/sn | 1837 MB |

gemma-3-1b, hız ile Türkçe kalitesi arasındaki denge noktası: Qwen3-0.6B daha hızlı ama Türkçesi
bozuk, Qwen3-1.7B daha doğru ama yavaş ve belleğin çoğunu tutuyor.

**Kurulum (O1'de, ~30 dk)**

Adım adım rehber, model indirme adresleri, açılışta başlatma ve sorun giderme:
**[docs/kurulum.md](docs/kurulum.md)**. Kısaca:

```bash
# 1. llama.cpp'yi derle (~20 dk)
git clone https://github.com/ggml-org/llama.cpp ~/llama.cpp && git -C ~/llama.cpp checkout f8437be
cmake -S ~/llama.cpp -B ~/llama.cpp/build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=OFF
cmake --build ~/llama.cpp/build -j3 --target llama-server llama-bench llama-completion

# 2. Modeli indir (722 MB)
mkdir -p ~/models && curl -L -o ~/models/gemma-3-1b-it-Q4_0.gguf \
  https://huggingface.co/unsloth/gemma-3-1b-it-GGUF/resolve/main/gemma-3-1b-it-Q4_0.gguf

# 3. Bu repoyu al ve sohbeti ağa aç, sonra aynı ağdan http://<kartın adresi>:8080
git clone https://github.com/EmirhanCalik/t3-gemstone-llm ~/t3-gemstone-llm
~/t3-gemstone-llm/scripts/o1_serve.sh ~/models/gemma-3-1b-it-Q4_0.gguf
```

Sunucuda kimlik doğrulama yok; yalnızca güvendiğin bir ağda aç. Kart yük altında 80 °C'yi geçiyor,
soğutucu ve fan önerilir.

**Ölçüm araçları (O1'de, repo klasöründe)**

```bash
scripts/o1_llm_bench.sh ~/llama.cpp/build/bin ~/models results/llm   # llama-bench + tepe bellek
python3 -m o1evl.llmbench results/llm --decimal ,                     # Markdown tablo
scripts/o1_llm_sample.sh ~/llama.cpp/build/bin ~/models results/llm-sample
```

**Geliştirme ve testler**

```bash
pip install -e .[dev]
bash scripts/verify.sh                 # ruff + pytest
cd web && npm ci && npx playwright test  # arayüz uçtan uca testleri (sahte sunucuyla, kart gerekmez)
```

Bağımsız bir açık kaynak projesidir; T3 Foundation ile bağlantılı değildir.

## English

Cloud-free AI on the T3 Gemstone O1 (TI AM67A). A small language model runs on the board's CPU
(4× Cortex-A53, llama.cpp), and any device on the same network can chat with it from a browser. Next
step: object detection on the Edge AI accelerator (C7x + MMA), with the model turning detections into
plain language. Every speed and memory figure was measured on the O1.

**What is here**

- A dependency-free, single-file chat UI the board serves itself (`web/chat.html`): streaming replies,
  Markdown, a per-answer timeline of prompt reading and token generation, speed and latency figures,
  saved conversation, regenerate, light and dark themes, mobile layout.
- Offline Turkish Wikipedia on the board (687k articles, 512 MB): the question is looked up first, the
  model answers from the passages found, and the sources show under the answer. On 10 fact questions
  on the O1, correct answers went from 5 to 9, for about 10 s more before the first token.
- Seven models measured on the O1: speed, peak memory, thread scaling, quantisation and repack effects,
  Turkish/English sample answers ([results](docs/llm-bench.md)).
- Why the TIDL accelerator cannot run an LLM, from TI's own operator documentation ([docs/tidl-llm.md](docs/tidl-llm.md)).

| Model | Prompt | Generation | Peak memory |
|---|---|---|---|
| gemma-3-1b-it-Q4_0 (chat default) | 16.3 tok/s | 5.8 tok/s | 1427 MB |
| Qwen3-0.6B-Q4_0 (fastest) | 26.2 tok/s | 6.9 tok/s | 688 MB |
| Qwen3-1.7B-Q4_0 (most accurate) | 8.6 tok/s | 3.0 tok/s | 1837 MB |

Setup takes about 30 minutes: build llama.cpp, download a model, clone this repository on the board, run
`scripts/o1_serve.sh` and open `http://<board address>:8080`. Step by step, with model sources, start-on-boot and
troubleshooting: [docs/kurulum.md](docs/kurulum.md#english). The server has no
authentication; only expose it on a network you trust. Checks: `bash scripts/verify.sh` (ruff + pytest)
and `cd web && npm ci && npx playwright test` (UI end-to-end tests against a mocked server).

Independent open-source project, not affiliated with the T3 Foundation. License: MIT.
