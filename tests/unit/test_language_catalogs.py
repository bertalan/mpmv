"""I18N.7 slice 2: German, French and Spanish cover the same scope as Italian, fully translated."""

import ast
import fnmatch
import importlib.util
import re
import sys
from pathlib import Path

import polib
import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("i18n_catalog", ROOT / "tools" / "i18n_catalog.py")
assert _spec is not None
assert _spec.loader is not None
catalog = importlib.util.module_from_spec(_spec)
sys.modules["i18n_catalog"] = catalog
_spec.loader.exec_module(catalog)

LANGS = ("it", "de", "fr", "es")
TOKEN = re.compile(r"%\([^)]+\)[sdif]|\{[^}]*\}|%[sd]")


def _po(lang: str) -> polib.POFile:
    return polib.pofile(str(ROOT / "locale" / lang / "LC_MESSAGES" / "django.po"))


@pytest.mark.parametrize("lang", list(LANGS))
def test_every_language_has_the_full_scope(lang: str) -> None:
    assert {(e.msgid, e.msgctxt) for e in _po(lang)} == set(catalog.collect())


@pytest.mark.parametrize("lang", list(LANGS))
def test_no_entry_is_untranslated(lang: str) -> None:
    assert catalog._missing(_po(lang)) == []


@pytest.mark.parametrize("lang", ["de", "fr", "es"])
def test_translations_keep_placeholders_and_edge_whitespace(lang: str) -> None:
    for entry in _po(lang):
        pairs = [(entry.msgid, entry.msgstr)]
        if entry.msgid_plural:
            pairs = [
                (entry.msgid, entry.msgstr_plural[0]),
                (entry.msgid_plural, entry.msgstr_plural[1]),
            ]
        for source, text in pairs:
            assert sorted(TOKEN.findall(text)) == sorted(TOKEN.findall(source)), source
            assert source[:1].isspace() == text[:1].isspace(), source
            assert source[-1:].isspace() == text[-1:].isspace(), source


def test_the_language_switch_notice_is_translated() -> None:
    notice = "This content is not available in this language."
    for lang in ("de", "fr", "es"):
        entries = {e.msgid: e.msgstr for e in _po(lang)}
        if notice in entries:
            assert entries[notice]
            assert entries[notice] != notice


# Mails to the vendor (formal register). `vendor_order_cancelled` and the other `vendor_*` order
# mails are named after the vendor's action and go to the customer, so they are not listed.
VENDOR_FACING_EMAILS = (
    "/vendor_package_cancelled/",
    "/vendor_amendment_applied/",
    "/vendor_order_cancelled_notice/",
    "/vendor_new_order/",
    "/_invoice_notice",
)


def _vendor_facing(path: str) -> bool:
    return any(marker in path for marker in VENDOR_FACING_EMAILS)


# I18N.13: customer emails address the customer informally (du / tu / tu); staff and vendor
# strings stay formal. The formal forms below must not appear in the order email entries.
FORMAL = {
    "de": re.compile(r"\b(Sie|Ihr\w*|Ihnen)\b"),
    "fr": re.compile(r"\b(vous|votre|vos|Vous|Votre|Vos)\b"),
    "es": re.compile(r"\b([Uu]sted(es)?)\b"),
}


@pytest.mark.parametrize("lang", ["de", "fr", "es"])
def test_customer_order_emails_use_the_informal_register(lang: str) -> None:
    for entry in _po(lang):
        # Vendor-facing mails stay formal.
        if not any(
            p.startswith("apps/orders/templates/email/") and not _vendor_facing(p)
            for p, _l in entry.occurrences
        ):
            continue
        text = " ".join([entry.msgstr, *entry.msgstr_plural.values()])
        assert not FORMAL[lang].search(text), entry.msgid


@pytest.mark.parametrize("lang", ["de", "fr", "es"])
def test_vendor_order_emails_use_the_formal_register(lang: str) -> None:
    informal = {
        "de": re.compile(r"\b(du|dein\w*|dir|dich)\b", re.IGNORECASE),
        "fr": re.compile(r"\b(tu|ton|ta|tes|toi)\b", re.IGNORECASE),
        "es": re.compile(r"\b(tú|tu|tus|ti|contigo)\b", re.IGNORECASE),
    }[lang]
    for entry in _po(lang):
        paths = [p for p, _l in entry.occurrences if "/email/orders/" in p]
        # A string shared with a customer mail follows the customer register.
        if not paths or not all(_vendor_facing(p) for p in paths):
            continue
        text = " ".join([entry.msgstr, *entry.msgstr_plural.values()])
        assert not informal.search(text), entry.msgid


# I18N.13 follow-up: the customer privacy page (`privacy_account`) is informal, like every
# customer page; the second-factor screens (`accounts/mfa/`, shared by customers, vendors and
# staff) are formal. A string shared with another page keeps one register, so the customer page
# uses its own gettext context where it shares a msgid with a vendor page ("Your data").
PRIVACY_PAGES = ("compliance/privacy_account.html",)
MFA_PAGES = "accounts/mfa/"

INFORMAL = {
    "it": re.compile(
        r"\b(tu|tuo|tua|tuoi|tue|ti|hai|riesci|scegli|scansiona|inserisci|guarda)\b",
        re.IGNORECASE,
    ),
    "de": re.compile(
        r"\b(du|dein\w*|dir|dich|gib|wähle|scanne|sieh|bewahre|verwende)\b", re.IGNORECASE
    ),
    "fr": re.compile(r"\b(tu|ton|ta|tes|toi|te)\b", re.IGNORECASE),
    "es": re.compile(
        r"\b(tú|tu|tus|ti|contigo|tienes|puedes|elige|escanea|introduce|guárdalos)\b",
        re.IGNORECASE,
    ),
}


