# O1'de küçük LLM ölçümleri / Small LLMs on the O1

Ölçüm tarihi 2026-12-21. Bütün rakamlar T3 Gemstone O1'de ölçüldü; ham veriler `results/` altında.

## Ortam

| | |
|---|---|
| Kart | T3 Gemstone O1 (TI AM67A), 4x Cortex-A53, Ubuntu 24.04, çekirdek 6.12.24-ti PREEMPT_RT |
| İşlemci özellikleri | `fp asimd aes pmull sha1 sha2 crc32`. dotprod, i8mm, fp16 aritmetiği yok. cpufreq yok (sabit frekans). |
| Bellek | 2517 MB toplam, ölçüm başında 2138 MB kullanılabilir (Edge AI ayrılmış alanları düşülmüş), swap yok |
| llama.cpp | commit `f8437be` (2026-12-20), `-mcpu=cortex-a53+nodotprod`, GCC 13.3, yalnız CPU |
| Ölçüm | `llama-bench -p 128 -n 64 -r 3 -t 4`, tepe bellek `o1evl.peakrss` (ru_maxrss) |
| Sıcaklık | 70 °C'de başladı, 80-82 °C'ye çıktı (soğutucusuz, `results/llm/env.txt`) |

`pp128`: 128 token istem okuma hızı. `tg64`: 64 token üretim hızı. Peak RSS: dosyadan eşlenen sayfalar dahil
tepe bellek.

## 1. Hız ve bellek (4 çekirdek)

| Model | Boyut (MB) | pp128 (tok/s) | tg64 (tok/s) | Tepe RSS (MB) |
|---|---|---|---|---|
| **Qwen3-0.6B-Q4_0** | 376 | **26,16 ± 0,03** | 6,93 ± 0,19 | 688 |
| Qwen3-0.6B-Q4_K_M | 391 | 8,94 ± 0,20 | 4,97 ± 0,00 | 472 |
| Qwen3-0.6B-Q8_0 | 633 | 19,04 ± 0,02 | **8,10 ± 0,00** | 1305 |
| gemma-3-1b-it-Q4_0 | 715 | 16,25 ± 0,60 | 5,78 ± 0,18 | 1427 |
| gemma-3-1b-it-Q4_K_M | 800 | 5,24 ± 0,03 | 3,45 ± 0,04 | 1150 |
| Llama-3.2-1B-Instruct-Q4_K_M | 800 | 4,39 ± 0,01 | 2,61 ± 0,02 | 862 |
| Qwen3-1.7B-Q4_0 | 1051 | 8,58 ± 0,08 | 3,04 ± 0,04 | 1837 |

- **Q4_K_M bu işlemcide yavaş.** Aynı modelde Q4_0 istemi 2,9-3,1 kat hızlı okuyor, 1,4-1,7 kat hızlı üretiyor.
- **Q4_0'ın hızı "repack"ten geliyor ama belleği ikiye katlıyor** (bölüm 3).
- Q8_0 üretimde en hızlı (8,10 tok/s) ama 1,3 GB tutuyor.

## 2. Çekirdek sayısı (Qwen3-0.6B-Q4_0)

| Çekirdek | pp128 (tok/s) | tg64 (tok/s) |
|---|---|---|
| 1 | 6,75 ± 0,01 | 2,21 ± 0,00 |
| 2 | 13,45 ± 0,00 | 3,80 ± 0,00 |
| 3 | 19,53 ± 0,11 | 5,46 ± 0,01 |
| 4 | 26,20 ± 0,01 | 6,93 ± 0,17 |

İstem okuma çekirdekle neredeyse doğrusal artıyor (3,9 kat), üretim 3,1 kat. Darboğaz bellek bant genişliği değil,
işlem gücü. Kamera boru hattı da A53'te iş yapacağı için LLM'e 3 çekirdek verilirse üretim %21 düşer (5,46 tok/s).

## 3. Repack açık/kapalı (Q4_0)

llama.cpp Q4_0 ağırlıklarını yüklerken NEON'a uygun düzene çevirip ayrı bir kopyada tutuyor (`repack`).
`--repack 0` ile tekrar ölçüldü (`results/llm-norepack`):

| Model | repack | pp128 (tok/s) | tg64 (tok/s) | Tepe RSS (MB) |
|---|---|---|---|---|
| Qwen3-0.6B-Q4_0 | açık | 26,16 | 6,93 | 688 |
| Qwen3-0.6B-Q4_0 | kapalı | 9,78 | 5,33 | 458 |
| gemma-3-1b-it-Q4_0 | açık | 16,25 | 5,78 | 1427 |
| gemma-3-1b-it-Q4_0 | kapalı | 6,41 | 3,62 | 759 |

