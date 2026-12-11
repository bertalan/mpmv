"""CMP.42, ING.14: the vendor-terms clause on the vendor-chosen AI provider and its art. 28 GDPR
annex, as pure versioned texts (no database)."""

import re

import pytest

from apps.compliance import ai_vendor_terms as avt

ALL = ("it", "en", "de", "fr", "es")

#: Unresolved placeholders (CMP.40) and the draft numbering counsel asked to replace. Every
#: pattern is case-insensitive, so "[nome piattaforma]", "[id]", "todo" and "art. x" are caught too.
PLACEHOLDERS = (
    r"(?i)\bArt\. X\b",
    r"(?i)\bArt\. \[",
    r"(?i)\bX\.\d",
    r"(?i)\[[nNxX]\]",
    r"(?i)\[Nome Piattaforma\]",
    r"(?i)\[ID\]",
    r"(?i)\bTODO\b",
    r"(?i)\bTBD\b",
    r"(?i)Allegato \[",
)


def _every_text() -> list[tuple[str, str, str]]:
    found = []
    for document in (avt.ARTICLE, avt.ANNEX):
        for language in ALL:
            found.append((document.key, language, document.names[language]))
            found.append((document.key, language, document.titles[language]))
            for point in document.points:
                found.append((point.key, language, point.headings[language]))
                found.append((point.key, language, point.texts[language]))
    return found


def test_the_stable_keys_and_the_version() -> None:
    assert avt.ARTICLE_KEY == "vendor_ai_provider"
    assert avt.LIABILITY_KEY == "vendor_ai_provider.liability"
    assert avt.ANNEX_KEY == "vendor_ai_provider.dpa_annex"
    assert avt.VERSION == "2026-11-30.2"
    assert avt.ARTICLE.key == avt.ARTICLE_KEY
    assert avt.ANNEX.key == avt.ANNEX_KEY


def test_the_texts_are_pinned_to_the_version() -> None:
    """A changed word in any language changes the digest: such a change needs a new VERSION and
    counsel's approval (CMP.24) before this pin is updated."""
    assert avt.text_digest() == (
        "sha256:a4164a09d93b251bcffdc89c393233afbd10663fd42e069d5c98fe4419065761"
    )


def test_italian_is_the_approved_and_prevailing_language() -> None:
    assert avt.LANGUAGES == ALL
    assert avt.APPROVED_LANGUAGE == "it"
    assert avt.WORDING_APPROVAL["approved_by"] == "counsel"
    assert avt.WORDING_APPROVAL["approved_on"] == "2026-11-30"
    assert avt.VERSION.startswith(avt.WORDING_APPROVAL["approved_on"])
    assert avt.WORDING_APPROVAL["approved_languages"] == ("it",)
    assert avt.WORDING_APPROVAL["translator_review_pending"] == ("en", "de", "fr", "es")


def test_the_event_extension_is_recorded_as_approved_in_italian_only() -> None:
    """Counsel approved the EVT.18 extension to event texts on 2026-11-30, Italian only."""
    (extension,) = avt.WORDING_APPROVAL["amendments"]
    assert extension["scope"] == "event_texts"
    assert extension["feature"] == "EVT.18"
    assert extension["approved_by"] == "counsel"
    assert extension["approved_on"] == "2026-11-30"
    assert extension["approved_languages"] == ("it",)
    assert extension["translator_review_pending"] == ("en", "de", "fr", "es")


def test_the_article_has_points_1_to_8_and_the_annex_points_1_to_12() -> None:
    assert [p.number for p in avt.ARTICLE.points] == list(range(1, 9))
    assert [p.number for p in avt.ANNEX.points] == list(range(1, 13))
    keys = [p.key for p in (*avt.ARTICLE.points, *avt.ANNEX.points)]
    assert len(keys) == len(set(keys))
    assert all(key.startswith(avt.ARTICLE_KEY + ".") for key in keys)
    assert all(p.key.startswith(avt.ANNEX_KEY + ".") for p in avt.ANNEX.points)


@pytest.mark.parametrize("language", ALL)
def test_every_point_has_a_heading_and_a_text_in_every_language(language: str) -> None:
    for document in (avt.ARTICLE, avt.ANNEX):
        assert document.names[language].strip()
        assert document.titles[language].strip()
        for point in document.points:
            assert point.headings[language].strip(), point.key
            assert point.texts[language].strip(), point.key


@pytest.mark.parametrize("language", ALL)
def test_the_lettered_sub_items_are_in_every_language(language: str) -> None:
    texts = {p.number: p.texts[language] for p in avt.ARTICLE.points}
    assert [m for m in re.findall(r"^([a-d])\) ", texts[2], re.M)] == ["a", "b", "c"]
    assert [m for m in re.findall(r"^([a-d])\) ", texts[4], re.M)] == ["a", "b", "c", "d"]
    annex = {p.number: p.texts[language] for p in avt.ANNEX.points}
    assert re.findall(r"^([a-c])\) ", annex[2], re.M) == ["a", "b", "c"]
    assert annex[7].count("\n- ") == 4
    assert annex[9].count("\n- ") == 2


