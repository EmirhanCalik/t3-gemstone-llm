"""Ask the same factual questions with and without the Wikipedia knowledge base.

Runs from any machine that reaches the board:

    python scripts/kb_eval.py --server http://192.168.137.50:8080 --out results/kb-eval.jsonl

The prompt is built the same way as web/chat.html builds it. Each line of the output holds the
question, the expected answer, the mode (plain or kb), the articles found, the model's answer and
the server's timings. Whether an answer is right is judged by reading it; the expected answer is
there to make that quick.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request

SYSTEM = (
    "Sen T3 Gemstone LLM adlı yardımcı asistansın. T3 Gemstone O1 kartında internetsiz "
    "çalışıyorsun. Kullanıcının dilinde, tam cümlelerle ve doğrudan cevap ver."
)
QUESTIONS = [
    ("Ampulü kim icat etti?", "Thomas Edison (ve Joseph Swan)"),
    ("Güneş sistemindeki en büyük gezegen hangisi?", "Jüpiter"),
    ("Türkiye'nin en kalabalık şehri hangisi?", "İstanbul"),
    ("Suyun kaynama noktası kaç derecedir?", "100 °C (deniz seviyesinde)"),
    ("İstanbul'u kim fethetti?", "Fatih Sultan Mehmet, 1453"),
    ("Telefonu kim icat etti?", "Alexander Graham Bell"),
    ("Türkiye Cumhuriyeti hangi yıl kuruldu?", "1923"),
    ("Ay'a ilk ayak basan insan kimdir?", "Neil Armstrong"),
    ("Mona Lisa tablosunu kim yaptı?", "Leonardo da Vinci"),
    ("Penisilini kim keşfetti?", "Alexander Fleming"),
]


def grounded(question: str, hits: list[dict]) -> str:
    """Same wording as groundedQuestion() in web/chat.html."""
    facts = "\n\n".join(f"{h['title']}: {h['text']}" for h in hits)
    return (
        "Bilgi:\n" + facts + "\n\nBu bilgiye dayanarak soruyu kendi cümlelerinle, kısaca cevapla. "
        "Bilgide cevap yoksa bunu söyle.\nSoru: " + question
    )


def get_json(url: str, body: dict | None = None, timeout: float = 300) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=timeout) as r:
        return json.load(r)


def ask(server: str, content: str, max_tokens: int) -> dict:
    body = {
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
        "max_tokens": max_tokens,
        "temperature": 0.5,
        "top_k": 40,
        "top_p": 0.9,
        "min_p": 0.05,
        "repeat_penalty": 1.1,
        "cache_prompt": True,
    }
    return get_json(server.rstrip("/") + "/v1/chat/completions", body)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--server", required=True, help="llama-server, e.g. http://192.168.137.50:8080")
    p.add_argument("--kb", help="knowledge base (default: server host, port 8081)")
    p.add_argument("--out", required=True)
    p.add_argument("--max-tokens", type=int, default=120)
    p.add_argument("--modes", default="plain,kb")
    args = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    url = urllib.parse.urlparse(args.server)
    kb = args.kb or f"{url.scheme}://{url.hostname}:8081"
    model = get_json(args.server.rstrip("/") + "/v1/models")["data"][0]["id"].rsplit("/", 1)[-1]

    with open(args.out, "a", encoding="utf-8", newline="\n") as out:
        for mode in args.modes.split(","):
            for question, expected in QUESTIONS:
                hits, kb_ms, content = [], None, question
                if mode == "kb":
                    t = time.perf_counter()
                    q = urllib.parse.quote(question)
                    hits = get_json(f"{kb.rstrip('/')}/search?k=2&q={q}", timeout=30)["results"]
                    kb_ms = round((time.perf_counter() - t) * 1000)
                    if hits:
                        content = grounded(question, hits)
                j = ask(args.server, content, args.max_tokens)
                tm = j["timings"]
                row = {
                    "model": model,
                    "mode": mode,
                    "question": question,
                    "expected": expected,
                    "sources": [h["title"] for h in hits],
                    "answer": j["choices"][0]["message"]["content"].strip(),
                    "kb_ms": kb_ms,
                    "prompt_n": tm["prompt_n"],
                    "prompt_s": round(tm["prompt_ms"] / 1000, 2),
                    "gen_n": tm["predicted_n"],
                    "gen_tps": round(tm["predicted_per_second"], 2),
                }
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                print(
                    f"[{mode}] {question} -> {row['answer'][:140]!r} | {row['sources']} "
                    f"| prompt {row['prompt_n']} tok {row['prompt_s']} s, kb {kb_ms} ms",
                    flush=True,
                )
    return 0


if __name__ == "__main__":
    sys.exit(main())