def _texts(entry: polib.POEntry) -> str:
    return " ".join([entry.msgstr, *entry.msgstr_plural.values()])


def _only_in(entry: polib.POEntry, marker: str) -> bool:
    paths = [p for p, _l in entry.occurrences]
    return bool(paths) and all(marker in p for p in paths)


def _any_in(entry: polib.POEntry, markers: tuple[str, ...]) -> bool:
    return any(m in p for p, _l in entry.occurrences for m in markers)


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_customer_privacy_page_uses_the_informal_register(lang: str) -> None:
    entries = [e for e in _po(lang) if _any_in(e, PRIVACY_PAGES)]
    assert {e.msgid for e in entries} >= {"Your data", "Erase your account"}
    for entry in entries:
        assert entry.msgstr, entry.msgid
        if lang in FORMAL:
            assert not FORMAL[lang].search(_texts(entry)), entry.msgid


@pytest.mark.parametrize(
    ("lang", "expected"),
    [("it", "I tuoi dati"), ("de", "Deine Daten"), ("fr", "Tes données"), ("es", "Tus datos")],
)
def test_your_data_has_a_customer_context_and_the_vendor_page_stays_formal(
    lang: str, expected: str
) -> None:
    entries = [e for e in _po(lang) if e.msgid == "Your data"]
    by_ctx = {e.msgctxt: e for e in entries}
    customer = [e for c, e in by_ctx.items() if c and _any_in(e, PRIVACY_PAGES)]
    assert len(customer) == 1
    assert customer[0].msgstr == expected
    vendor = by_ctx[None]
    assert not _any_in(vendor, PRIVACY_PAGES)
    assert _any_in(vendor, ("manager/shop/termination.html",))
    assert vendor.msgstr != expected


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_second_factor_pages_use_the_formal_register(lang: str) -> None:
    for entry in _po(lang):
        if not _only_in(entry, MFA_PAGES):
            continue
        assert not INFORMAL[lang].search(_texts(entry)), (entry.msgid, _texts(entry))


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        ("it", "Verifichi la Sua identità"),
        ("es", "Verifique su identidad"),
        ("fr", "Vérifiez votre identité"),
    ],
)
def test_the_second_factor_verify_title_is_formal(lang: str, expected: str) -> None:
    entries = {e.msgid: e.msgstr for e in _po(lang)}
    assert entries["Verify it is you"] == expected


# I18N.13 follow-up: the vendor application flow (VEN.22) is in the catalogs, in the formal
# register (a prospective vendor is addressed with Lei / Sie / vous / usted).
APPLY_MARKERS = (
    "apps/vendors/templates/vendors/apply/",
    "apps/vendors/templates/email/vendors/application_",
    "apps/vendors/forms.py",
)


def _apply_entries(lang: str) -> list[polib.POEntry]:
    return [e for e in _po(lang) if _any_in(e, APPLY_MARKERS)]


def test_the_vendor_application_flow_is_in_scope() -> None:
    found = catalog.collect()
    places = {p for _k, (_pl, ps) in found.items() for p in ps}
    for page in ("form", "confirm", "confirmed", "cancel", "cancelled", "invalid", "sent"):
        assert f"apps/vendors/templates/vendors/apply/{page}.html" in places, page
    for mail in ("application_confirm", "application_exists", "application_reminder"):
        assert any(f"email/vendors/{mail}/" in p for p in places), mail
    assert "apps/vendors/forms.py" in places
    assert ("Send my application", None) in found


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_the_vendor_application_flow_is_translated_and_formal(lang: str) -> None:
    entries = _apply_entries(lang)
    assert len(entries) >= 30
    for entry in entries:
        assert _texts(entry).strip(), entry.msgid
        assert not INFORMAL[lang].search(_texts(entry)), (entry.msgid, _texts(entry))
    by_id = {e.msgid: e.msgstr for e in entries}
    assert by_id["Send my application"] != "Send my application"


# I18N.13 register follow-up: the Manager (vendor and staff screens) and the vendor mails are
# formal. The check has two parts. Informal pronouns and verb forms are refused anywhere. An
# informal imperative ("Annulla", "Scegli", "Wähle", "Choisis", "Elige") is refused at the start of
# a sentence, but not in a short label: a button or link name of at most twelve words with no
# sentence punctuation may be an infinitive or imperative (translations.md, Tone).
FORMAL_SCOPE = (
    "apps/manager/templates/",
    "apps/vendors/templates/",
    "apps/accounts/templates/accounts/mfa/",
    # I18N.13 register sweep, first slice: the Python sources whose strings only vendors and
    # staff read (Manager forms and messages, CMS editor blocks and help, the staff admin pages).
    "apps/manager/",
    "apps/catalog/fields.py",
    "apps/catalog/taxonomy.py",
    "apps/catalog/taxonomy_admin.py",
    "apps/cms/blocks.py",
    "apps/cms/choosers.py",
    "apps/cms/models.py",
    "apps/cms/slugs.py",
    "apps/events/admin_views.py",
    "apps/themes/admin_views.py",
    "apps/seo/templates/seo/admin/",
    "apps/accounts/templates/accounts/admin/",
    "apps/accounts/mfa_views.py",
    # Left for the next slices (the Italian help texts there still use "tu"): the model help texts
    # in apps/{vendors,catalog,core,events,shipping,compliance,tax}/models.py and
    # apps/vendors/admin.py. Left out on purpose: apps/orders/amendments.py and
    # apps/orders/amendment_engine.py (their messages also reach the customer who answers an
    # offer) and the invoice notice mail (counsel's approved CMP.24 wording, Italian included).
)
SHARED_WITH_CUSTOMER = ("compliance/privacy_account.html",)

