# Kurulum / Setup

[Türkçe](#türkçe) · [English](#english)

## Türkçe

Bu rehber, boş bir T3 Gemstone O1'de sohbet arayüzünü ağa açmaya kadar giden yolu anlatır. Toplam
süre yaklaşık 30 dakika; bunun 20 dakikası llama.cpp derlemesi.

### Gerekenler

- T3 Gemstone O1, kartın Ubuntu 24.04 imajıyla açılmış ve ağa bağlı.
- Diskte yaklaşık 3 GB boş yer (llama.cpp derlemesi ve bir model).
- Bir soğutucu ve fan. Model çalışırken çip ölçümlerimizde 82 °C'ye çıktı. Kart ısınınca hızını
  düşüremiyor (cpufreq yok); 125 °C'de kendini kapatır.
- Tarayıcısı olan, aynı ağdaki herhangi bir cihaz.

### 1. Paketler

```bash
sudo apt update
sudo apt install -y build-essential cmake git curl python3
```

Saat yanlışsa `git` ve `curl` TLS hatası verir. Kartta pil destekli saat yoksa önce saati ayarla:
`sudo date -s "2026-12-21 18:00"`.

### 2. llama.cpp'yi derle

```bash
git clone https://github.com/ggml-org/llama.cpp ~/llama.cpp
git -C ~/llama.cpp checkout f8437be   # ölçümlerin yapıldığı sürüm
cmake -S ~/llama.cpp -B ~/llama.cpp/build -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=OFF
cmake --build ~/llama.cpp/build -j3 --target llama-server llama-bench llama-completion
```

`GGML_NATIVE=ON`, A53'te `-mcpu=cortex-a53+nodotprod` olarak çözülür. Bellek kısıtlı olduğu için
derlemeyi `-j3` ile yaptık.

### 3. Modeli indir

```bash
mkdir -p ~/models
curl -L -o ~/models/gemma-3-1b-it-Q4_0.gguf \
  https://huggingface.co/unsloth/gemma-3-1b-it-GGUF/resolve/main/gemma-3-1b-it-Q4_0.gguf
```

Kartın internet çıkışı yoksa dosyayı bilgisayarda indirip kopyala:
`scp gemma-3-1b-it-Q4_0.gguf <kullanıcı>@<kartın adresi>:~/models/`.

Diğer ölçülen modeller (hepsi O1'de denendi, sonuçlar [llm-bench.md](llm-bench.md)):

| Model | Kaynak | Boyut | Ne zaman |
|---|---|---|---|
| gemma-3-1b-it-Q4_0 | `unsloth/gemma-3-1b-it-GGUF` | 722 MB | Varsayılan: akıcı Türkçe, 5,8 token/sn |
| Qwen3-0.6B-Q4_0 | `unsloth/Qwen3-0.6B-GGUF` | 382 MB | En hızlı (6,9 token/sn), en az bellek; Türkçe sohbette zayıf |
| Qwen3-1.7B-Q4_0 | `unsloth/Qwen3-1.7B-GGUF` | 1057 MB | En doğru; 3,0 token/sn, 1,8 GB bellek |
| Llama-3.2-1B-Instruct-Q4_K_M | `bartowski/Llama-3.2-1B-Instruct-GGUF` | 808 MB | Karşılaştırma için; en yavaşı |

İndirme adresi her zaman `https://huggingface.co/<kaynak>/resolve/main/<model>.gguf` biçimindedir.
Modellerin lisansları sahiplerine aittir (Gemma Terms of Use, Apache 2.0, Llama 3.2 Community License).

### 4. Bu repoyu al ve sohbeti aç

```bash
git clone https://github.com/EmirhanCalik/t3-gemstone-llm ~/t3-gemstone-llm
~/t3-gemstone-llm/scripts/o1_serve.sh ~/models/gemma-3-1b-it-Q4_0.gguf
```

`server is listening on http://0.0.0.0:8080` satırı görününce, aynı ağdaki bir cihazda
`http://<kartın adresi>:8080` adresini aç. Kartın adresini `hostname -I` gösterir.

Ayarlar: `PORT`, `CTX` (bağlam, varsayılan 4096), `THREADS` (varsayılan 4) ve `EXTRA` (ek
llama-server bayrakları) ortam değişkenleriyle değişir, örneğin `PORT=9000 scripts/o1_serve.sh`.
Qwen3 modellerinde düşünme modunu kapat:
`EXTRA="-rea off" scripts/o1_serve.sh ~/models/Qwen3-1.7B-Q4_0.gguf`. Sunucuda kimlik doğrulama yok; yalnızca güvendiğin
bir ağda aç.

### 5. Açılışta kendiliğinden başlasın (isteğe bağlı)

`/etc/systemd/system/t3-gemstone-llm.service`:

```ini
[Unit]
Description=T3 Gemstone LLM chat server
After=network-online.target
Wants=network-online.target

[Service]
User=gemstone
ExecStart=/home/gemstone/t3-gemstone-llm/scripts/o1_serve.sh /home/gemstone/models/gemma-3-1b-it-Q4_0.gguf
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now t3-gemstone-llm
journalctl -u t3-gemstone-llm -f    # kayıtlar
```

Kullanıcı adı `gemstone` değilse `User=` ve yolları değiştir.

### Sorun giderme

| Belirti | Neden ve çözüm |
|---|---|
| Sayfa "Sunucuya ulaşılamadı" diyor | Sunucu çalışmıyor ya da adres yanlış. Kartta `pgrep -a llama-server`; arayüzde Ayarlar'dan adresi kontrol et. |
| Sayfa hiç açılmıyor | Güvenlik duvarı açıksa portu aç: `sudo ufw allow 8080/tcp`. |
| `failed to load model` | Model yolu yanlış ya da indirme yarım kaldı; dosya boyutunu tablodakiyle karşılaştır. |
| Cevaplar yanlış bilgi içeriyor | 1B model genel bilgide yanılabiliyor; ölçümlerde yanlış cevaplar gördük. Kritik bilgi için kullanma. |
| Kart çok ısınıyor | Soğutucu ve fan tak; uzun yükte kartı kapalı kutuda çalıştırma. |

## English

From a fresh T3 Gemstone O1 to the chat page on your network in about 30 minutes, 20 of them for the
llama.cpp build.

1. **Requirements:** the board on its Ubuntu 24.04 image and on a network, about 3 GB free disk, and a
   heatsink with a fan. The chip reached 82 °C under load in our runs; the board cannot throttle
   (no cpufreq) and shuts down at 125 °C.
2. **Packages:** `sudo apt install -y build-essential cmake git curl python3`. Set the clock first if it
   is wrong, or TLS will fail.
3. **Build llama.cpp** at commit `f8437be` with the four commands in step 2 above (`-j3`).
4. **Download a model:** `gemma-3-1b-it-Q4_0.gguf` from `unsloth/gemma-3-1b-it-GGUF` (command in
   step 3). The table above lists the other measured models and their sources.
5. **Serve:** clone this repository and run `scripts/o1_serve.sh ~/models/gemma-3-1b-it-Q4_0.gguf`, then
   open `http://<board address>:8080` from any device on the same network. There is no authentication.
6. **Start on boot (optional):** the systemd unit in step 5 above.