@pytest.mark.parametrize(
    "sample", ["[x]", "[nome piattaforma]", "[id]", "art. x", "x.3", "todo", "tbd", "allegato [n]"]
)
def test_the_placeholder_patterns_ignore_case(sample: str) -> None:
    assert any(re.search(pattern, sample) for pattern in PLACEHOLDERS), sample


def test_no_text_carries_a_placeholder() -> None:
    for key, language, text in _every_text():
        for pattern in PLACEHOLDERS:
            assert not re.search(pattern, text), (key, language, pattern)


@pytest.mark.parametrize("language", ALL)
def test_the_rendered_texts_carry_no_placeholder(language: str) -> None:
    for rendered in (avt.render(avt.ARTICLE, language), avt.render(avt.ANNEX, language)):
        for pattern in PLACEHOLDERS:
            assert not re.search(pattern, rendered), (language, pattern)


def test_the_liability_point_is_reachable_by_its_own_key() -> None:
    liability = avt.point(avt.LIABILITY_KEY)
    assert liability.number == 7
    assert liability in avt.ARTICLE.points
    assert liability.texts["it"].startswith(
        "La Piattaforma non risponde dei trattamenti svolti dal fornitore scelto dal Venditore"
    )
    assert avt.point_text(avt.LIABILITY_KEY, "it").startswith("(n).7 Responsabilità. ")
    assert "(n).7" in avt.point_text(avt.LIABILITY_KEY, "en")
    with pytest.raises(KeyError):
        avt.point("vendor_ai_provider.nothing")


def test_a_language_without_a_text_gets_the_english_one() -> None:
    """As for the vendor contract (spec 11): without a text in the vendor's language the vendor
    is shown the English text; the Italian one still prevails."""
    assert avt.render(avt.ARTICLE, "pt") == avt.render(avt.ARTICLE, "en")
    assert avt.point_text(avt.LIABILITY_KEY, "pt") == avt.point_text(avt.LIABILITY_KEY, "en")


def test_the_numbering_is_final_clause_n_and_its_annex() -> None:
    """Counsel 2026-11-30: "Art. X" and "Allegato [n]" get the final numbering when inserted. The
    vendor clauses are lettered (d) to (m) (CMP.5), so this one is (n), and the annex is named
    after it."""
    assert avt.CLAUSE_LETTER == "n"
    assert avt.ARTICLE.names["it"] == "(n)"
    assert avt.ANNEX.names["it"] == "Allegato alla clausola (n)"
    assert avt.ANNEX.names["en"] == "Annex to clause (n)"
    assert avt.render(avt.ARTICLE, "it").startswith(
        "(n) Fornitore di intelligenza artificiale scelto dal Venditore\n\n(n).1 Funzione "
        "facoltativa. La Piattaforma può generare"
    )
    assert avt.render(avt.ANNEX, "it").startswith(
        'Allegato alla clausola (n). Accordo sul trattamento dei dati per la funzione "Fornitore '
        'di IA scelto dal Venditore"\n\n1. Parti e ruoli. '
    )


@pytest.mark.parametrize("language", ALL)
def test_point_2_c_names_the_annex_by_its_final_name(language: str) -> None:
    roles = avt.point("vendor_ai_provider.roles").texts[language]
    assert roles.rstrip().endswith(f"({avt.ANNEX.names[language]}).")


@pytest.mark.parametrize("language", ALL)
def test_the_cross_references_use_the_final_numbering(language: str) -> None:
    article = {p.number: p.texts[language] for p in avt.ARTICLE.points}
    annex = {p.number: p.texts[language] for p in avt.ANNEX.points}
    assert "(n).3" in article[7]
    assert "(n).4" in article[7]
    assert "(n).7" in article[8]
    assert "(n).3" in annex[2]
    assert "(n).3" in annex[3]
    assert "(n)" in annex[4]