INFORMAL_VERBS = {
    "it": (
        r"tu|tuo|tua|tuoi|tue|ti|hai"
        r"|sei(?!\s+(?:cifre|secondi|mesi|giorni|ore|slide|volte))"
        r"|puoi|potrai|vuoi|devi|riesci|ricordati|assicurati|te"
    ),
    "de": r"du|dein\w*|dir|dich|kannst|musst|willst|hast|bist|euch|euer\w*",
    "fr": r"tu|ton|ta|tes|toi|te|peux|veux|dois|[nlms]['\u2019](?:as|es)|t['\u2019](?:as|es|a|en)",
    "es": r"tú|tu|tus|ti|contigo|tienes|puedes|quieres|debes|eres",
}
IMPERATIVES = {
    "it": (
        "annulla traduci scegli inserisci clicca vai scansiona guarda seleziona compila carica usa "
        "controlla verifica aggiungi salva conferma rimuovi elimina modifica crea invia apri "
        "scrivi digita premi torna leggi ricorda attendi prova imposta indica descrivi cerca "
        "scarica collega configura registra chiedi usa trascina trova lascia lascialo lasciala "
        "spunta spuntala tieni mantieni dai riprova correggi contatta ritira spiega cambia"
    ),
    "de": (
        "gib wähle scanne sieh bewahre verwende klicke gehe füge speichere lösche bestätige prüfe "
        "trage lade nutze öffne schreibe melde lege stelle achte beachte wechsle kopiere suche "
        "setze bearbeite starte aktiviere übersetze fordere gebe lies halte drücke nimm lass "
        "hake ändere versuche"
    ),
    "fr": (
        "ajoute choisis clique saisis vérifie enregistre supprime confirme ouvre écris scanne "
        "utilise garde conserve contrôle télécharge regarde sélectionne remplis crée envoie "
        "modifie retourne reviens annule traduis va lis appuie renseigne indique"
    ),
    "es": (
        "elige escanea introduce guárdalos haz pulsa selecciona añade guarda elimina confirma "
        "abre escribe revisa usa comprueba descarga vuelve cancela traduce crea envía ve busca "
        "rellena completa sube pide recuerda asegúrate indica configura conecta registra cambia "
        "modifica deja dejalo déjalo corrige corrígelo inténtalo intenta"
    ),
}
SENTENCE_START = r"(?:^|[.:;!?]\s+|\(\s*)"
INFORMAL_PRONOUN = {
    lang: re.compile(rf"\b({words})\b", re.IGNORECASE) for lang, words in INFORMAL_VERBS.items()
}
# Italian tu verb forms in the middle of a sentence ("Se non ne aggiungi", "Se la lasci vuota").
# Only forms that differ from the formal and the third-person ones are listed: "clicca" or "usa"
# would also match "il visitatore clicca", and "carichi" or "salvi" are also the formal
# subjunctive ("oppure ne carichi uno nuovo"). The one exception is the purpose clause
# "Per rivedere una proposta usa ...", where the verb is an unmistakable command. "lasci" counts
# only after "se" ("Se la lasci vuota"): "La lasci vuota se non serve" is the formal imperative.
# A sentence-initial word is not matched here (it is handled by the imperative check).
MID_SENTENCE_TU = {
    "it": re.compile(
        r"(?<=\w[ ,])(?:aggiungi|assegni|scegli|inserisci|mantieni)\b"
        r"|\bse\s+(?:(?:lo|la|li|le|ne)\s+)?lasci\b"
        r"|\bper\s+\w+re\b[^.;:]{0,40}\s(?:usa|clicca|controlla|imposta)\b"
        # Enclitic tu imperatives ("Attivalo", "Iniziane"): the formal form is "Lo attivi".
        r"|\b(?:attiva|inizia(?!le\b)|aggiungi|invia|modifica|salva|spunta|seleziona|scrivi|applica|scarta"
        r"|annulla|nascondi|revoca|offri|rileva|unisci|indica|usa|controlla|imposta|carica|apri"
        r"|chiudi|elimina|scegli)(?:lo|la|li|le|ne|ci|mi)\b"
        # Mid-sentence tu forms that are not also the formal subjunctive or the third person.
        r"|\b(?:stai|puoi|vuoi|devi|hai|fai)\b"
        # "scrivi", "unisci" and "indica" count only after the first word: a sentence-initial
        # one is handled by the imperative check (and a short label may be an imperative).
        r"|(?:(?<=\w )|(?<=[,:;] ))(?:scrivi|unisci|indica|contatta|riprova|correggi)\b"
        r"|\bpiacerti\b"
        # Infinitive + "ti" ("Dove trovarti", "per contattarti"): the formal form ends in "-La".
        r"|\b(?:trovarti|contattarti|scriverti|aiutarti|avvisarti|vederti|chiamarti)\b"
        r"|\bnon\s+(?:scrivere|usare|inserire|caricare|cliccare|modificare)\b",
        re.IGNORECASE,
    ),
}


def _informal(lang: str, text: str) -> bool:
    mid = MID_SENTENCE_TU.get(lang)
    return bool(
        INFORMAL_PRONOUN[lang].search(text)
        or (mid and mid.search(text))
        or (not _is_label(text) and INFORMAL_IMPERATIVE[lang].search(text))
    )


def _imperative_alternative(word: str) -> str:
    # "Modifica minore" / "Modifica sostanziale" are noun phrases (a minor / substantive change),
    # not commands: the exemption belongs to this one word, not to every imperative.
    if word == "modifica":
        return r"modifica(?!\s+(?:minore|sostanziale)\b)"
    # Help texts that say what a field does ("Indica a los buscadores de qué empresa se trata"):
    # third person indicative, spelled like the informal command. Only these two subjects are
    # exempt, so "Indica el motivo." (a command) is still flagged.
    if word == "indica":
        return r"indica(?!\s+a\s+los\s+(?:revisores|buscadores)\b)"
    return word