Repack 230 MB (Qwen3-0.6B) ve 668 MB (Gemma) ek bellek karşılığında istemi 2,5-2,7 kat, üretimi 1,3-1,6 kat
hızlandırıyor. Repack kapalı Q4_0 bile Q4_K_M'den hızlı.

## 4. Uçtan uca örnek: tespit JSON'undan sahne özeti

`scripts/o1_llm_sample.sh`: sistem istemi + 4 tespitli ham JSON (2 kişi, 1 araba, 1 köpek), `--temp 0
--repeat-penalty 1.1`, en çok 128 token, Qwen3'te `/no_think`. Süre = istem okuma + üretim (model yükleme hariç).

| Model | Dil | İstem (token / s) | Üretim (token / tok/s) | Toplam (s) | Cevap |
|---|---|---|---|---|---|
| Qwen3-0.6B-Q4_0 | EN | 198 / 7,9 | 39 / 5,19 | 15,4 | Eksik: tek kişi |
| Qwen3-0.6B-Q4_0 | TR | 213 / 8,5 | 127 / 4,29 | 38,1 | Bozuk Türkçe, liste, yarıda kesildi |
| Qwen3-0.6B-Q4_K_M | EN | 198 / 22,3 | 63 / 3,97 | 38,1 | Konumları uydurdu |
| Qwen3-0.6B-Q4_K_M | TR | 213 / 23,8 | 127 / 3,44 | 60,7 | JSON'u geri yazdı |
| Qwen3-0.6B-Q8_0 | EN | 198 / 10,7 | 127 / 4,96 | 36,3 | Koordinatları sıraladı, yarıda kesildi |
| Qwen3-0.6B-Q8_0 | TR | 213 / 11,8 | 127 / 4,69 | 38,9 | "3 tespit", Türkçe-İngilizce karışık |
| gemma-3-1b-it-Q4_0 | EN | 191 / 12,0 | 60 / 5,65 | 22,6 | Eksik: tek kişi, ön/arka plan uydurma |
| gemma-3-1b-it-Q4_0 | TR | 197 / 12,1 | 29 / 5,66 | 17,2 | Akıcı ama eksik: "bir kişi" |
| gemma-3-1b-it-Q4_K_M | EN | 191 / 36,5 | 55 / 3,32 | 53,1 | "Yürüyor, geçiyor" uydurma |
| gemma-3-1b-it-Q4_K_M | TR | 197 / 38,1 | 40 / 3,37 | 50,0 | Park uydurdu |
| Llama-3.2-1B-Q4_K_M | EN | 174 / 39,9 | 52 / 2,54 | 60,4 | Yanlış kutular, köpek yok |
| Llama-3.2-1B-Q4_K_M | TR | 185 / 42,2 | 102 / 2,44 | 84,0 | İstemi tekrar etti |
| Qwen3-1.7B-Q4_0 | EN | 198 / 23,8 | 48 / 2,71 | 41,5 | Sayılar doğru, köpeğin yeri yanlış |
| Qwen3-1.7B-Q4_0 | TR | 213 / 25,1 | 83 / 2,44 | 59,1 | Sayılar doğru, küçük uydurma ("kullanıcı") |

- **Ham JSON'dan sayma ve konum çıkarma 1B ve altı modellerde güvenilmez.** Sayıları doğru veren tek model
  Qwen3-1.7B; o da 41-59 s sürüyor ve 1,8 GB tutuyor.
- **Süreyi istem belirliyor.** 200 tokenlık JSON istemi en hızlı modelde bile 8 s.
- Örnekteki üretim hızı, llama-bench'tekinden düşük (Qwen3-0.6B-Q4_0: 4,3-5,2'ye karşı 6,9 tok/s). Olası
  sebepler: 200 tokenlık bağlam, örnekleme yükü, ısınma. Ayrıştırılmadı.
- Düşünme kapatma: `llama-completion` `-rea off`'u sohbet şablonuna geçirmiyor (`enable_thinking` yalnız
  server/cli'de); Qwen3 `-rea off` ile İngilizce `<think>` bloğu üretti (`results/llm-sample-v1`). `/no_think`
  çalışıyor.

## Karar

**Varsayılan model: Qwen3-0.6B-Q4_0, repack açık, 4 çekirdek.**

- En hızlı istem okuma (26 tok/s) ve hızlı üretim (6,9 tok/s), 688 MB. Görüntü tarafına ~1,4 GB kalıyor.
- İngilizcesi kabul edilebilir; Türkçesi zayıf.