def test_the_italian_text_is_the_approved_wording() -> None:
    article = {p.number: p.texts["it"] for p in avt.ARTICLE.points}
    annex = {p.number: p.texts["it"] for p in avt.ANNEX.points}
    assert article[3].startswith(
        "Al fornitore vengono inviati solo dati di prodotto del catalogo del Venditore (titolo, "
        "codice articolo, attributi e testo del fornitore del prodotto) e, per le traduzioni, i "
        "testi degli eventi del Venditore (titolo, descrizione, luogo, orari e contenuti della "
        "pagina dell'evento). Non vengono inviati dati dei clienti né dati degli ordini."
    )
    assert (
        "(ad esempio nomi di autori, designer o artigiani legittimamente inclusi nella scheda "
        "prodotto, o il nome e i contatti di chi organizza un evento)." in article[3]
    )
    assert article[8] == (
        "La funzione si attiva solo dopo che il Venditore, nell'area venditore, ha accettato "
        "questa clausola e, con un atto separato, ha approvato specificamente ai sensi degli artt. "
        "1341 e 1342 del codice civile la limitazione di responsabilità del punto (n).7. La "
        "Piattaforma conserva la versione accettata, la data e l'utente di ciascuno dei due atti."
    )
    assert annex[11] == (
        "Alla fine del trattamento la Piattaforma cancella la chiave di accesso e non conserva "
        "copie dei dati inviati al fornitore oltre quelle che restano nel catalogo del Venditore e "
        "nelle pagine degli eventi e nell'archivio delle versioni dei testi, conservato per la "
        "durata del contratto nell'ambito del servizio di gestione del catalogo."
    )
    assert "ai sensi dell'art. 28 del Regolamento (UE) 2016/679" in article[2]
    assert "artt. 44 e seguenti del Regolamento (UE) 2016/679" in article[4]
    assert "(Regolamento (UE) 2024/1689)" in article[6]
    assert "un preavviso di 30 giorni" in annex[8]


def test_the_translations_keep_the_legal_references() -> None:
    article = {lang: {p.number: p.texts[lang] for p in avt.ARTICLE.points} for lang in ALL}
    assert "Article 28 of Regulation (EU) 2016/679" in article["en"][2]
    assert "Articles 44 and following of Regulation (EU) 2016/679" in article["en"][4]
    assert "Articles 1341 and 1342 of the Italian Civil Code" in article["en"][8]
    assert "Art. 28 der Verordnung (EU) 2016/679" in article["de"][2]
    assert "Art. 44 ff. der Verordnung (EU) 2016/679" in article["de"][4]
    assert "Art. 1341 und 1342 des italienischen Zivilgesetzbuchs" in article["de"][8]
    assert "l'article 28 du règlement (UE) 2016/679" in article["fr"][2]
    assert "articles 44 et suivants du règlement (UE) 2016/679" in article["fr"][4]
    assert "articles 1341 et 1342 du Code civil italien" in article["fr"][8]
    assert "artículo 28 del Reglamento (UE) 2016/679" in article["es"][2]
    assert "artículos 44 y siguientes del Reglamento (UE) 2016/679" in article["es"][4]
    assert "artículos 1341 y 1342 del Código Civil italiano" in article["es"][8]
    for language in ALL:
        assert "2024/1689" in article[language][6]
        annex = {p.number: p.texts[language] for p in avt.ANNEX.points}
        assert "30" in annex[8]
        assert "33" in annex[10]


@pytest.mark.parametrize("language", ALL)
def test_the_parties_are_named_formally(language: str) -> None:
    vendor, platform = {
        "it": ("Venditore", "Piattaforma"),
        "en": ("Vendor", "Platform"),
        "de": ("Verkäufer", "Plattform"),
        "fr": ("Vendeur", "Plateforme"),
        "es": ("Vendedor", "Plataforma"),
    }[language]
    rendered = avt.render(avt.ARTICLE, language) + avt.render(avt.ANNEX, language)
    assert vendor in rendered
    assert platform in rendered


def test_the_italian_text_covers_the_vendor_event_translations() -> None:
    """Counsel 2026-11-30 (EVT.18): clause (n) and its annex extend to draft translations of the
    vendor's event texts; the platform's own provider stays for product texts only."""
    article = {p.number: p.texts["it"] for p in avt.ARTICLE.points}
    annex = {p.number: p.texts["it"] for p in avt.ANNEX.points}
    assert (
        "e bozze di traduzione dei testi degli eventi che il Venditore pubblica sulla Piattaforma"
        in article[1]
    )
    assert (
        "Se il Venditore non sceglie nulla, per i soli testi prodotto la Piattaforma usa il "
        "fornitore che ha scelto essa stessa, alle condizioni dell'informativa privacy della "
        "Piattaforma; per gli eventi la traduzione resta a carico del Venditore." in article[1]
    )
    assert "nei testi e negli attributi dei prodotti e nei testi degli eventi" in article[3]
    assert "o una bozza di traduzione di un proprio evento;" in annex[2]
    assert "e testi degli eventi del Venditore" in annex[3]
    assert "nelle pagine degli eventi" in annex[3]
    assert "restano nel catalogo del Venditore e nelle pagine degli eventi" in annex[4]
    assert "nel catalogo del Venditore e nelle pagine degli eventi e nell'archivio" in annex[11]
