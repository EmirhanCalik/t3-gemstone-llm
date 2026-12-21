"""Offline Wikipedia knowledge base for the chat.

A 1B model on the O1 gets facts wrong, so the chat can look the question up first and hand the
model the opening paragraph of the matching Wikipedia articles. This module builds that index
from a Wikimedia CirrusSearch dump, searches it, and serves the search over HTTP:

    python -m o1evl.wikikb build --out trwiki.db trwiki_content-*.json.bz2
    python -m o1evl.wikikb search --db trwiki.db "Ampulü kim icat etti?"
    python -m o1evl.wikikb serve --db trwiki.db --port 8081

Only the standard library is used, so the server runs on the board's stock Python.
"""

from __future__ import annotations

import argparse
import bz2
import json
import math
import re
import sqlite3
import sys
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from multiprocessing import Pool
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

MAX_CHARS = 2000  # stored per article; the search picks the sentences that fit the budget
MIN_CHARS = 40
BUDGET = 500  # characters sent to the model per question: the O1 reads ~16 prompt tokens/s
# Weight of log(incoming links) against BM25. On 16 Turkish fact questions over the full trwiki
# index, the text sent to the model held the answer for 11 at 1.5, 12 at 2.5 and 3.5, 12 at 5.0
# (but a different set) and fewer when searching without the AND pass first.
POPULARITY = 2.5
MAX_ALIASES = 20
WIKI_URL = "https://tr.wikipedia.org/wiki/"

# Question words and fillers that match half of Wikipedia and say nothing about the topic.
STOPWORDS = frozenset(
    """
    acaba ama ve veya ile ya da de da mi mı mu mü mid mıd ne neden nedir nelerdir nerede neresi
    nereye nasıl niçin niye kim kimdir kimin kime hangi hangisi hangisidir kaç kaçta kaçıncı ne
    zaman bir bu şu o bunlar şunlar onlar ben sen biz siz için gibi kadar çok en daha midir
    buldu bulan bulmuş bulundu
    mıdır mudur müdür var yok olan oldu olur olarak etti eder eden yaptı yapar bana bize lütfen
    anlat açıkla söyle hakkında bilgi ver verir misin musun the a an of is are was who what when
    where which how why
    selam merhaba merhabalar nasılsın nasılsınız naber nesin kimsin iyiyim teşekkür teşekkürler
    sağol sağ ol günaydın iyi akşamlar geceler hoşça kal görüşürüz tamam evet hayır peki
    """.split()
)


@dataclass(frozen=True)
class Entry:
    title: str
    aliases: str
    body: str
    links: int


@dataclass(frozen=True)
class Hit:
    title: str
    text: str

    @property
    def url(self) -> str:
        return WIKI_URL + quote(self.title.replace(" ", "_"))