INFORMAL_IMPERATIVE = {
    lang: re.compile(
        SENTENCE_START + "(" + "|".join(_imperative_alternative(w) for w in words.split()) + r")\b",
        re.IGNORECASE,
    )
    for lang, words in IMPERATIVES.items()
}


def _is_label(text: str) -> bool:
    return len(text.split()) <= 12 and not re.search(r"[.:;!?]", text)


def _formal_scope_entries(lang: str) -> list[polib.POEntry]:
    """Entries used only on formal pages (a string shared with a customer page is skipped)."""
    result = []
    for entry in _po(lang):
        paths = [p for p, _l in entry.occurrences]
        if not paths or not all(any(p.startswith(s) for s in FORMAL_SCOPE) for p in paths):
            continue
        if any(m in p for p in paths for m in SHARED_WITH_CUSTOMER):
            continue
        result.append(entry)
    return result


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_formal_pages_have_no_informal_pronoun_or_sentence_imperative(lang: str) -> None:
    entries = _formal_scope_entries(lang)
    assert len(entries) > 100
    bad = []
    for entry in entries:
        for text in [entry.msgstr, *entry.msgstr_plural.values()]:
            if _informal(lang, text):
                bad.append((entry.msgid, text))
    assert bad == []


@pytest.mark.parametrize(
    ("lang", "text", "flagged"),
    [
        ("it", "Salva prima le modifiche: viene inviata l'ultima bozza.", True),
        ("it", "Inserisca il numero. Scegli un corriere.", True),
        ("it", "Annulla", False),
        ("it", "Il Suo ruolo non può confermare questa modifica.", False),
        ("it", "Il tuo ruolo", True),
        ("de", "Wähle eine Datei, die du hochladen willst.", True),
        ("de", "Wählen Sie eine Datei.", False),
        ("fr", "Choisis un fichier. Puis enregistre.", True),
        ("fr", "Choisissez un fichier.", False),
        ("fr", "Si t'as oublié le code", True),
        ("fr", "T'es sûr ?", True),
        ("fr", "Si t\u2019as oublié le code", True),
        ("fr", "Vous avez oublié le code, c'est tout.", False),
        ("it", "Obbligatorio quando assegni un ruolo a te stesso", True),
        ("it", "Se non ne aggiungi, la pagina resta vuota.", True),
        ("it", "Per rivedere una proposta usa le azioni di approvazione.", True),
        ("it", "Mantieni la regola già salvata: %(rule)s", True),
        ("it", "Se non ne aggiunge, la pagina resta vuota.", False),
        ("it", "Se la lasci vuota, la scheda usa il testo breve.", True),
        ("it", "Se la lascia vuota, la scheda usa il testo breve.", False),
        ("it", "Le parole su cui clicca il visitatore.", False),
        ("it", "Scelga un file oppure ne carichi uno nuovo, poi salvi.", False),
        ("it", "Lasci vuoto il campo.", False),
        ("it", "Una riga breve. La lasci vuota se non serve.", False),
        ("it", "Obbligatorio quando assegna un ruolo a se stesso", False),
        ("es", "Elige un archivo. Luego guarda.", True),
        ("es", "Elija un archivo.", False),
        ("it", "Modifica minore", False),
        ("it", "Modifica sostanziale: richiede il consenso. Modifica il testo.", True),
        ("es", "Indica el motivo.", True),
        ("es", "Indique el motivo.", False),
        ("es", "Indica a los buscadores de qué empresa se trata.", False),
        ("es", "Indica a tu cliente el motivo.", True),
        ("fr", "Indique le motif de l'annulation.", True),
        ("fr", "Indiquez le motif de l'annulation.", False),
        ("fr", "N'as pas le droit.", True),
        ("fr", "N'es pas sûr de rien.", True),
        ("fr", "Vous n'avez pas le droit.", False),
        ("it", "Attivalo solo quando serve.", True),
        ("it", "Lo attivi solo quando serve.", False),
        ("it", "Iniziane una nuova.", True),
        ("it", "Ne inizi una nuova.", False),
        ("it", "Aggiungine almeno uno.", True),
        ("it", "Ne aggiunga almeno uno.", False),
        ("it", "Inviala quando è pronta.", True),
        ("it", "La invii quando è pronta.", False),
        ("it", "Modificalo e salvalo.", True),
        ("it", "Lo modifichi e lo salvi.", False),
        ("it", "Scrivilo in parole semplici.", True),
        ("it", "Lo scriva in parole semplici.", False),
        ("it", "Per confermare, scrivi il codice.", True),
        ("it", "Per confermare, scriva il codice.", False),
        ("it", "Il modulo di cui stai cambiando i dati.", True),
        ("it", "Il modulo di cui sta cambiando i dati.", False),
        ("it", "Poi indica il motivo.", True),
        ("it", "Poi indichi il motivo.", False),
        ("it", "Esempio: unisci i due campi.", True),
        ("it", "Esempio: unisca i due campi.", False),
        ("it", "Se vuoi, usa il campo.", True),
        ("it", "Se fai clic, il campo cambia.", True),
        ("it", "Per favore non scrivere dati personali.", True),
        ("it", "Per favore non scriva dati personali.", False),
        ("it", "Potrebbe piacerti anche.", True),
        ("it", "Potrebbe piacerLe anche.", False),
        ("it", "Dai a ogni livello un nome.", True),
        ("it", "Dia a ogni livello un nome.", False),
        ("it", "Un file in sola lettura: cambia il file.", True),
        ("it", "Un file in sola lettura: cambi il file.", False),
        ("it", "Codice non valido. Riprova.", True),
        ("it", "Codice non valido. Riprovi.", False),
        ("it", "Correggi l'errore qui sotto.", True),
        ("it", "Corregga l'errore qui sotto.", False),
        ("it", "Se serve aiuto, contatta l'assistenza.", True),
        ("it", "Se serve aiuto, contatti l'assistenza.", False),
        ("it", "Vuoi ritirare la richiesta? Ritira la richiesta.", True),
        ("it", "Vuole ritirare la richiesta? La ritiri.", False),
        ("it", "Il testo: spiega perché unirsi.", True),
        ("it", "Il testo: spieghi perché unirsi.", False),
        ("it", "Dove trovarti in una fiera", True),
        ("it", "Come contattarti o scriverti", True),
        ("it", "Dove trovarLa in una fiera", False),
        ("it", "Come contattarLa", False),
        ("de", "Ein freier Termin hat keinen Preis: lass das Feld leer.", True),
        ("de", "Ein freier Termin hat keinen Preis. Lassen Sie das Feld leer.", False),
        ("de", "Setze es, wenn nötig: hake das Feld an.", True),
        ("de", "Haken Sie das Feld an, wenn nötig: Ändern Sie oben das Datum.", False),
        ("de", "Ungültiger Code. Versuche es erneut.", True),
        ("de", "Ungültiger Code. Versuchen Sie es erneut.", False),
        ("de", "Termin verschoben: ändere das Datum.", True),
        ("es", "Un evento gratuito no tiene precio: deja el campo vacío.", True),
        ("es", "Un evento gratuito no tiene precio: deje el campo vacío.", False),
        ("es", "Déjalo vacío para mostrar el perfil.", True),
        ("es", "Déjelo vacío para mostrar el perfil.", False),
        ("es", "Código no válido. Inténtalo de nuevo.", True),
        ("es", "Código no válido. Inténtelo de nuevo.", False),
        ("es", "Corrige el error siguiente.", True),
        ("es", "Corrija el error siguiente.", False),
    ],
)
def test_the_register_regexes_flag_what_they_should(lang: str, text: str, flagged: bool) -> None:
    assert _informal(lang, text) is flagged


