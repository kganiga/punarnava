"""Importer for the Brown / Janapada / Wiktionary dictionaries (Babylon text format)."""
from punarnava import babylon
from punarnava.dictionary import Dictionary

SAMPLE_BROWN = """
#bookname=brown (te-en)

అమ్మ
 అమ్మ [Tel. cf. Aryan root 'Ma.'] n. Mother. తల్లి.<br>Madam.

అమ్మ
 అమ్మ 2. A second sense.

two words
 should be skipped (not a single Telugu word)

ABC
 Latin headword, skipped
"""

SAMPLE_JANAPADA = """#bookname=janapada (te-en)

అంకణము|aMkaNamu
—————————————————————————<br>తెలుగు పదం : అంకణము<br>దేవనాగరి : अंकणमु <br>—————————————————————————<br><br>n. The act of branding.
"""

SAMPLE_WIKT = """#bookname=wiktionary_telugu (te-te)

కుశలం|kushalaM|well
│♫ ఉచ్చారణము│<br>—————————————————————————<br>తెలుగు పదము   : కుశలం<br>—————————————————————————<br>│☘అర్థ వివరణ│<br>—————————————————————————<br> 1. క్షేమం<br>│☘పదాలు│<br>⚪పర్యాయపదాలు:<br>  • క్షేమము
"""


def test_parse_entries():
    entries = list(babylon.parse(SAMPLE_BROWN))
    assert entries[0][0] == ["అమ్మ"]
    assert len(entries) == 4


def test_brown_meaning_drops_repeated_headword():
    m = babylon.clean_meaning("brown", " అమ్మ [Tel.] n. Mother.<br>Madam.", "అమ్మ")
    assert m == "[Tel.] n. Mother. Madam."


def test_janapada_header_removed():
    (_, d), = babylon.parse(SAMPLE_JANAPADA)
    m = babylon.clean_meaning("janapada", d)
    assert m == "n. The act of branding."


def test_wiktionary_keeps_only_meaning_section():
    (_, d), = babylon.parse(SAMPLE_WIKT)
    assert babylon.clean_meaning("wiktionary", d) == "1. క్షేమం"


def test_convert_and_load(tmp_path, monkeypatch):
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "home"))
    base = tmp_path / "base"
    r = babylon.convert("brown", SAMPLE_BROWN, base / "brown.txt",
                        tmp_path / "home" / "dictionaries" / "brown.tsv")
    assert r == {"name": "brown", "headwords": 1, "meanings": 2}
    dic = Dictionary(base_dirs=(base,))
    info = dic.lookup("అమ్మ")
    assert "C.P. Brown (1903)" in info["sources"]
    assert [m["dict"] for m in info["meanings"]] == ["C.P. Brown (1903)"] * 2
    assert info["meanings"][0]["text"].startswith("[Tel.")
    # inflected form finds the stem's meaning
    assert dic.lookup("అమ్మకు")["meanings"]
    assert dic.strong("అమ్మ")


def test_wiktionary_is_not_a_strong_source(tmp_path, monkeypatch):
    monkeypatch.setenv("PUNARNAVA_HOME", str(tmp_path / "home"))
    base = tmp_path / "base"
    babylon.convert("wiktionary", SAMPLE_WIKT, base / "wiktionary.txt", tmp_path / "w.tsv")
    dic = Dictionary(base_dirs=(base,))
    assert dic.status("కుశలం") == "known"
    assert not dic.strong("కుశలం")
