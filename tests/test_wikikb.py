import bz2
import json
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing

import pytest

from o1evl import wikikb


def doc(title, opening, links=10, ns=0, redirects=(), templates=(), text=None):
    d = {
        "title": title,
        "namespace": ns,
        "opening_text": opening,
        "incoming_links": links,
        "redirect": [{"namespace": 0, "title": r} for r in redirects],
        "template": list(templates),
    }
    if text is not None:
        d["text"] = text
    return d


DOCS = [
    doc(
        "Ampul",
        "Ampul ya da akkor lamba, içindeki telin ısınarak ışık saçtığı elektrikli aydınlatma "
        "aracıdır. Joseph Swan 1878'de, Thomas Edison 1879'da uzun süre yanan ampulü geliştirdi.",
        links=900,
        redirects=["Ampül", "Akkor lamba"],
    ),
    doc(
        "Thomas Edison",
        "Thomas Alva Edison, Amerikalı mucit ve iş insanıdır. Fonograf ve uzun ömürlü ampul "
        "gibi pek çok buluşun sahibidir.",
        links=300,
    ),
    doc(
        "Jüpiter",
        "Jüpiter, Güneş'ten uzaklık sırasına göre beşinci ve Güneş Sistemi'nin en büyük "
        "gezegenidir. Bir gaz devidir.",
        links=3000,
    ),
    doc(
        "Güneş Sistemi",
        "Güneş Sistemi, Güneş ve onun çevresinde dolanan gezegenler, uydular ve küçük "
        "gök cisimlerinden oluşan sistemdir.",
        links=5000,
    ),
    doc(
        "İstanbul",
        "İstanbul, Türkiye'nin en kalabalık şehri ve ekonomik merkezidir. Boğaz'ın iki "
        "yakasına kurulmuştur.",
        links=9000,
    ),
    doc("Ankara", "Ankara, Türkiye'nin başkenti ve en kalabalık ikinci şehridir.", links=8000),
    doc(
        "Lamba, Bozdoğan",
        "Lamba, Aydın ilinin Bozdoğan ilçesine bağlı bir köydür. Köye ampul fabrikası "
        "hiç kurulmamıştır.",
        links=1,
    ),
    doc(
        "Ampul (anlam ayrımı)",
        "Ampul şu anlamlara gelebilir: aydınlatma aracı, bir şarkı, bir dergi.",
        templates=["Şablon:Anlam ayrımı"],
    ),
    doc("Kategori:Aydınlatma", "Aydınlatma ile ilgili sayfalar bu kategoride listelenir.", ns=14),
    doc("Kısa", "Çok kısa."),
    doc("Gövdeden", "", text="Bu maddenin giriş paragrafı yok, metni doğrudan gövdeden alınır."),
]


def write_dump(path, docs):
    with bz2.open(path, "wt", encoding="utf-8") as f:
        for i, d in enumerate(docs):
            f.write(json.dumps({"index": {"_id": str(i)}}) + "\n")
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
        f.write("{not json\n")
    return str(path)