**Tasarım değişikliği:** LLM'e ham JSON verilmeyecek. Sayım, konum (sol/orta/sağ, yakın/uzak) ve güven Python'da
kesin olarak hesaplanacak; LLM yalnızca bu kısa olgu listesini cümleye çevirecek ve soruları cevaplayacak.
Bu hem uydurmayı azaltır hem istemi ~200'den ~60 tokena indirir (Qwen3-0.6B-Q4_0'da ~8 s yerine ~2-3 s,
tahmin; ölçülecek). Olgu listesinden kalıp tabanlı bir özet de üretilecek; LLM yanlış ya da yavaş kalırsa
bu kullanılır.

**Türkçe için yedek: gemma-3-1b-it-Q4_0.** Türkçesi en akıcı olan model, ama repack açıkken 1427 MB. Olgu
listesi istemiyle iki model yeniden karşılaştırılacak (adım 4); Türkçe kalite farkı büyükse Gemma'ya geçilir.

Elenenler: Q4_K_M sürümleri (yavaş), Llama-3.2-1B (Türkçe ve İngilizce bozuk, en yavaş), Qwen3-1.7B (en doğru
ama 2,4-3 tok/s ve 1,8 GB; görüntü modeliyle birlikte belleğe sığmaz).

## Güncelleme: sohbet için gemma-3-1b-it-Q4_0

Tarayıcı sohbetinde (`web/chat.html`) serbest Türkçe sorularla denendi. Qwen3-0.6B, sistem istemiyle Türkçe
cevap verse de cümleleri anlamsız kuruyor. Bunun yerine gemma-3-1b-it-Q4_0 akıcı Türkçe cevap verdi; bir örnekte
"Edge AI nedir? Üç kısa maddeyle açıkla." sorusuna ilk token 2,7 s'de geldi, 168 token 5,3 token/s ile üretildi
(42 tokenlık istem). **Sohbet varsayılanı gemma-3-1b-it-Q4_0.** Kamera özetleri için iki modelin olgu listesi
istemiyle karşılaştırması adım 4'te yapılacak.

Model gerçek bilgilerde hâlâ yanılabiliyor: bir denemede ampulü Nikola Tesla'nın icat ettiğini söyledi.

**Sistem istemi denemesi (gemma-3-1b-it-Q4_0, 2026-12-21, sıcaklık 0,5).** Aynı 6-8 soru üç istemle soruldu:

- "Kısa ve doğru cevap ver" (eski varsayılan): tek kelimelik cevaplar ("Ankara.", "Nikola Tesla."), model kim
  olduğunu bilmiyor. İlk token yaklaşık 1 sn.
- Uzun, kurallı istem (yaklaşık 100 token): her cevaba selam ve "bilmiyorum" ekledi, istem okuma 6-7 sn sürdü.
- Kısa kimlik istemi (yaklaşık 70 token, şu anki varsayılan): tam cümleli doğal cevaplar, kod örneği ve
  maddeli liste düzgün. İstem okuma 4,4-4,9 sn.

İsteme model adını yazınca model adını bozdu ("Graphene-3-1B", "Gème-3-1B"); varsayılandan çıkarıldı.
Bilgi hataları istemden bağımsız sürüyor: "en büyük gezegen Güneş'tir", ampul için Isaac Newton.
**İstem önbelleği ve `--swa-full` (2026-12-21).** Gemma 3 kayan pencereli dikkat (SWA) kullanıyor.
llama-server bu yüzden varsayılan ayarda sohbetler arasında istemi paylaşmıyor (`prompt sharing between
slots is disabled: not supported with a sliding window, it needs --swa-full`). Aynı sistem istemiyle:

| Durum | Varsayılan | `--swa-full` |
|---|---|---|
| Yeni sohbetin ilk sorusu | 62 token, 3,9 sn (önbellek yok) | 13 token, 0,9 sn (47 token önbellekten) |
| Aynı sohbette ikinci soru | 34 token, 2,3 sn | 19 token, 1,3 sn |
| Sunucu belleği (RSS) | 1512 MB | 1540 MB |

`scripts/o1_serve.sh` artık `--swa-full` ile başlatıyor.

**gemma-3-1b ve Qwen3-1.7B, aynı 6 soru (kısa kimlik istemi, sıcaklık 0,5).**

| | gemma-3-1b-it-Q4_0 (`--swa-full`) | Qwen3-1.7B-Q4_0 (`-rea off`) |
|---|---|---|
| Doğru bilgi (5 soru) | 3: Güneş'i gezegen saydı, ampule uydurma isim verdi | 4: ampule yanlış isim verdi |
| İstem okuma (ilk soru sonrası) | 0,9-1,2 sn | 2,5-3,0 sn |
| Üretim | 5,3 token/sn | 2,9 token/sn |
| Sunucu belleği (RSS) | 1551 MB | 2007 MB (boşta 875 MB kaldı) |