# I18N.13 follow-up: the Italian help uses one apostrophe, the ASCII one (the large majority
# of the help and of the catalog). A typographic one would make a quoted label differ from the
# screen's label and from a search typed on a keyboard.
def test_italian_help_uses_only_the_ascii_apostrophe() -> None:
    bad = [
        str(p.relative_to(ROOT))
        for p in sorted((ROOT / "help" / "it").rglob("*.md"))
        if re.search(r"[\u2019\u2018\u02bc]", p.read_text(encoding="utf-8"))
    ]
    assert bad == []


def test_the_italian_labels_quoted_by_the_help_use_the_ascii_apostrophe() -> None:
    labels = {
        "Use an authenticator app",
        "Set up an authenticator app",
        "Ship the order",
        "Account status",
    }
    found = {e.msgid: e.msgstr for e in _po("it") if e.msgid in labels}
    assert set(found) == labels
    assert all("\u2019" not in text for text in found.values()), found


# I18N.20 part 1: the storefront catalog (listing, search, product page includes, the
# specification labels, the fitment summary, the ride catalog overrides) is in the catalogs,
# in the informal customer register.
CATALOG_STOREFRONT = (
    "apps/catalog/templates/catalog/listing.html",
    "apps/catalog/templates/catalog/search.html",
    "apps/catalog/templates/catalog/includes/listing_filters.html",
    "apps/catalog/templates/catalog/includes/product_specs.html",
    "apps/catalog/templates/catalog/includes/product_fitment.html",
    "apps/catalog/templates/catalog/includes/fitment_group.html",
    "apps/catalog/product_pages.py",
    "apps/fitment/product_summary.py",
    "themes/ride/templates/catalog/listing.html",
    "themes/ride/templates/catalog/search.html",
    "themes/ride/templates/catalog/product.html",
    "themes/base/templates/components/gallery.html",
)


def test_the_catalog_storefront_is_in_scope() -> None:
    found = catalog.collect()
    places = {p for _k, (_pl, ps) in found.items() for p in ps}
    for path in CATALOG_STOREFRONT:
        assert path in places or not (ROOT / path).read_text().count("trans"), path
    for msgid in ("Weight", "Country of origin", "Fits everything.", "Not for", "Search the shop"):
        assert (msgid, None) in found, msgid


@pytest.mark.parametrize("lang", list(LANGS))
def test_the_catalog_storefront_entries_are_translated(lang: str) -> None:
    entries = [e for e in _po(lang) if _any_in(e, CATALOG_STOREFRONT)]
    assert len(entries) >= 30
    for entry in entries:
        assert entry.msgstr or all(entry.msgstr_plural.values()), entry.msgid


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_the_catalog_storefront_uses_the_informal_register(lang: str) -> None:
    for entry in _po(lang):
        if not _any_in(entry, CATALOG_STOREFRONT):
            continue
        text = _texts(entry)
        if lang in FORMAL:
            assert not FORMAL[lang].search(text), entry.msgid
    checks = {e.msgid: _texts(e) for e in _po(lang)}
    expected = {
        "it": "Nessun prodotto corrisponde alla tua ricerca.",
        "de": "Keine Produkte entsprechen deiner Suche.",
        "fr": "Aucun produit ne correspond à ta recherche.",
        "es": "Ningún producto coincide con tu búsqueda.",
    }[lang]
    assert checks["No products match your search."] == expected


# I18N.20 part 2: the public event pages and feeds, the blog, the CMS blocks, the footer and the
# form page (base and ride) are in the catalogs, in the informal customer register.
PART2_STOREFRONT = (
    "apps/events/templates/events/_storefront.html",
    "apps/events/feeds.py",
    "apps/cms/templates/cms/blog_author_page.html",
    "apps/cms/templates/cms/blog_index_page.html",
    "apps/cms/templates/cms/form_page.html",
    "apps/cms/templates/cms/form_page_landing.html",
    "apps/cms/templates/cms/blocks/",
    "apps/cms/templates/cms/includes/article_meta.html",
    "apps/cms/forms_pages.py",
    "themes/ride/templates/cms/",
    "themes/ride/templates/components/",
    "themes/base/templates/components/",
)