@pytest.fixture(scope="module")
def kb(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("kb")
    first = write_dump(tmp / "a.json.bz2", DOCS[:6])
    second = write_dump(tmp / "b.json.bz2", DOCS[6:])
    out = str(tmp / "kb.db")
    assert wikikb.build([first, second], out, workers=1, log=lambda _: None) == 8
    return out


def titles(db_path, question, k=2):
    with closing(wikikb.open_readonly(db_path)) as db:
        return [h.title for h in wikikb.search(db, question, k=k)]


# ---------- text and entries ----------


def test_trim_keeps_short_text_and_collapses_spaces():
    assert wikikb.trim("  Kısa   metin.\n") == "Kısa metin."


def test_trim_cuts_at_a_late_sentence_end():
    text = "x " * 12 + "Bitti. " + "Uzun devam eden bir kuyruk cümlesi."
    assert wikikb.trim(text, 40) == "x " * 12 + "Bitti."


def test_trim_does_not_cut_at_a_numeral_dot():
    text = "Osmanlı padişahı II. Mehmed komutasındaki ordu şehri aldı ve uzun bir dönem başladı."
    assert wikikb.trim(text, 60) == "Osmanlı padişahı II. Mehmed komutasındaki ordu şehri aldı…"


def test_trim_falls_back_to_a_word_cut_with_ellipsis():
    out = wikikb.trim("kelime " * 30, 40)
    assert out.endswith("…") and len(out) <= 41 and "kelim…" not in out


def test_make_entry_keeps_title_aliases_body_links():
    e = wikikb.make_entry(DOCS[0])
    assert e is not None
    assert e.title == "Ampul" and e.links == 900
    assert e.aliases == "Ampül | Akkor lamba"
    assert e.body.startswith("Ampul ya da akkor lamba")


@pytest.mark.parametrize(
    "d",
    [
        DOCS[7],
        DOCS[8],
        DOCS[9],
        {"namespace": 0, "opening_text": "başlıksız " * 10},
        doc("1638", "IV. Murad, Osmanlı ordusuyla Bağdat'ı fethetti. Başka olaylar da oldu."),
        doc("Ötegezegenler listesi", "Bu bir ötegezegenler listesidir ve uzayıp gider."),
        doc("Gezegenlerin tablosu", "^ a b c İtalik harflerle yazılan adlar cüce gezegenlerdir."),
        doc("Dipnot", "^ a b c Bu sayfanın girişi bir dipnot kalıntısıyla başlıyor, bilgi yok."),
    ],
    ids=[
        "disambiguation",
        "category",
        "too-short",
        "no-title",
        "year",
        "list",
        "table",
        "footnote",
    ],
)
def test_make_entry_skips_pages_that_answer_nothing(d):
    assert wikikb.make_entry(d) is None


def test_make_entry_falls_back_to_body_text():
    e = wikikb.make_entry(DOCS[10])
    assert e is not None and e.body.startswith("Bu maddenin giriş paragrafı yok")


def test_fold_matches_the_index_folding():
    assert wikikb.fold("İstanbul Şişli Üsküdar") == "istanbul sisli uskudar"


PENICILLIN = (
    "Penisilinler küflerden elde edilen bir grup antibiyotiktir. "
    "Klinik kullanımdaki penisilinler fermantasyonla üretilir ve saflaştırılır. "
    "Çok sayıda doğal penisilin vardır ama ikisi kullanılır. "
    "Penisilini 1928'de Alexander Fleming keşfetti. "
    "Kitlesel üretimi İkinci Dünya Savaşı sırasında başladı."
)


def test_passage_keeps_the_definition_and_the_answering_sentence():
    terms = wikikb.query_terms("Penisilini kim keşfetti?")
    out = wikikb.passage(PENICILLIN, terms, 150)
    assert out.startswith("Penisilinler küflerden")
    assert "Alexander Fleming" in out and len(out) <= 150
    assert "fermantasyon" not in out


def test_passage_keeps_sentence_order():
    out = wikikb.passage(PENICILLIN, ["kitle", "flemi"], 200)
    assert out.index("küflerden") < out.index("Fleming") < out.index("Kitlesel")
    assert "fermantasyon" not in out


def test_sentences_do_not_split_after_numerals_and_initials():
    text = "Kuşatma 29. günde bitti ve II. Mehmed şehre girdi. A. Fleming başka biridir. Son."
    assert wikikb.sentences(text) == [
        "Kuşatma 29. günde bitti ve II. Mehmed şehre girdi.",
        "A. Fleming başka biridir.",
        "Son.",
    ]


def test_passage_returns_short_bodies_whole():
    assert (
        wikikb.passage("Kısa bir madde. İki cümle.", ["madde"], 100) == "Kısa bir madde. İki cümle."
    )


def test_iter_docs_skips_action_lines_and_broken_json():
    lines = ['{"index": {}}', '{"title": "A", "namespace": 0}', "{broken", "", '{"x": 1}']
    assert [d["title"] for d in wikikb.iter_docs(lines)] == ["A"]


# ---------- query ----------


def test_query_terms_drop_question_words_and_stem_suffixes():
    assert wikikb.query_terms("Ampulü kim icat etti?") == ["ampul", "icat"]
    assert wikikb.query_terms("İstanbul'un nüfusu kaç?") == ["istan", "nüfus"]


def test_query_terms_keep_numbers_and_drop_duplicates():
    assert wikikb.query_terms("1453 1453 yılında") == ["1453", "yılın"]


@pytest.mark.parametrize(
    ("word", "root"),
    [("fethetti", "feth"), ("keşfetti", "keşf"), ("keşfedildi", "keşf"), ("gezegeni", "gezeg")],
)
def test_stem_drops_the_helper_verb_of_compound_verbs(word, root):
    assert wikikb.stem(word) == root


def test_stem_keeps_short_words_ending_like_a_verb():
    assert wikikb.stem("etti") == "etti"


def test_small_talk_is_not_searched():
    assert wikikb.query_terms("Selam, nasılsın? Sen nesin?") == []


def test_two_letter_words_match_whole_words_only():
    assert wikikb.fts_terms(["ay", "ilk", "ayak"]) == ['"ay"', '"ilk"*', '"ayak"*']


@pytest.fixture(scope="module")
def roots_kb(tmp_path_factory):
    """Articles whose titles share their first five letters."""
    tmp = tmp_path_factory.mktemp("roots")
    dump = write_dump(
        tmp / "a.json.bz2",
        [
            doc("Bilgi", "Bilgi, öğrenme ve araştırma yoluyla elde edilen gerçektir.", links=9000),
            doc("Bilgisayar", "Bilgisayar, verileri işleyen elektronik makinedir.", links=10),
            doc("Elektron", "Elektron, eksi yüklü bir temel parçacıktır.", links=9000),
            doc("Elektrik", "Elektrik, yüklü parçacıkların hareketidir.", links=10),
        ],
    )
    out = str(tmp / "kb.db")
    assert wikikb.build([dump], out, workers=1, log=lambda _: None) == 4
    return out


@pytest.mark.parametrize(
    ("word", "root"),
    [
        ("bilgisayarı", "bilgisayar"),
        ("bilgiyi", "bilgi"),
        ("elektriği", "elektri"),  # k softens to ğ
        ("fethetti", "feth"),  # compound verbs keep their own rule
        ("kuruldu", "kurul"),  # no such title: the five-letter stem
    ],
)
def test_title_root_ends_where_a_title_ends(roots_kb, word, root):
    with closing(wikikb.open_readonly(roots_kb)) as db:
        assert wikikb.title_root(db, word) == root


@pytest.mark.parametrize(
    ("question", "expected"),
    [("Bilgisayarı kim buldu?", "Bilgisayar"), ("Elektriği kim buldu?", "Elektrik")],
)
def test_search_is_not_fooled_by_titles_sharing_five_letters(roots_kb, question, expected):
    assert titles(roots_kb, question)[0] == expected


def test_match_expression_is_none_without_content_words():
    assert wikikb.match_expression("Kim? Ne zaman?") is None
    assert wikikb.match_expression("ampul icat") == '"ampul"* OR "icat"*'
    assert wikikb.match_expression("ampul icat", "AND") == '"ampul"* AND "icat"*'


# ---------- build and search ----------


def test_build_skips_unusable_pages(kb):
    with closing(sqlite3.connect(kb)) as db:
        names = {r[0] for r in db.execute("SELECT title FROM pages")}
    assert "Ampul" in names and "Gövdeden" in names
    assert not names & {"Ampul (anlam ayrımı)", "Kategori:Aydınlatma", "Kısa"}


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Ampulü kim icat etti?", "Ampul"),
        ("Ampül nedir?", "Ampul"),
        ("Türkiye'nin başkenti neresi?", "Ankara"),
    ],
)
def test_search_puts_the_right_article_first(kb, question, expected):
    assert titles(kb, question)[0] == expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Güneş sistemindeki en büyük gezegen hangisi?", "Jüpiter"),
        # Ankara's text says "en kalabalık ikinci şehri"; word search cannot read "ikinci", so
        # it can rank first. Both go to the model, and İstanbul's text answers the question.
        ("Türkiye'nin en kalabalık şehri hangisi?", "İstanbul"),
    ],
)
def test_search_finds_the_answer_among_the_top_two(kb, question, expected):
    assert expected in titles(kb, question)