Fark bu küçük sette tek soru. Gemma iki kat hızlı ve görüntü modeline daha çok bellek bırakıyor:
**varsayılan gemma-3-1b-it-Q4_0 kalıyor.** Doğruluk öncelikliyse Qwen3-1.7B, `EXTRA="-rea off"` ile
çalışır. İki model de genel bilgide yanılıyor; kritik bilgi için kullanılmamalı.

## Summary (EN)

Measured on the O1 (4x Cortex-A53, no dotprod), llama.cpp `f8437be`. Q4_0 with llama.cpp's repack is 2.9-3.1x
faster at prompt processing than Q4_K_M, at the cost of a second weight copy (+230 MB for Qwen3-0.6B). Speed
scales almost linearly with cores (compute bound). Given raw detection JSON, no model at or below 1B counted
the objects correctly; Qwen3-1.7B did, but needs 41-59 s and 1.8 GB. Decision: Qwen3-0.6B-Q4_0 (26 tok/s
prompt, 6.9 tok/s generation, 688 MB) fed with facts precomputed in Python (counts, positions) instead of raw
JSON, with a template-based fallback; gemma-3-1b-it-Q4_0 is the Turkish-quality alternative to re-test.

## Vikipedi bilgi tabanı (2026-12-21)

1B model genel bilgide yanılıyor (ampulü Charles Babbage'a, uydurma kişilere verdi). Çözüm modelin
hafızasına güvenmemek: soru önce kartın içindeki Türkçe Vikipedi'de aranır, en iyi iki maddeden soruyla
örtüşen cümleler (toplam en çok 500 karakter) soruyla birlikte modele verilir, cevabın altında kaynak gösterilir.

- Kaynak: Wikimedia CirrusSearch dökümü `trwiki_content-20261220` (3 parça, 2,16 GB bz2), CC BY-SA.
- Dizin: SQLite FTS5, 687.363 madde (anlam ayrımı, liste, tablo ve yıl sayfaları çıkarıldı), maddenin
  giriş paragrafından en çok 2000 karakter, 512 MB. Laptopta 3 çekirdekle 161-203 sn'de kuruldu.
- Arama: BM25 (başlık 12, yönlendirme 6, gövde 1) + 2,5 × log(gelen bağlantı); önce tüm kelimeler,
  yetmezse herhangi biri. Türkçe için 5 harflik önek, birleşik fiillerde yardımcı fiil atılır (fethetti → feth).
- Ayar seçimi, 16 soruda "modele giden metinde cevap geçiyor mu" (laptopta, kartta değil):
  bağlantı ağırlığı 0,6/1,0: 10, 1,5: 11, 2,5 ve 3,5: 12, önce-tüm-kelimeler olmadan en çok 10.
  Metin sınırı 250 ve 350 karakter: 6, 500: 13, 700: 12. Cümle bölücü ve kök düzeltmeleriyle 13/16.

**O1'de sonuç (gemma-3-1b-it-Q4_0, `--swa-full`, aynı 10 soru, sıcaklık 0,5;
`scripts/kb_eval.py`, ham çıktı `results/kb-eval/`):**

| | Bilgi tabanı kapalı | Bilgi tabanı açık |
|---|---|---|
| Doğru cevap | 5/10 | 9/10 |
| Yanlışlar | ampul, gezegen ("Güneş"), fetih, Ay'a ilk insan, penisilin (son üçünde cevap vermedi) | gezegen: metinde Jüpiter vardı, model "Plüton" dedi |
| İstem (token / süre) | 12-60 / 0,9-3,6 sn | 165-211 / 10,2-13,2 sn |
| Arama süresi | - | 17-837 ms |
| Bellek | llama-server 1,66 GB | + bilgi tabanı sunucusu 28 MB |

İstem biçimi: maddeler önce, talimat ("Bu bilgiye dayanarak soruyu kendi cümlelerinle, kısaca cevapla")
sorudan hemen önce. İlk denemede her madde "Vikipedi, <başlık>:" diye başlıyordu ve model bu etiketi
cevabına kopyaladı; doğruluk o biçimde de 9/10'du. Fetih cevabı doğru ama madde girişini neredeyse
aynen aktarıyor.

Doğruluk 5'ten 9'a çıktı; bedeli ilk tokenden önce yaklaşık 10 sn. Arayüzde "Vikipedi" düğmesiyle açılıp
kapanıyor. "Selam" gibi sohbet cümlelerinde arama yapılmıyor, gecikme de eklenmiyor. Bilgi tabanının
yardım etmediği yerler: cevap maddenin girişinde değilse (telefonun mucidi Telefon maddesinin girişinde
yok; model bunu kendi bildi), arama yanlış maddeyi getirirse, ya da model doğru metni yanlış okursa.