def test_the_part_2_storefront_is_in_scope() -> None:
    found = catalog.collect()
    places = {p for _k, (_pl, ps) in found.items() for p in ps}
    for path in PART2_STOREFRONT:
        assert any(p.startswith(path) for p in places), path
    for msgid in (
        "All events of %(name)s",
        "Events of %(vendor)s",
        "No articles by this author yet.",
        "Send",
        "Thank you. We have received your message.",
        "Time left:",
        "Available now",
        "Too many submissions, try again shortly.",
    ):
        assert (msgid, None) in found, msgid


@pytest.mark.parametrize("lang", list(LANGS))
def test_the_part_2_storefront_entries_are_translated(lang: str) -> None:
    entries = [e for e in _po(lang) if _any_in(e, PART2_STOREFRONT)]
    assert len(entries) >= 60
    for entry in entries:
        assert entry.msgstr or all(entry.msgstr_plural.values()), entry.msgid


@pytest.mark.parametrize("lang", ["de", "fr", "es"])
def test_the_part_2_storefront_uses_the_informal_register(lang: str) -> None:
    for entry in _po(lang):
        # The form page module also holds the editor's help texts, which keep the formal register.
        if _any_in(entry, PART2_STOREFRONT) and not _only_in(entry, "apps/cms/forms_pages.py"):
            assert not FORMAL[lang].search(_texts(entry)), entry.msgid


@pytest.mark.parametrize("lang", list(LANGS))
def test_the_part_2_labels_differ_from_the_english_source(lang: str) -> None:
    checks = {e.msgid: _texts(e) for e in _po(lang)}
    for msgid in ("Send", "Time left:", "No articles by this author yet.", "Pause countdown"):
        assert checks[msgid] != msgid, msgid


# I18N.20 part 3: the template scope guard. Every template that carries translation tags is in the
# catalog scope (`tools/i18n_catalog.py` SCOPES) or in EXCLUDED below, with a reason. A new template
# with `{% translate %}` therefore fails here until somebody decides where it belongs.
EXCLUDED = {
    # Stock Wagtail or Django admin msgids that these overrides copy: Wagtail and Django ship
    # the translations themselves, so a second copy here would drift from them.
    "apps/cms/templates/cms/admin/login.html": "Wagtail login copy, Wagtail translates it",
    "apps/cms/templates/wagtail_localize/": "wagtail-localize overrides, its own catalog",
    "apps/core/templates/admin/": "Django admin filter widget, Django translates it",
    "apps/vendors/templates/admin/": "Django delete confirmation copy, Django translates it",
    "themes/base/templates/styleguide.html": "developer style guide, not shown to customers",
    "themes/ride/templates/styleguide": "developer style guide, not shown to customers",
}
_TRANSLATION_TAG = re.compile(r"\{%-?\s*(?:translate|trans|blocktranslate|blocktrans)\b")


def _templates_with_translation_tags() -> list[str]:
    found = []
    for pattern in ("apps/*/templates", "themes/*/templates"):
        for base in sorted(ROOT.glob(pattern)):
            for path in sorted(base.rglob("*.*")):
                if path.suffix not in {".html", ".txt"}:
                    continue
                if _TRANSLATION_TAG.search(path.read_text(encoding="utf-8")):
                    found.append(str(path.relative_to(ROOT)))
    return found


def test_every_translatable_template_is_in_scope_or_excluded() -> None:
    covered = {str(p.relative_to(ROOT)) for p in catalog._files()}
    offenders = [
        t
        for t in _templates_with_translation_tags()
        if t not in covered and not t.startswith(tuple(EXCLUDED))
    ]
    assert offenders == [], f"add to SCOPES or to EXCLUDED with a reason: {offenders}"


def test_the_exclusions_have_reasons_and_are_not_stale() -> None:
    assert all(EXCLUDED.values())
    for prefix in EXCLUDED:
        assert any(t.startswith(prefix) for t in _templates_with_translation_tags()), prefix


# Part 2 minors: the form page module mixes the editor's labels and help texts (formal) with two
# public refusals (customer text, informal). Each public string is pinned by msgid, so a new one
# in that module has to be placed on purpose.
FORM_PAGE_PUBLIC = ("Too many submissions, try again shortly.", "This submission is too large.")
FORM_PAGE_EDITOR_LABELS = (
    "introduction",
    "thank-you text",
    "button label",
    "Form fields",
    "form page",
    "keep submissions for (days)",
)


@pytest.mark.parametrize("lang", ["de", "fr", "es"])
def test_the_form_page_module_has_a_register_per_string(lang: str) -> None:
    entries = {e.msgid: e for e in _po(lang) if _only_in(e, "apps/cms/forms_pages.py")}
    for msgid in FORM_PAGE_PUBLIC:
        assert not FORMAL[lang].search(_texts(entries[msgid])), msgid
    for msgid in entries:
        if msgid not in FORM_PAGE_PUBLIC:
            assert msgid in FORM_PAGE_EDITOR_LABELS or len(msgid) > 40, msgid  # help texts: formal


def test_the_spanish_apply_now_is_informal_and_the_german_author_line_is_short() -> None:
    es = {e.msgid: e.msgstr for e in _po("es")}
    de = {e.msgid: e.msgstr for e in _po("de")}
    assert es["Apply now"] == "Solicite ahora"  # I18N.20: the recruitment page is formal
    assert de["No articles by this author yet."] == "Von dieser Person gibt es noch keine Artikel."