def trim(text: str, max_chars: int = MAX_CHARS) -> str:
    """Cut text to max_chars, at a sentence end when one falls in the last 40 percent."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    whole = sentences(cut + " X")[:-1]  # the sentinel lets a sentence end right at the cut
    if whole and len(" ".join(whole)) >= max_chars * 0.6:
        return " ".join(whole)
    return cut.rsplit(" ", 1)[0] + "…"


LIST_TITLE = re.compile(r"(^\d+$)|(^MÖ \d+$)|( listesi$)|( listeleri$)|( tablosu$)", re.IGNORECASE)


def make_entry(doc: dict, max_chars: int = MAX_CHARS) -> Entry | None:
    """Turn one CirrusSearch document into an index entry, or None if it is not worth one."""
    if doc.get("namespace") != 0 or not doc.get("title"):
        return None
    if any("anlam ayrımı" in t.lower() for t in doc.get("template") or []):
        return None  # disambiguation pages list meanings, they answer nothing
    if LIST_TITLE.search(doc["title"]):
        return None  # lists, tables and year pages open with a caption, not a fact
    body = trim(doc.get("opening_text") or doc.get("text") or "", max_chars)
    if len(body) < MIN_CHARS or body.startswith("^"):
        return None
    redirects = [r.get("title", "") for r in doc.get("redirect") or [] if r.get("namespace") == 0]
    aliases = " | ".join(t for t in redirects[:MAX_ALIASES] if t)
    return Entry(doc["title"], aliases, body, int(doc.get("incoming_links") or 0))


def iter_docs(lines: Iterable[str]) -> Iterator[dict]:
    """Yield the documents of a CirrusSearch dump, skipping its bulk-index action lines."""
    for line in lines:
        if not line.startswith("{") or line.startswith('{"index"'):
            continue
        try:
            doc = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "title" in doc:
            yield doc


def entries_from_file(path: str, max_chars: int = MAX_CHARS) -> list[Entry]:
    opener = bz2.open if path.endswith(".bz2") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return [e for doc in iter_docs(f) if (e := make_entry(doc, max_chars))]


def _entries_worker(path: str) -> list[Entry]:
    return entries_from_file(path)


def build(paths: list[str], out: str, workers: int = 3, log=print) -> int:
    """Index the dump files into a new SQLite FTS5 database; return the number of articles."""
    Path(out).unlink(missing_ok=True)
    db = sqlite3.connect(out)
    db.execute(
        "CREATE VIRTUAL TABLE pages USING fts5("
        "title, aliases, body, boost UNINDEXED, tokenize='unicode61 remove_diacritics 2')"
    )
    total = 0
    with Pool(min(workers, len(paths)) or 1) as pool:
        for path, entries in zip(paths, pool.imap(_entries_worker, paths), strict=True):
            db.executemany(
                "INSERT INTO pages VALUES (?, ?, ?, ?)",
                ((e.title, e.aliases, e.body, round(math.log1p(e.links), 3)) for e in entries),
            )
            db.commit()
            total += len(entries)
            log(f"{Path(path).name}: {len(entries)} articles")
    db.execute("INSERT INTO pages(pages) VALUES ('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()
    return total


# Compound verbs (feth-etti, keşf-etti, icad-edildi): the root before them is the search word.
VERB_ENDINGS = ("ettiği", "edildi", "edilen", "etmiş", "etmek", "etti", "eden")


def stem(word: str) -> str:
    """Crude Turkish stem: keep the first five letters, where the root sits.

    Turkish adds suffixes (ampul-ü, kurul-du, gezegen-ler-in), so a prefix search on the front
    of the word finds the article without a real morphological analyser. For a compound verb
    the helper verb goes first, so "fethetti" searches "feth" and finds "İstanbul'un Fethi".
    """
    for end in VERB_ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[: len(word) - len(end)][:5]
    return word[:5]


# A vowel suffix softens the last consonant (elektrik, elektriği; mikroskop, mikroskobu).
SOFTENED = {"ğ": "k", "b": "p", "d": "t", "c": "ç"}


def title_root(db: sqlite3.Connection, word: str) -> str:
    """The longest front part of the word that is an article title, else its stem.

    Five letters are too few for some words: "penisilini" and "penis" share them. The titles
    tell where the root ends, so "penisilini" searches "penisilin".
    """
    if any(word.endswith(e) and len(word) - len(e) >= 3 for e in VERB_ENDINGS):
        return stem(word)

    def is_title(text: str) -> bool:
        rows = db.execute(
            "SELECT title FROM pages WHERE pages MATCH ? LIMIT 200", (f'title : ^"{text}"',)
        )
        return any(fold(t) == fold(text) for (t,) in rows)

    for n in range(len(word), 5, -1):
        front = word[:n]
        if is_title(front):
            return front
        hard = SOFTENED.get(front[-1])
        if hard and is_title(front[:-1] + hard):
            return front[:-1]  # the part both spellings share
    return stem(word)


def query_terms(question: str, root: Callable[[str], str] = stem) -> list[str]:
    # Lower-case the way SQLite's unicode61 tokenizer does (I -> i), but keep İ one letter.
    # The suffix after an apostrophe (Ay'a, Türkiye'nin) is grammar, not a search word.
    text = re.sub(r"['’]\w+", "", question.replace("İ", "i").lower())
    words = re.findall(r"\w+", text)
    terms = []
    for w in words:
        if w in STOPWORDS or len(w) < 2:
            continue
        t = root(w)
        if t not in terms:
            terms.append(t)
    return terms


def fts_terms(terms: list[str]) -> list[str]:
    """FTS5 terms: prefix search, except two-letter words (Ay, su) which must match whole."""
    return [f'"{t}"' if len(t) <= 2 else f'"{t}"*' for t in terms]


def match_expression(question: str, op: str = "OR") -> str | None:
    terms = fts_terms(query_terms(question))
    return f" {op} ".join(terms) if terms else None


def fold(text: str) -> str:
    """Lower-case and strip accents the way the index does (ü -> u, ş -> s, İ -> i)."""
    text = unicodedata.normalize("NFKD", text.replace("İ", "i").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


SENTENCE_END = re.compile(r"[.!?]\s+(?=[A-ZÇĞİÖŞÜ0-9\"'(])")
# A dot after these is not a sentence end: II. Mehmed, 29. gün, A. Fleming.
NOT_AN_END = re.compile(r"(?:^|\s)(?:[IVXLC]+|\d+|[A-ZÇĞİÖŞÜ])$")


def sentences(text: str) -> list[str]:
    out, start = [], 0
    for m in SENTENCE_END.finditer(text):
        if NOT_AN_END.search(text[start : m.start()]):
            continue
        out.append(text[start : m.start() + 1])
        start = m.end()
    out.append(text[start:])
    return [s for s in out if s]


def passage(body: str, terms: list[str], budget: int) -> str:
    """The opening sentence plus the sentences that share most words with the question.

    The answer is often a few sentences into the article (who discovered penicillin, when a
    country was founded), so taking only the first characters would cut it off.
    """
    parts = sentences(body)
    if len(parts) <= 1 or len(body) <= budget:
        return trim(body, budget)
    stems = [fold(t) for t in terms]

    def score(sentence: str) -> int:
        words = re.findall(r"\w+", fold(sentence))
        return sum(any(w.startswith(s) if len(s) > 2 else w == s for w in words) for s in stems)

    chosen = {0}
    used = len(parts[0])
    ranked = sorted(range(1, len(parts)), key=lambda i: (-score(parts[i]), i))
    for i in ranked:
        if score(parts[i]) == 0:
            break
        if used + 1 + len(parts[i]) <= budget:
            chosen.add(i)
            used += 1 + len(parts[i])
    return trim(" ".join(parts[i] for i in sorted(chosen)), budget)


def search(db: sqlite3.Connection, question: str, k: int = 2, budget: int = BUDGET) -> list[Hit]:
    """Best k articles for the question, cut to the sentences that fit budget characters.

    Ranking is BM25 with the title weighted over redirects over the body, plus how many pages
    link to the article, so 'Ampul' beats a village that happens to mention a lamp.
    """
    words = query_terms(question, lambda w: title_root(db, w))
    terms = fts_terms(words)
    if not terms:
        return []
    sql = (
        "SELECT title, body FROM pages WHERE pages MATCH ? "
        "ORDER BY bm25(pages, 12.0, 6.0, 1.0) - ? * boost LIMIT ?"
    )
    # Articles holding every word first; if there are too few, any word will do.
    w = POPULARITY
    rows = db.execute(sql, (" AND ".join(terms), w, k)).fetchall() if len(terms) > 1 else []
    if len(rows) < k:
        seen = {r[0] for r in rows}
        more = db.execute(sql, (" OR ".join(terms), w, k + len(rows))).fetchall()
        rows += [r for r in more if r[0] not in seen][: k - len(rows)]
    hits, left = [], budget
    for n, (title, body) in enumerate(rows):
        if left < MIN_CHARS:
            break
        # The best match gets the larger share; the rest goes to the others.
        share = left if n == len(rows) - 1 else max(MIN_CHARS, int(left * 0.6))
        text = passage(body, words, share)
        hits.append(Hit(title, text))
        left -= len(text)
    return hits


def open_readonly(path: str) -> sqlite3.Connection:
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    uri = "file:" + quote(Path(path).as_posix(), safe="/:") + "?mode=ro"
    return sqlite3.connect(uri, uri=True, check_same_thread=False)


def make_handler(db_path: str):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 (http.server API)
            url = urlparse(self.path)
            if url.path == "/health":
                return self._send(200, {"status": "ok"})
            if url.path != "/search":
                return self._send(404, {"error": "not found"})
            params = parse_qs(url.query)
            question = (params.get("q") or [""])[0].strip()
            if not question:
                return self._send(400, {"error": "q is required"})
            try:
                k = max(1, min(5, int((params.get("k") or ["2"])[0])))
            except ValueError:
                return self._send(400, {"error": "k must be a number"})
            t0 = time.perf_counter()
            with closing(open_readonly(db_path)) as db:
                hits = search(db, question, k=k)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            results = [{"title": h.title, "text": h.text, "url": h.url} for h in hits]
            # terms: the words searched for; empty means small talk, nothing was looked up.
            terms = query_terms(question)
            return self._send(200, {"results": results, "terms": terms, "ms": ms})

        def log_message(self, format: str, *args) -> None:  # keep the board's console quiet
            pass

    return Handler


def make_server(db_path: str, host: str = "0.0.0.0", port: int = 8081) -> ThreadingHTTPServer:
    open_readonly(db_path).close()  # fail now, not on the first request
    return ThreadingHTTPServer((host, port), make_handler(db_path))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="python -m o1evl.wikikb", description="Offline Wikipedia knowledge base for the chat."
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="index CirrusSearch dump files")
    b.add_argument("--out", required=True)
    b.add_argument("--workers", type=int, default=3)
    b.add_argument("dumps", nargs="+")
    s = sub.add_parser("search", help="search from the command line")
    s.add_argument("--db", required=True)
    s.add_argument("-k", type=int, default=2)
    s.add_argument("question")
    v = sub.add_parser("serve", help="serve /search over HTTP")
    v.add_argument("--db", required=True)
    v.add_argument("--host", default="0.0.0.0")
    v.add_argument("--port", type=int, default=8081)
    args = p.parse_args(argv)

    if args.cmd == "build":
        t0 = time.time()
        n = build(args.dumps, args.out, workers=args.workers)
        size = Path(args.out).stat().st_size / 1e6
        print(f"{n} articles, {size:.0f} MB, {time.time() - t0:.0f} s")
    elif args.cmd == "search":
        with closing(open_readonly(args.db)) as db:
            for h in search(db, args.question, k=args.k):
                print(f"[{h.title}] {h.text}\n  {h.url}")
    else:
        server = make_server(args.db, args.host, args.port)
        print(f"knowledge base on http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
