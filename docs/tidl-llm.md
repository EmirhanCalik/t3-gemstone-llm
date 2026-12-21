# TIDL LLM çalıştırabilir mi? / Can TIDL run an LLM?

Tarih: 2026-12-21. Kaynak: `TexasInstruments/edgeai-tidl-tools` `master` dalı, `docs/operators.md`,
`docs/model_compilation.md`, `docs/vision_transformers.md` (ONNX 1.14, ONNX Runtime 1.23), ve
J722S/AM67A TIDL sürüm notları 11.02.

## Sonuç

Hayır, pratikte değil. TIDL (C7x + MMA) görüntü modelleri ve görüntü transformer'ları (DeiT, Swin,
DETR) için. Belgelerde LLM, GPT, decoder ya da KV cache geçmiyor. Otoregresif bir dil modelinin
ihtiyaç duyduğu parçalar ya desteklenmiyor ya da kısıtlı:

| İhtiyaç | TIDL belgesindeki kısıt |
|---|---|
| KV cache (geçmiş anahtar/değer) | `Attention`: "past_key, past_value and nonpad_kv_seqlen is not supported" |
| Nedensel (causal) maske | `Attention`: "Causal attention is not supported" |
| Token gömme tablosu (embedding lookup) | `Gather`: "Data cannot be a constant. Only indices can be constant." Sabit gömme tablosu + değişken token kimliği tam tersi durum. |
| Büyüyen dizi uzunluğu | Dinamik şekil yalnızca NonZero, GatherND, Transpose, Shape, Size için (11_02_16_00). |
| Kayan nokta | `tensor_bits`: 8 veya 16. "32-bit is floating point and not supported for target execution". |
| RMSNorm | Ayrı katman yok; LayerNorm yalnızca genişlik ekseninde. |

Desteklenmeyen işlemler Cortex-A53'e geri düşüyor ("any unsupported operator will execute on
cortex-A Core"); bu da hızlandırıcı ile işlemci arasında her token'da veri taşıma demek. Üstüne
modeller O1'de derlenemiyor, x86 makinede `edgeai-tidl-tools` ile derlenip karta taşınması gerekiyor.

Teorik yol: sabit uzunluklu, KV cache'siz, gömmesi dışarıda hesaplanan, int16 nicemlenmiş küçük bir
decoder. Her token'da bütün diziyi baştan hesaplar ve nicemleme doğruluğu belirsiz. Denenmedi; bu
projenin kapsamı dışında.

**Karar:** görüntü modeli (YOLOX) hızlandırıcıda, LLM işlemcide (llama.cpp, 4x Cortex-A53).

## Summary (EN)

No, not in practice. TIDL targets vision CNNs and vision transformers. Its operator table rules out
the pieces an autoregressive decoder needs: `Attention` has no `past_key`/`past_value` and no causal
mode, `Gather` cannot index a constant embedding table, dynamic shapes cover only five operators,
and target execution is int8/int16 only. Unsupported operators fall back to the Cortex-A53, and the
AM67A cannot compile models on-board. Decision: vision on the accelerator, the LLM on the CPU with
llama.cpp.