# I18N.20 part 3b, slice 1: the consumer-law storefront pages (consumer information, withdrawal,
# privacy requests, notices, product safety, legal pages, the ride legal recap) are translated
# in the informal customer register. Legal wording is an AI draft behind I18N.19 and needs
# human review.
CONSUMER_LAW_MARKERS = (
    "apps/compliance/templates/compliance/",
    "themes/ride/templates/compliance/",
    "apps/cms/templates/cms/legal_page",
    "themes/ride/templates/orders/_legal_",
)


def _only_in_notice_pages(entry: polib.POEntry) -> bool:
    paths = [p for p, _l in entry.occurrences]
    return bool(paths) and all("compliance/notice_" in p for p in paths)


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_consumer_law_pages_are_translated_in_the_informal_register(lang: str) -> None:
    entries = [e for e in _po(lang) if _any_in(e, CONSUMER_LAW_MARKERS)]
    ids = {e.msgid for e in entries}
    assert {"Right of withdrawal", "Withdrawal received", "Product safety"} <= ids
    for entry in entries:
        assert _texts(entry).strip(), entry.msgid
        # The notice-submitter pages are formal (I18N.20, owner decision 2026-11-20).
        if _only_in_notice_pages(entry):
            continue
        if lang in FORMAL and not _only_in_model_withdrawal(entry):
            assert not FORMAL[lang].search(_texts(entry)), entry.msgid


@pytest.mark.parametrize("lang", ["de", "fr", "es"])
def test_the_withdrawal_terms_of_art_follow_each_country(lang: str) -> None:
    terms = {"de": "widerruf", "fr": "rétractation", "es": "desistimiento"}
    checks = {e.msgid: _texts(e).lower() for e in _po(lang)}
    assert terms[lang] in checks["Right of withdrawal"].lower()
    assert terms[lang] in checks["Withdrawal received"].lower()


def test_german_withdrawal_wording_uses_the_widerruf_family_only() -> None:
    # Owner decision (#825): `Widerruf`, never `Rücktritt` or `zurücktreten`, for the legal
    # withdrawal. `Rückgabe` stays in general returns sentences, so only `Rücktritt` is forbidden.
    entries = [
        e for e in _po("de") if _any_in(e, CONSUMER_LAW_MARKERS) and "withdraw" in e.msgid.lower()
    ]
    assert len(entries) >= 10
    for entry in entries:
        text = _texts(entry)
        assert "widerruf" in text.lower(), entry.msgid
        assert not re.search(r"zurücktret|rücktritt", text, re.I), entry.msgid


# I18N.20 (owner decision, #832): the official model withdrawal information and model withdrawal
# form (art. 246a par. 1 sec. 2 EGBGB, Annexes 1 and 2) are used in the formal register, because
# the presumption of compliance needs the model used as published. These two includes are the
# named exemption from the informal customer register; the rest of the storefront stays informal.
MODEL_WITHDRAWAL_FILES = (
    "compliance/includes/model_withdrawal_information.html",
    "compliance/includes/model_withdrawal_form.html",
    "compliance/documents.py",  # the PDF title reuses "Model withdrawal form"
)
# Entries that appear only in the model files and must be formal in German.
MODEL_FORMAL_DE = {
    "You have the right to withdraw": "Sie haben das Recht",
    "The withdrawal period will expire": "Sie oder ein von Ihnen benannter Dritter",
    "If you order several goods": "die letzte Ware",
    "To exercise the right of withdrawal": "eindeutigen Erklärung",
    "To meet the withdrawal deadline": "Mitteilung über die Ausübung des Widerrufsrechts",
    "If you withdraw from this contract": "unverzüglich und spätestens binnen vierzehn Tagen",
    "We may withhold": "Nachweis erbracht haben",
    "You shall send back": "Die Frist ist gewahrt",
    "You are only liable": "zur Prüfung der Beschaffenheit, der Eigenschaften und der Funktionsweise",  # noqa: E501
    "The right of withdrawal does not apply": "die nicht vorgefertigt sind und für deren Herstellung",  # noqa: E501
    "In this information": "bezeichnet „wir“ den Verkäufer",
    "Model withdrawal form": "Muster-Widerrufsformular",
    "I/We (*)": "Hiermit widerrufe(n) ich/wir (*)",
    "(*) Delete as appropriate.": "Unzutreffendes streichen.",
}


def _only_in_model_withdrawal(entry: polib.POEntry) -> bool:
    paths = [p for p, _l in entry.occurrences]
    return bool(paths) and all(any(f in p for f in MODEL_WITHDRAWAL_FILES) for p in paths)


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_the_model_withdrawal_strings_are_translated_and_in_the_formal_register(lang: str) -> None:
    entries = [e for e in _po(lang) if _only_in_model_withdrawal(e)]
    assert len(entries) >= 18
    for entry in entries:
        assert _texts(entry).strip(), entry.msgid
        assert TOKEN.findall(entry.msgid) == TOKEN.findall(entry.msgstr), entry.msgid
    if lang == "de":
        for entry in entries:
            assert not INFORMAL["de"].search(_texts(entry)), entry.msgid
        texts = {e.msgid: _texts(e) for e in entries}
        for prefix, needle in MODEL_FORMAL_DE.items():
            hits = [t for m, t in texts.items() if m.startswith(prefix)]
            assert len(hits) == 1, prefix
            assert needle in hits[0], prefix


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_model_withdrawal_contact_line_points_to_the_order_confirmation(lang: str) -> None:
    # I18N.20 (#832 point 3): name, address, phone and email are in the order confirmation (page
    # and email) and in the checkout summary, not "only at checkout".
    entries = [e for e in _po(lang) if _only_in_model_withdrawal(e) and "postal address" in e.msgid]
    assert len(entries) == 2
    for entry in entries:
        assert "see the seller details in your order confirmation" in entry.msgid
        assert "telephone number" in entry.msgid
        assert "shown at checkout" not in entry.msgid
        assert "before you place the order" not in entry.msgid
        assert _texts(entry).strip()
    if lang == "de":
        for entry in entries:
            assert "Telefonnummer" in entry.msgstr
            assert "Bestellbestätigung" in entry.msgstr
            assert "vor Abgabe der Bestellung" not in entry.msgstr


