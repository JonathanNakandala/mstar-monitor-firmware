import pytest

from mstarfw.core.errors import FormatError
from mstarfw.formats import stringformats as sf

TRICKY = 'Say "hi"\\n\tTab, comma; ünï 日本\nline2 \x01\x1b[0m trailing '


def make() -> sf.Catalog:
    c = sf.Catalog([], source="en")
    c.set("1", "en", "Menu")
    c.set("1", "de", "Menü")
    c.set("1", "ja", None)
    c.set("2", "en", TRICKY)
    c.set("2", "de", "Zwei, \"2\"")
    c.set("2", "ja", "二")
    c.set("3", "en", "")
    c.set("3", "de", None)
    c.set("3", "ja", None)
    c.reference.update({"1": "Menu", "2": TRICKY, "3": ""})
    return c


def same(a: sf.Catalog, b: sf.Catalog, langs=None, blank_is_none=True):
    for k in a.keys:
        for lang in langs or a.languages:
            x, y = a.get(k, lang), b.get(k, lang)
            if blank_is_none:
                x, y = x or None, y or None
            assert x == y, (k, lang, x, y)


@pytest.mark.parametrize("fmt", ["csv", "tsv", "json"])
def test_table_formats_roundtrip(fmt):
    c = make()
    back = sf.loads(sf.dumps(c, fmt), fmt)
    assert back.keys == c.keys and back.languages == c.languages
    # CSV text with a bare \r would not survive spreadsheet tools; the tricky text has \n only
    same(c, back)


def test_json_keeps_explicit_empty_string():
    back = sf.from_json(sf.to_json(make()))
    assert back.get("3", "en") == "" and back.get("3", "de") is None


def test_po_roundtrip_one_file_per_language():
    c = make()
    cats = [sf.from_po(sf.to_po(c, lang)) for lang in c.languages]
    assert [x.languages for x in cats] == [["en"], ["de"], ["ja"]]
    merged = sf.merge(cats)
    same(c, merged)
    assert merged.reference["2"] == TRICKY


def test_po_text_is_gettext_shaped():
    t = sf.to_po(make(), "de")
    assert 'msgctxt "1"' in t and 'msgid "Menu"' in t and 'msgstr "Men\u00fc"' in t and '"Language: de\\n"' in t
    assert "\\x01" in t and "\\n" in t


def test_po_template_has_empty_msgstr_and_no_language():
    t = sf.to_po(make(), None, template=True)
    assert "Language:" not in t and 'msgstr "Men' not in t


def test_po_parser_multiline_fuzzy_and_errors():
    po = ('msgid ""\nmsgstr ""\n"Language: fr\\n"\n\n'
          'msgctxt "7"\nmsgid "A"\nmsgstr ""\n"Ligne "\n"deux\\x41"\n\n'
          '#, fuzzy\nmsgctxt "8"\nmsgid "B"\nmsgstr "x"\n')
    c = sf.from_po(po)
    assert c.get("7", "fr") == "Ligne deuxA" and c.get("8", "fr") is None and any("fuzzy" in w for w in c.warnings)
    with pytest.raises(FormatError):
        sf.from_po('msgctxt "1"\nmsgid "a"\nmsgstr "b"\n')  # no Language header
    with pytest.raises(FormatError):
        sf.from_po('msgid ""\nmsgstr "Language: fr\\n"\nnonsense\n')
    with pytest.raises(FormatError):
        sf.from_po('msgid ""\nmsgstr "Language: fr\\n"\n\nmsgid "a"\nmsgstr "\\q"\n')


@pytest.mark.parametrize("fmt", ["xliff", "xliff2"])
def test_xliff_roundtrip(fmt):
    c = make()
    c.set("2", "en", "Tab\tand\nnewline <&> \u65e5")  # XML 1.0 safe
    c.reference["2"] = c.get("2", "en")
    docs = [sf.dumps(c, fmt, lang) for lang in c.languages]
    assert all('version="' in d for d in docs)
    merged = sf.merge([sf.from_xliff(d) for d in docs])
    same(c, merged)


def test_xliff_skips_control_characters_with_a_warning_and_refuses_doctype():
    c = make()  # id 2 has \x01
    w: list[str] = []
    doc = sf.to_xliff(c, "de", "1.2", w)
    assert 'id="2"' not in doc and any("id 2" in x for x in w)
    with pytest.raises(FormatError):
        sf.from_xliff('<!DOCTYPE x [<!ENTITY a "b">]><xliff xmlns="urn:oasis:names:tc:xliff:document:1.2" version="1.2"/>')
    with pytest.raises(FormatError):
        sf.from_xliff("<a/>")


def test_csv_errors_and_sniff():
    with pytest.raises(FormatError):
        sf.from_csv("name,en\n1,x\n")
    with pytest.raises(FormatError):
        sf.from_csv("id,en,en\n1,a,b\n")
    assert sf.sniff("{}", "x") == "json" and sf.sniff("a\tb", "") == "tsv" and sf.sniff("", "a.po") == "po" and sf.sniff("<x/>", "") == "xliff"
    assert sf.from_csv("\ufeffid,en\n1,a\n").get("1", "en") == "a"


def test_merge_warns_on_conflict():
    a, b = sf.Catalog(["en"]), sf.Catalog(["en"])
    a.set("1", "en", "x")
    b.set("1", "en", "y")
    m = sf.merge([a, b])
    assert m.get("1", "en") == "y" and m.warnings