def test_search_ranks_the_famous_article_over_a_village(kb):
    found = titles(kb, "ampul", k=5)
    assert found.index("Ampul") < found.index("Lamba, Bozdoğan")


def test_search_respects_the_character_budget(kb):
    with closing(wikikb.open_readonly(kb)) as db:
        hits = wikikb.search(db, "Türkiye şehir", k=5, budget=150)
    assert hits and sum(len(h.text) for h in hits) <= 150


def test_search_without_content_words_returns_nothing(kb):
    assert titles(kb, "Kim?") == []


def test_hit_url_points_at_turkish_wikipedia():
    assert (
        wikikb.Hit("Güneş Sistemi", "").url
        == "https://tr.wikipedia.org/wiki/G%C3%BCne%C5%9F_Sistemi"
    )


def test_open_readonly_refuses_writes_and_missing_files(kb, tmp_path):
    with closing(wikikb.open_readonly(kb)) as db, pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM pages")
    with pytest.raises(FileNotFoundError):
        wikikb.open_readonly(str(tmp_path / "yok.db"))


# ---------- HTTP server ----------


@pytest.fixture(scope="module")
def server(kb):
    srv = wikikb.make_server(kb, "127.0.0.1", 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, dict(r.headers), json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), json.load(e)


def test_server_health(server):
    assert get(server + "/health")[0] == 200