def test_german_model_withdrawal_titles_and_form_date_follow_annexes_1_and_2() -> None:
    de = {e.msgid: e.msgstr for e in _po("de")}
    assert de["Withdrawal information"] == "Widerrufsbelehrung"
    assert de["Right of withdrawal"] == "Widerrufsrecht"
    assert de["Date"] == "Datum"
    assert "Date of the form" not in de
    assert "Nach Kundenspezifikation" not in " ".join(de.values())


# I18N.20 (owner decision 2026-11-20): the vendor recruitment page and the pages of a DSA notice
# submitter are formal (Lei / Sie / vous / usted), although the notice pages are public.
FORMAL_PUBLIC_PAGES = (
    "cms/vendor_recruitment_page.html",
    "compliance/notice_form.html",
    "compliance/notice_received.html",
)
NOTICE_FORM_HELP = (
    "Tell us why you think the content is illegal. Required.",
    "Choose what you are reporting: a product, an event, a vendor shop or other content of "
    "the site.",
    "Your name. Required, except for a report of child sexual abuse material.",
    "Tick the box to confirm the statement. Without it the report cannot be sent.",
    "Thank you. We received your report and will review it.",
    "Apply now",
)


def _formal_public_entries(lang: str) -> list[polib.POEntry]:
    entries = [e for e in _po(lang) if _any_in(e, FORMAL_PUBLIC_PAGES)]
    entries += [e for e in _po(lang) if e.msgid in NOTICE_FORM_HELP[:4] and e.msgctxt is None]
    entries += [e for e in _po(lang) if e.msgctxt == "formal" and "verification failed" in e.msgid]
    return entries


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_recruitment_and_notice_pages_use_the_formal_register(lang: str) -> None:
    entries = _formal_public_entries(lang)
    assert len(entries) >= 8
    for entry in entries:
        assert _texts(entry).strip(), entry.msgid
        if lang in ("de", "fr", "es"):
            assert not INFORMAL[lang].search(_texts(entry)), (entry.msgid, _texts(entry))
        if lang == "it":
            assert not INFORMAL["it"].search(_texts(entry)), (entry.msgid, _texts(entry))
    by_id = {e.msgid: e.msgstr for e in entries if e.msgctxt is None}
    expected = {
        "it": "Si candidi ora",
        "de": "Jetzt bewerben",
        "fr": "Postulez maintenant",
        "es": "Solicite ahora",
    }[lang]
    assert by_id["Apply now"] == expected
    received = by_id["Thank you. We received your report and will review it."]
    assert {"it": "Sua", "de": "Ihre", "fr": "votre", "es": "su"}[lang] in received


@pytest.mark.parametrize("lang", ["it", "de", "fr", "es"])
def test_the_notice_verification_error_is_formal_and_the_withdrawal_one_is_not(lang: str) -> None:
    entries = [e for e in _po(lang) if e.msgid.startswith("The verification failed.")]
    by_ctx = {e.msgctxt: e.msgstr for e in entries}
    assert set(by_ctx) == {None, "formal"}
    if lang != "fr":  # the French source text was already formal (Veuillez)
        assert by_ctx["formal"] != by_ctx[None]


def test_the_palette_builder_template_is_in_the_catalog_scope() -> None:
    # I18N.20 3b: the editor-only palette builder is no longer excluded; its msgids are catalogued.
    path = "apps/themes/templates/themes/admin/palette_builder.html"
    assert ROOT / path in set(catalog._files())
    assert not any(path.startswith(prefix) for prefix in EXCLUDED)


# I18N.5: the Python scope guard. Every non-test module that calls gettext is in the catalog scope
# or matches STAFF_ONLY_EXCLUDED, so a new module fails here until somebody classifies it.
_GETTEXT_NAMES = catalog.SIMPLE | catalog.CONTEXT | catalog.PLURAL | catalog.CONTEXT_PLURAL


def _python_files_calling_gettext() -> list[str]:
    found = []
    for pattern in ("apps/*", "themes/*"):
        for base in sorted(ROOT.glob(pattern)):
            for path in sorted(base.rglob("*.py")):
                rel = path.relative_to(ROOT)
                if catalog.SKIP_PARTS & set(rel.parts) or path.name.startswith("test_"):
                    continue
                if path.name == "conftest.py":
                    continue
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if not isinstance(node, ast.Call):
                        continue
                    fn = node.func
                    name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
                    if name in _GETTEXT_NAMES:
                        found.append(str(rel))
                        break
    return found


def _staff_only(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pattern) for pattern in catalog.STAFF_ONLY_EXCLUDED)


def test_every_python_module_with_gettext_is_in_scope_or_staff_only() -> None:
    covered = {str(p.relative_to(ROOT)) for p in catalog._files()}
    offenders = [
        f for f in _python_files_calling_gettext() if f not in covered and not _staff_only(f)
    ]
    assert offenders == [], f"add to SCOPES or to STAFF_ONLY_EXCLUDED with a reason: {offenders}"


def test_the_staff_only_exclusions_have_reasons_and_are_not_stale() -> None:
    assert all(catalog.STAFF_ONLY_EXCLUDED.values())
    files = _python_files_calling_gettext()
    for pattern in catalog.STAFF_ONLY_EXCLUDED:
        assert any(fnmatch.fnmatch(f, pattern) for f in files), pattern