def test_server_search_returns_hits_with_cors(server):
    status, headers, body = get(server + "/search?q=" + urllib.parse.quote("Ampulü kim icat etti?"))
    assert status == 200
    assert headers["Access-Control-Allow-Origin"] == "*"
    assert body["results"][0]["title"] == "Ampul"
    assert body["results"][0]["url"].startswith("https://tr.wikipedia.org/wiki/")
    assert body["ms"] >= 0
    assert body["terms"] == ["ampul", "icat"]


def test_server_reports_small_talk_as_not_searched(server):
    body = get(server + "/search?q=" + urllib.parse.quote("Selam, nasılsın?"))[2]
    assert body["results"] == [] and body["terms"] == []


@pytest.mark.parametrize(
    ("path", "status"),
    [("/search", 400), ("/search?q=%20", 400), ("/search?q=ampul&k=abc", 400), ("/nope", 404)],
)
def test_server_rejects_bad_requests(server, path, status):
    assert get(server + path)[0] == status


def test_server_clamps_k(server):
    assert len(get(server + "/search?q=T%C3%BCrkiye&k=99")[2]["results"]) <= 5


def test_make_server_fails_fast_without_a_database(tmp_path):
    with pytest.raises(FileNotFoundError):
        wikikb.make_server(str(tmp_path / "yok.db"), "127.0.0.1", 0)


# ---------- CLI ----------


def test_cli_search_prints_titles_and_links(kb, capsys):
    assert wikikb.main(["search", "--db", kb, "Türkiye'nin başkenti"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("[Ankara]") and "tr.wikipedia.org/wiki/Ankara" in out


def test_cli_build_reports_the_article_count(tmp_path, capsys):
    dump = write_dump(tmp_path / "d.json.bz2", DOCS[:2])
    out = str(tmp_path / "x.db")
    assert wikikb.main(["build", "--workers", "1", "--out", out, dump]) == 0
    assert "\n2 articles, " in capsys.readouterr().out
