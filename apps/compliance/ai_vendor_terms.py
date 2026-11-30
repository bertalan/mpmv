"""The vendor-terms clause on the AI provider a vendor chooses (ING.14) and its art. 28 GDPR annex
(CMP.42), as versioned texts. Pure: no ORM.

Counsel approved the Italian wording of both texts on 2026-11-30. Italian is the approved text
and the prevailing language: the English, German, French and Spanish texts are faithful
translations, and if they differ the Italian text decides (VEN.16, Q-57: the prevailing language
decides). Without a text in the vendor's language the vendor is shown the English one, as for the
vendor contract (spec 11).

Event extension (EVT.18): the same day counsel approved extending the clause and the annex from
product texts to draft translations of the texts of the events the vendor publishes (points
(n).1, (n).3 and annex points 2 a, 3, 4 and 11), Italian only; the English, German, French and
Spanish wording of those points awaits translator review. No vendor ever accepted the
product-only wording (the feature was never published), so the extension enters the first
published version, with a new `VERSION`.

Known wording point, left as counsel approved it: annex point 2 a says "dati di prodotto ...
indicati al punto (n).3" while (n).3 also covers the event texts. Annex 2 a refers to (n).3 for
the data; a wording tidy ("i dati indicati al punto (n).3") is listed for counsel's next revision.
Annex point 11 keeps counsel's verbatim Italian ("... nel catalogo del Venditore e nelle pagine
degli eventi e nell'archivio ..."); a punctuation tidy there needs an approval record first.

Numbering (counsel asked for the final numbering at insertion): the vendor clauses are lettered
(d) to (m) (CMP.5), so the draft "Art. X" is clause (n), the next free letter, and its points X.1
to X.8 are (n).1 to (n).8. The vendor terms have no annexes yet, so the draft "Allegato [n]" is
named after its clause: "Allegato alla clausola (n)" ("Annex to clause (n)"). Point (n).2 c cites
it by that name. The words "articolo" and "art. X" of the draft became "clausola" and "clausola
(n)"; nothing else in the Italian wording changed.

Stable identifiers for the two acts ING.14 records before the feature activates (spec 08 ING.14,
point (n).8), each stored with `VERSION`, the time and the user:

- `ARTICLE_KEY` ("vendor_ai_provider"): acceptance of clause (n), which includes its annex
  (`ANNEX_KEY`, "vendor_ai_provider.dpa_annex"; the annex needs no second signature, counsel
  2026-11-30).
- `LIABILITY_KEY` ("vendor_ai_provider.liability"): the separate specific approval of the
  limitation of liability in point (n).7 (arts. 1341 and 1342 of the Italian Civil Code).

`VERSION` covers both texts in every language; `text_digest()` changes with any word, and the
unit tests pin it, so a changed text needs a new version and a new approval (CMP.24).
"""

import hashlib
from dataclasses import dataclass
from typing import Any, Final

ARTICLE_KEY: Final = "vendor_ai_provider"
LIABILITY_KEY: Final = f"{ARTICLE_KEY}.liability"
ANNEX_KEY: Final = f"{ARTICLE_KEY}.dpa_annex"

#: The version of both texts, accepted together: the date of counsel's approval, with a ".N"
#: suffix for a later approval on the same day (".2": the event extension of EVT.18).
VERSION: Final = "2026-11-30.2"

#: The letter of the clause among the vendor clauses (d) to (m) of CMP.5.
CLAUSE_LETTER: Final = "n"

LANGUAGES: Final = ("it", "en", "de", "fr", "es")

#: The language counsel approved; it prevails over the translations.
APPROVED_LANGUAGE: Final = "it"

#: Shown when the vendor's language has no text (spec 11, vendor contracts).
FALLBACK_LANGUAGE: Final = "en"

#: CMP.24 provenance of the wording.
WORDING_APPROVAL: Final[dict[str, Any]] = {
    "approved_by": "counsel",
    "approved_on": "2026-11-30",
    "approved_languages": ("it",),
    "translator_review_pending": ("en", "de", "fr", "es"),
    # Later approvals folded into this version, each with its own scope.
    "amendments": (
        {
            "scope": "event_texts",
            "feature": "EVT.18",
            "points": ("(n).1", "(n).3", "annex 2 a", "annex 3", "annex 4", "annex 11"),
            "approved_by": "counsel",
            "approved_on": "2026-11-30",
            "approved_languages": ("it",),
            "translator_review_pending": ("en", "de", "fr", "es"),
        },
    ),
}


@dataclass(frozen=True)
class Point:
    number: int
    key: str
    headings: dict[str, str]
    texts: dict[str, str]


@dataclass(frozen=True)
class LegalText:
    key: str
    names: dict[str, str]
    titles: dict[str, str]
    #: Between the name and the title in the heading line.
    title_separator: str
    #: The point label, formatted with the point number.
    label: str
    points: tuple[Point, ...]

    def label_of(self, point: Point) -> str:
        return self.label.format(number=point.number)


def _code(language: str) -> str:
    return language if language in LANGUAGES else FALLBACK_LANGUAGE


def render(document: LegalText, language: str) -> str:
    """The whole text in `language` (English when it has none): the heading line, then a
    paragraph per point."""
    code = _code(language)
    lines = [f"{document.names[code]}{document.title_separator}{document.titles[code]}"]
    lines += [_point_line(document, point, code) for point in document.points]
    return "\n\n".join(lines)


def point(key: str) -> Point:
    """The point with the stable `key`, of the clause or of the annex. Raises KeyError."""
    for document in (ARTICLE, ANNEX):
        for candidate in document.points:
            if candidate.key == key:
                return candidate
    raise KeyError(key)


def point_text(key: str, language: str) -> str:
    """One point with its label and heading, for example (n).7 for the separate approval."""
    found = point(key)
    document = ARTICLE if found in ARTICLE.points else ANNEX
    return _point_line(document, found, _code(language))


def text_digest() -> str:
    """The SHA-256 of both texts in every language: any changed word changes it."""
    rendered = "\n\n".join(
        render(document, language) for document in (ARTICLE, ANNEX) for language in LANGUAGES
    )
    return f"sha256:{hashlib.sha256(rendered.encode()).hexdigest()}"


def _point_line(document: LegalText, point: Point, code: str) -> str:
    return f"{document.label_of(point)} {point.headings[code]}. {point.texts[code]}"


def _key(slug: str) -> str:
    return f"{ARTICLE_KEY}.{slug}"


def _annex_key(slug: str) -> str:
    return f"{ANNEX_KEY}.{slug}"


# --- Clause (n): the article of the vendor terms

ARTICLE: Final = LegalText(
    key=ARTICLE_KEY,
    names=dict.fromkeys(LANGUAGES, f"({CLAUSE_LETTER})"),
    titles={
        "it": "Fornitore di intelligenza artificiale scelto dal Venditore",
        "en": "Artificial intelligence provider chosen by the Vendor",
        "de": "Vom Verkäufer gewählter Anbieter künstlicher Intelligenz",
        "fr": "Fournisseur d'intelligence artificielle choisi par le Vendeur",
        "es": "Proveedor de inteligencia artificial elegido por el Vendedor",
    },
    title_separator=" ",
    label=f"({CLAUSE_LETTER}).{{number}}",
    points=(
        Point(
            1,
            _key("optional_feature"),
            {
                "it": "Funzione facoltativa",
                "en": "Optional feature",
                "de": "Optionale Funktion",
                "fr": "Fonction facultative",
                "es": "Función opcional",
            },
            {
                "it": (
                    "La Piattaforma può generare bozze dei testi prodotto del Venditore (titoli, "
                    "descrizioni, attributi) e bozze di traduzione dei testi degli eventi che il "
                    "Venditore pubblica sulla Piattaforma con un servizio di intelligenza "
                    "artificiale. Se il Venditore non sceglie nulla, per i soli testi prodotto la "
                    "Piattaforma usa il fornitore che ha scelto essa stessa, alle condizioni "
                    "dell'informativa privacy della Piattaforma; per gli eventi la traduzione "
                    "resta a carico del Venditore. In alternativa il Venditore può collegare un "
                    "fornitore di sua scelta tra quelli proposti nell'area venditore, con una "
                    "propria chiave di accesso (chiave API) intestata al Venditore. La Piattaforma "
                    "propone solo fornitori che offrono pubblicamente un accordo sul trattamento "
                    "dei dati conforme al Regolamento (UE) 2016/679 e, se trattano dati fuori "
                    "dallo Spazio economico europeo, un meccanismo di trasferimento valido "
                    "(decisione di adeguatezza o clausole contrattuali tipo)."
                ),
                "en": (
                    "The Platform may generate drafts of the Vendor's product texts (titles, "
                    "descriptions, attributes) and draft translations of the texts of the events "
                    "the Vendor publishes on the Platform with an artificial intelligence service. "
                    "If the Vendor makes no choice, for product texts only the Platform uses the "
                    "provider it has chosen itself, under the terms of the Platform's privacy "
                    "notice; for events, translation remains the Vendor's responsibility. "
                    "Alternatively, the Vendor may connect a provider of its choice from among "
                    "those offered in the vendor area, with its own access key (API key) held in "
                    "the Vendor's name. The Platform offers only providers that publicly offer a "
                    "data processing agreement compliant with Regulation (EU) 2016/679 and, if "
                    "they process data outside the European Economic Area, a valid transfer "
                    "mechanism (adequacy decision or standard contractual clauses)."
                ),
                "de": (
                    "Die Plattform kann Entwürfe der Produkttexte des Verkäufers (Titel, "
                    "Beschreibungen, Attribute) sowie Übersetzungsentwürfe der Texte der "
                    "Veranstaltungen, die der Verkäufer auf der Plattform veröffentlicht, mit "
                    "einem Dienst künstlicher Intelligenz erstellen. Trifft der Verkäufer keine "
                    "Wahl, verwendet die Plattform nur für die Produkttexte den von ihr selbst "
                    "gewählten Anbieter zu den Bedingungen der Datenschutzerklärung der Plattform; "
                    "bei Veranstaltungen bleibt die Übersetzung Sache des Verkäufers. Alternativ "
                    "kann der Verkäufer einen Anbieter seiner Wahl unter den im Verkäuferbereich "
                    "angebotenen Anbietern anbinden, mit einem eigenen, auf den Verkäufer "
                    "lautenden Zugangsschlüssel (API-Schlüssel). Die Plattform bietet nur Anbieter "
                    "an, die öffentlich einen der Verordnung (EU) 2016/679 entsprechenden "
                    "Auftragsverarbeitungsvertrag anbieten und, sofern sie Daten außerhalb des "
                    "Europäischen Wirtschaftsraums verarbeiten, einen gültigen "
                    "Übermittlungsmechanismus (Angemessenheitsbeschluss oder "
                    "Standardvertragsklauseln)."
                ),
                "fr": (
                    "La Plateforme peut générer des brouillons des textes produits du Vendeur "
                    "(titres, descriptions, attributs) et des brouillons de traduction des textes "
                    "des événements que le Vendeur publie sur la Plateforme au moyen d'un service "
                    "d'intelligence artificielle. Si le Vendeur ne fait aucun choix, la Plateforme "
                    "utilise, pour les seuls textes produits, le fournisseur qu'elle a elle-même "
                    "choisi, aux conditions de la politique de confidentialité de la Plateforme ; "
                    "pour les événements, la traduction reste à la charge du Vendeur. Le Vendeur "
                    "peut aussi connecter un fournisseur de son choix parmi ceux proposés dans "
                    "l'espace vendeur, avec sa propre clé d'accès (clé API) établie au nom du "
                    "Vendeur. La Plateforme ne propose que des fournisseurs qui offrent "
                    "publiquement un accord de traitement des données conforme au règlement (UE) "
                    "2016/679 et, s'ils traitent des données en dehors de l'Espace économique "
                    "européen, un mécanisme de transfert valable (décision d'adéquation ou clauses "
                    "contractuelles types)."
                ),
                "es": (
                    "La Plataforma puede generar borradores de los textos de producto del Vendedor "
                    "(títulos, descripciones, atributos) y borradores de traducción de los textos "
                    "de los eventos que el Vendedor publica en la Plataforma con un servicio de "
                    "inteligencia artificial. Si el Vendedor no elige nada, solo para los textos "
                    "de producto la Plataforma utiliza el proveedor que ella misma ha elegido, en "
                    "las condiciones de la política de privacidad de la Plataforma; para los "
                    "eventos, la traducción queda a cargo del Vendedor. Como alternativa, el "
                    "Vendedor puede conectar un proveedor de su elección entre los propuestos en "
                    "el área de vendedor, con su propia clave de acceso (clave API) a nombre del "
                    "Vendedor. La Plataforma solo propone proveedores que ofrecen públicamente un "
                    "acuerdo de tratamiento de datos conforme al Reglamento (UE) 2016/679 y, si "
                    "tratan datos fuera del Espacio Económico Europeo, un mecanismo de "
                    "transferencia válido (decisión de adecuación o cláusulas contractuales tipo)."
                ),
            },
        ),
        Point(
            2,
            _key("roles"),
            {"it": "Ruoli", "en": "Roles", "de": "Rollen", "fr": "Rôles", "es": "Roles"},
            {
                "it": (
                    "Per i trattamenti svolti con il fornitore scelto dal Venditore:\n"
                    "a) il Venditore è titolare del trattamento dei dati che invia al fornitore;\n"
                    "b) il fornitore agisce per conto del Venditore, in base al contratto che il "
                    "Venditore ha concluso direttamente con il fornitore;\n"
                    "c) la Piattaforma tratta tali dati solo per trasmetterli al fornitore su "
                    "istruzione del Venditore, e in questo agisce come responsabile del "
                    "trattamento del Venditore ai sensi dell'art. 28 del Regolamento (UE) "
                    "2016/679, alle condizioni dell'accordo sul trattamento dei dati allegato al "
                    "presente contratto (Allegato alla clausola (n))."
                ),
                "en": (
                    "For the processing carried out with the provider chosen by the Vendor:\n"
                    "a) the Vendor is the controller of the data it sends to the provider;\n"
                    "b) the provider acts on behalf of the Vendor, under the contract the Vendor "
                    "has concluded directly with the provider;\n"
                    "c) the Platform processes such data only to transmit it to the provider on "
                    "the Vendor's instructions, and in doing so acts as the Vendor's processor "
                    "within the meaning of Article 28 of Regulation (EU) 2016/679, under the "
                    "terms of the data processing agreement annexed to this contract (Annex to "
                    "clause (n))."
                ),
                "de": (
                    "Für die Verarbeitungen mit dem vom Verkäufer gewählten Anbieter gilt:\n"
                    "a) der Verkäufer ist Verantwortlicher für die Verarbeitung der Daten, die er "
                    "an den Anbieter sendet;\n"
                    "b) der Anbieter handelt im Auftrag des Verkäufers auf Grundlage des "
                    "Vertrags, den der Verkäufer unmittelbar mit dem Anbieter geschlossen hat;\n"
                    "c) die Plattform verarbeitet diese Daten nur, um sie auf Weisung des "
                    "Verkäufers an den Anbieter zu übermitteln, und handelt dabei als "
                    "Auftragsverarbeiter des Verkäufers im Sinne von Art. 28 der Verordnung (EU) "
                    "2016/679, zu den Bedingungen des diesem Vertrag beigefügten "
                    "Auftragsverarbeitungsvertrags (Anlage zu Klausel (n))."
                ),
                "fr": (
                    "Pour les traitements effectués avec le fournisseur choisi par le Vendeur :\n"
                    "a) le Vendeur est responsable du traitement des données qu'il envoie au "
                    "fournisseur ;\n"
                    "b) le fournisseur agit pour le compte du Vendeur, en vertu du contrat que le "
                    "Vendeur a conclu directement avec le fournisseur ;\n"
                    "c) la Plateforme traite ces données uniquement pour les transmettre au "
                    "fournisseur sur instruction du Vendeur et agit à cet égard en tant que "
                    "sous-traitant du Vendeur au sens de l'article 28 du règlement (UE) 2016/679, "
                    "aux conditions de l'accord de traitement des données annexé au présent "
                    "contrat (Annexe à la clause (n))."
                ),
                "es": (
                    "Para los tratamientos realizados con el proveedor elegido por el Vendedor:\n"
                    "a) el Vendedor es responsable del tratamiento de los datos que envía al "
                    "proveedor;\n"
                    "b) el proveedor actúa por cuenta del Vendedor, en virtud del contrato que el "
                    "Vendedor ha celebrado directamente con el proveedor;\n"
                    "c) la Plataforma trata dichos datos únicamente para transmitirlos al "
                    "proveedor siguiendo instrucciones del Vendedor y, al hacerlo, actúa como "
                    "encargado del tratamiento del Vendedor en el sentido del artículo 28 del "
                    "Reglamento (UE) 2016/679, en las condiciones del acuerdo de tratamiento de "
                    "datos anexo al presente contrato (Anexo a la cláusula (n))."
                ),
            },
        ),
        Point(
            3,
            _key("transmitted_data"),
            {
                "it": "Dati trasmessi",
                "en": "Data transmitted",
                "de": "Übermittelte Daten",
                "fr": "Données transmises",
                "es": "Datos transmitidos",
            },
            {
                "it": (
                    "Al fornitore vengono inviati solo dati di prodotto del catalogo del Venditore "
                    "(titolo, codice articolo, attributi e testo del fornitore del prodotto) e, "
                    "per le traduzioni, i testi degli eventi del Venditore (titolo, descrizione, "
                    "luogo, orari e contenuti della pagina dell'evento). Non vengono inviati dati "
                    "dei clienti né dati degli ordini. Il Venditore si impegna a non inserire dati "
                    "personali nei testi e negli attributi dei prodotti e nei testi degli eventi, "
                    "salvo quelli per i quali dispone di un'idonea base giuridica e ha assolto gli "
                    "obblighi informativi verso gli interessati (ad esempio nomi di autori, "
                    "designer o artigiani legittimamente inclusi nella scheda prodotto, o il nome "
                    "e i contatti di chi organizza un evento)."
                ),
                "en": (
                    "Only product data from the Vendor's catalogue (title, item code, attributes "
                    "and the product supplier's text) and, for translations, the texts of the "
                    "Vendor's events (title, description, venue, times and the content of the "
                    "event page) are sent to the provider. No customer data or order data is sent. "
                    "The Vendor undertakes not to include personal data in the texts and "
                    "attributes of its products and in the texts of its events, except data for "
                    "which it has a suitable legal basis and has fulfilled its information "
                    "obligations towards the data subjects (for example names of authors, "
                    "designers or craftspeople lawfully included in the product listing, or the "
                    "name and contact details of the person organising an event)."
                ),
                "de": (
                    "An den Anbieter werden nur Produktdaten aus dem Katalog des Verkäufers "
                    "(Titel, Artikelnummer, Attribute und der Text des Lieferanten des Produkts) "
                    "und, für Übersetzungen, die Texte der Veranstaltungen des Verkäufers (Titel, "
                    "Beschreibung, Ort, Zeiten und Inhalte der Veranstaltungsseite) gesendet. Es "
                    "werden weder Kundendaten noch Bestelldaten gesendet. Der Verkäufer "
                    "verpflichtet sich, in die Texte und Attribute der Produkte und in die Texte "
                    "der Veranstaltungen keine personenbezogenen Daten aufzunehmen, ausgenommen "
                    "solche, für die er über eine geeignete Rechtsgrundlage verfügt und für die er "
                    "seine Informationspflichten gegenüber den betroffenen Personen erfüllt hat "
                    "(zum Beispiel Namen von Autoren, Designern oder Handwerkern, die rechtmäßig "
                    "in die Produktseite aufgenommen wurden, oder Name und Kontaktdaten der "
                    "Person, die eine Veranstaltung organisiert)."
                ),
                "fr": (
                    "Ne sont envoyés au fournisseur que des données produit du catalogue du "
                    "Vendeur (titre, référence de l'article, attributs et texte du fournisseur du "
                    "produit) et, pour les traductions, les textes des événements du Vendeur "
                    "(titre, description, lieu, horaires et contenus de la page de l'événement). "
                    "Aucune donnée client ni aucune donnée de commande n'est envoyée. Le Vendeur "
                    "s'engage à ne pas insérer de données à caractère personnel dans les textes et "
                    "les attributs des produits et dans les textes des événements, à l'exception "
                    "de celles pour lesquelles il dispose d'une base juridique appropriée et a "
                    "rempli ses obligations d'information envers les personnes concernées (par "
                    "exemple les noms d'auteurs, de designers ou d'artisans légitimement inclus "
                    "dans la fiche produit, ou le nom et les coordonnées de la personne qui "
                    "organise un événement)."
                ),
                "es": (
                    "Al proveedor solo se envían datos de producto del catálogo del Vendedor "
                    "(título, código de artículo, atributos y texto del proveedor del producto) y, "
                    "para las traducciones, los textos de los eventos del Vendedor (título, "
                    "descripción, lugar, horarios y contenidos de la página del evento). No se "
                    "envían datos de clientes ni datos de pedidos. El Vendedor se compromete a no "
                    "incluir datos personales en los textos ni en los atributos de los productos "
                    "ni en los textos de los eventos, salvo aquellos para los que disponga de una "
                    "base jurídica adecuada y haya cumplido las obligaciones de información frente "
                    "a los interesados (por ejemplo, nombres de autores, diseñadores o artesanos "
                    "legítimamente incluidos en la ficha de producto, o el nombre y los datos de "
                    "contacto de quien organiza un evento)."
                ),
            },
        ),
        Point(
            4,
            _key("vendor_obligations"),
            {
                "it": "Obblighi del Venditore",
                "en": "Obligations of the Vendor",
                "de": "Pflichten des Verkäufers",
                "fr": "Obligations du Vendeur",
                "es": "Obligaciones del Vendedor",
            },
            {
                "it": (
                    "Il Venditore dichiara e garantisce:\n"
                    "a) di avere un contratto valido con il fornitore scelto, che comprende un "
                    "accordo sul trattamento dei dati;\n"
                    "b) se il fornitore tratta dati fuori dallo Spazio economico europeo, che "
                    "tale contratto prevede garanzie adeguate per il trasferimento (artt. 44 e "
                    "seguenti del Regolamento (UE) 2016/679, per esempio le clausole "
                    "contrattuali tipo della Commissione europea);\n"
                    "c) di avere il diritto di usare la chiave di accesso fornita e di rispettare "
                    "le condizioni d'uso del fornitore;\n"
                    "d) di sostenere i costi addebitati dal fornitore per l'uso della propria "
                    "chiave."
                ),
                "en": (
                    "The Vendor represents and warrants:\n"
                    "a) that it has a valid contract with the chosen provider, which includes a "
                    "data processing agreement;\n"
                    "b) if the provider processes data outside the European Economic Area, that "
                    "this contract provides for appropriate safeguards for the transfer "
                    "(Articles 44 and following of Regulation (EU) 2016/679, for example the "
                    "standard contractual clauses of the European Commission);\n"
                    "c) that it has the right to use the access key provided and that it "
                    "complies with the provider's terms of use;\n"
                    "d) that it bears the costs charged by the provider for the use of its own "
                    "key."
                ),
                "de": (
                    "Der Verkäufer erklärt und gewährleistet,\n"
                    "a) dass er einen gültigen Vertrag mit dem gewählten Anbieter hat, der einen "
                    "Auftragsverarbeitungsvertrag umfasst;\n"
                    "b) sofern der Anbieter Daten außerhalb des Europäischen Wirtschaftsraums "
                    "verarbeitet, dass dieser Vertrag geeignete Garantien für die Übermittlung "
                    "vorsieht (Art. 44 ff. der Verordnung (EU) 2016/679, zum Beispiel die "
                    "Standardvertragsklauseln der Europäischen Kommission);\n"
                    "c) dass er berechtigt ist, den bereitgestellten Zugangsschlüssel zu "
                    "verwenden, und die Nutzungsbedingungen des Anbieters einhält;\n"
                    "d) dass er die Kosten trägt, die der Anbieter für die Nutzung seines "
                    "eigenen Schlüssels berechnet."
                ),
                "fr": (
                    "Le Vendeur déclare et garantit :\n"
                    "a) disposer d'un contrat valable avec le fournisseur choisi, comprenant un "
                    "accord de traitement des données ;\n"
                    "b) si le fournisseur traite des données en dehors de l'Espace économique "
                    "européen, que ce contrat prévoit des garanties appropriées pour le "
                    "transfert (articles 44 et suivants du règlement (UE) 2016/679, par exemple "
                    "les clauses contractuelles types de la Commission européenne) ;\n"
                    "c) avoir le droit d'utiliser la clé d'accès fournie et respecter les "
                    "conditions d'utilisation du fournisseur ;\n"
                    "d) supporter les coûts facturés par le fournisseur pour l'utilisation de sa "
                    "propre clé."
                ),
                "es": (
                    "El Vendedor declara y garantiza:\n"
                    "a) que tiene un contrato válido con el proveedor elegido, que incluye un "
                    "acuerdo de tratamiento de datos;\n"
                    "b) si el proveedor trata datos fuera del Espacio Económico Europeo, que "
                    "dicho contrato prevé garantías adecuadas para la transferencia (artículos "
                    "44 y siguientes del Reglamento (UE) 2016/679, por ejemplo las cláusulas "
                    "contractuales tipo de la Comisión Europea);\n"
                    "c) que tiene derecho a utilizar la clave de acceso facilitada y que respeta "
                    "las condiciones de uso del proveedor;\n"
                    "d) que asume los costes cobrados por el proveedor por el uso de su propia "
                    "clave."
                ),
            },
        ),
        Point(
            5,
            _key("key_custody"),
            {
                "it": "Custodia della chiave",
                "en": "Custody of the key",
                "de": "Verwahrung des Schlüssels",
                "fr": "Conservation de la clé",
                "es": "Custodia de la clave",
            },
            {
                "it": (
                    "La Piattaforma conserva la chiave di accesso cifrata e la usa solo per le "
                    "richieste del Venditore previste da questa clausola. Dopo il salvataggio la "
                    "chiave non viene più mostrata, a nessuno. Se il Venditore cambia fornitore "
                    "o rimuove la scelta, la chiave viene cancellata. Il Venditore può revocare "
                    "la chiave in qualsiasi momento anche presso il fornitore."
                ),
                "en": (
                    "The Platform stores the access key encrypted and uses it only for the "
                    "Vendor's requests provided for in this clause. Once saved, the key is never "
                    "shown again, to anyone. If the Vendor changes provider or removes its "
                    "choice, the key is deleted. The Vendor may revoke the key at any time, also "
                    "with the provider."
                ),
                "de": (
                    "Die Plattform speichert den Zugangsschlüssel verschlüsselt und verwendet "
                    "ihn nur für die in dieser Klausel vorgesehenen Anfragen des Verkäufers. "
                    "Nach dem Speichern wird der Schlüssel niemandem mehr angezeigt. Wechselt "
                    "der Verkäufer den Anbieter oder hebt er seine Wahl auf, wird der Schlüssel "
                    "gelöscht. Der Verkäufer kann den Schlüssel jederzeit auch beim Anbieter "
                    "widerrufen."
                ),
                "fr": (
                    "La Plateforme conserve la clé d'accès sous forme chiffrée et ne l'utilise "
                    "que pour les demandes du Vendeur prévues par la présente clause. Une fois "
                    "enregistrée, la clé n'est plus jamais affichée, à personne. Si le Vendeur "
                    "change de fournisseur ou supprime son choix, la clé est effacée. Le Vendeur "
                    "peut révoquer la clé à tout moment, y compris auprès du fournisseur."
                ),
                "es": (
                    "La Plataforma conserva la clave de acceso cifrada y solo la utiliza para "
                    "las solicitudes del Vendedor previstas en esta cláusula. Una vez guardada, "
                    "la clave no vuelve a mostrarse a nadie. Si el Vendedor cambia de proveedor "
                    "o elimina su elección, la clave se borra. El Vendedor puede revocar la "
                    "clave en cualquier momento, también ante el proveedor."
                ),
            },
        ),
        Point(
            6,
            _key("generated_content"),
            {
                "it": "Contenuti generati",
                "en": "Generated content",
                "de": "Erzeugte Inhalte",
                "fr": "Contenus générés",
                "es": "Contenidos generados",
            },
            {
                "it": (
                    "I testi generati sono bozze. Il Venditore li controlla prima della "
                    "pubblicazione e risponde dei contenuti pubblicati. Ai contenuti generati o "
                    "modificati con intelligenza artificiale si applicano le indicazioni di "
                    "trasparenza previste dalla Piattaforma (Regolamento (UE) 2024/1689)."
                ),
                "en": (
                    "The generated texts are drafts. The Vendor checks them before publication "
                    "and is liable for the published content. The transparency indications "
                    "provided for by the Platform apply to content generated or modified with "
                    "artificial intelligence (Regulation (EU) 2024/1689)."
                ),
                "de": (
                    "Die erzeugten Texte sind Entwürfe. Der Verkäufer prüft sie vor der "
                    "Veröffentlichung und haftet für die veröffentlichten Inhalte. Für mit "
                    "künstlicher Intelligenz erzeugte oder geänderte Inhalte gelten die von der "
                    "Plattform vorgesehenen Transparenzhinweise (Verordnung (EU) 2024/1689)."
                ),
                "fr": (
                    "Les textes générés sont des brouillons. Le Vendeur les contrôle avant leur "
                    "publication et répond des contenus publiés. Les indications de transparence "
                    "prévues par la Plateforme s'appliquent aux contenus générés ou modifiés au "
                    "moyen de l'intelligence artificielle (règlement (UE) 2024/1689)."
                ),
                "es": (
                    "Los textos generados son borradores. El Vendedor los revisa antes de su "
                    "publicación y responde de los contenidos publicados. A los contenidos "
                    "generados o modificados con inteligencia artificial se aplican las "
                    "indicaciones de transparencia previstas por la Plataforma (Reglamento (UE) "
                    "2024/1689)."
                ),
            },
        ),
        Point(
            7,
            LIABILITY_KEY,
            {
                "it": "Responsabilità",
                "en": "Liability",
                "de": "Haftung",
                "fr": "Responsabilité",
                "es": "Responsabilidad",
            },
            {
                "it": (
                    "La Piattaforma non risponde dei trattamenti svolti dal fornitore scelto dal "
                    "Venditore, della disponibilità del suo servizio né dei suoi addebiti. Il "
                    "Venditore tiene indenne la Piattaforma da pretese di terzi derivanti dalla "
                    "violazione delle condizioni del fornitore o dei punti (n).3 e (n).4."
                ),
                "en": (
                    "The Platform is not liable for the processing carried out by the provider "
                    "chosen by the Vendor, for the availability of its service or for its "
                    "charges. The Vendor indemnifies the Platform against third-party claims "
                    "arising from a breach of the provider's terms or of points (n).3 and (n).4."
                ),
                "de": (
                    "Die Plattform haftet nicht für die Verarbeitungen durch den vom Verkäufer "
                    "gewählten Anbieter, für die Verfügbarkeit seines Dienstes oder für seine "
                    "Entgelte. Der Verkäufer stellt die Plattform von Ansprüchen Dritter frei, "
                    "die sich aus der Verletzung der Bedingungen des Anbieters oder der Punkte "
                    "(n).3 und (n).4 ergeben."
                ),
                "fr": (
                    "La Plateforme ne répond pas des traitements effectués par le fournisseur "
                    "choisi par le Vendeur, ni de la disponibilité de son service, ni de ses "
                    "frais. Le Vendeur garantit la Plateforme contre les réclamations de tiers "
                    "découlant de la violation des conditions du fournisseur ou des points (n).3 "
                    "et (n).4."
                ),
                "es": (
                    "La Plataforma no responde de los tratamientos realizados por el proveedor "
                    "elegido por el Vendedor, ni de la disponibilidad de su servicio, ni de sus "
                    "cargos. El Vendedor mantiene indemne a la Plataforma frente a las "
                    "reclamaciones de terceros derivadas del incumplimiento de las condiciones "
                    "del proveedor o de los puntos (n).3 y (n).4."
                ),
            },
        ),
        Point(
            8,
            _key("acceptance"),
            {
                "it": "Accettazione",
                "en": "Acceptance",
                "de": "Annahme",
                "fr": "Acceptation",
                "es": "Aceptación",
            },
            {
                "it": (
                    "La funzione si attiva solo dopo che il Venditore, nell'area venditore, ha "
                    "accettato questa clausola e, con un atto separato, ha approvato "
                    "specificamente ai sensi degli artt. 1341 e 1342 del codice civile la "
                    "limitazione di responsabilità del punto (n).7. La Piattaforma conserva la "
                    "versione accettata, la data e l'utente di ciascuno dei due atti."
                ),
                "en": (
                    "The feature is activated only after the Vendor, in the vendor area, has "
                    "accepted this clause and, by a separate act, has specifically approved, "
                    "pursuant to Articles 1341 and 1342 of the Italian Civil Code, the "
                    "limitation of liability in point (n).7. The Platform keeps the accepted "
                    "version, the date and the user of each of the two acts."
                ),
                "de": (
                    "Die Funktion wird erst aktiviert, nachdem der Verkäufer im "
                    "Verkäuferbereich diese Klausel angenommen und in einem gesonderten Akt die "
                    "Haftungsbeschränkung in Punkt (n).7 gemäß Art. 1341 und 1342 des "
                    "italienischen Zivilgesetzbuchs spezifisch genehmigt hat. Die Plattform "
                    "speichert für jeden der beiden Akte die angenommene Fassung, das Datum und "
                    "den Benutzer."
                ),
                "fr": (
                    "La fonction n'est activée qu'après que le Vendeur, dans l'espace vendeur, a "
                    "accepté la présente clause et, par un acte distinct, a approuvé "
                    "spécifiquement, conformément aux articles 1341 et 1342 du Code civil "
                    "italien, la limitation de responsabilité du point (n).7. La Plateforme "
                    "conserve la version acceptée, la date et l'utilisateur de chacun des deux "
                    "actes."
                ),
                "es": (
                    "La función solo se activa después de que el Vendedor, en el área de "
                    "vendedor, haya aceptado esta cláusula y, mediante un acto separado, haya "
                    "aprobado específicamente, conforme a los artículos 1341 y 1342 del Código "
                    "Civil italiano, la limitación de responsabilidad del punto (n).7. La "
                    "Plataforma conserva la versión aceptada, la fecha y el usuario de cada uno "
                    "de los dos actos."
                ),
            },
        ),
    ),
)


# --- The annex to clause (n): the art. 28 GDPR data processing agreement

ANNEX: Final = LegalText(
    key=ANNEX_KEY,
    names={
        "it": "Allegato alla clausola (n)",
        "en": "Annex to clause (n)",
        "de": "Anlage zu Klausel (n)",
        "fr": "Annexe à la clause (n)",
        "es": "Anexo a la cláusula (n)",
    },
    titles={
        "it": (
            'Accordo sul trattamento dei dati per la funzione "Fornitore di IA scelto dal '
            'Venditore"'
        ),
        "en": 'Data processing agreement for the "AI provider chosen by the Vendor" feature',
        "de": (
            'Vereinbarung zur Auftragsverarbeitung für die Funktion "Vom Verkäufer gewählter '
            'KI-Anbieter"'
        ),
        "fr": (
            "Accord de traitement des données pour la fonction \"Fournisseur d'IA choisi par le "
            'Vendeur"'
        ),
        "es": (
            'Acuerdo de tratamiento de datos para la función "Proveedor de IA elegido por el '
            'Vendedor"'
        ),
    },
    title_separator=". ",
    label="{number}.",
    points=(
        Point(
            1,
            _annex_key("parties_roles"),
            {
                "it": "Parti e ruoli",
                "en": "Parties and roles",
                "de": "Parteien und Rollen",
                "fr": "Parties et rôles",
                "es": "Partes y roles",
            },
            {
                "it": (
                    "Per i soli trattamenti descritti al punto 2, il Venditore è titolare del "
                    "trattamento e la Piattaforma è responsabile del trattamento ai sensi "
                    'dell\'art. 28 del Regolamento (UE) 2016/679 ("GDPR"). Per ogni altro '
                    "trattamento legato al marketplace le parti restano titolari autonomi, come "
                    "previsto dalle condizioni per i venditori."
                ),
                "en": (
                    "For the processing described in point 2 only, the Vendor is the controller "
                    "and the Platform is the processor within the meaning of Article 28 of "
                    'Regulation (EU) 2016/679 ("GDPR"). For any other processing related to the '
                    "marketplace, the parties remain independent controllers, as provided for in "
                    "the vendor terms."
                ),
                "de": (
                    "Ausschließlich für die in Punkt 2 beschriebenen Verarbeitungen ist der "
                    "Verkäufer Verantwortlicher und die Plattform Auftragsverarbeiter im Sinne "
                    'von Art. 28 der Verordnung (EU) 2016/679 ("DSGVO"). Für jede andere '
                    "Verarbeitung im Zusammenhang mit dem Marktplatz bleiben die Parteien "
                    "eigenständige Verantwortliche, wie in den Bedingungen für Verkäufer "
                    "vorgesehen."
                ),
                "fr": (
                    "Pour les seuls traitements décrits au point 2, le Vendeur est responsable "
                    "du traitement et la Plateforme est sous-traitant au sens de l'article 28 du "
                    'règlement (UE) 2016/679 ("RGPD"). Pour tout autre traitement lié à la place '
                    "de marché, les parties restent des responsables du traitement autonomes, "
                    "comme le prévoient les conditions applicables aux vendeurs."
                ),
                "es": (
                    "Solo para los tratamientos descritos en el punto 2, el Vendedor es "
                    "responsable del tratamiento y la Plataforma es encargado del tratamiento en "
                    'el sentido del artículo 28 del Reglamento (UE) 2016/679 ("RGPD"). Para '
                    "cualquier otro tratamiento relacionado con el mercado en línea, las partes "
                    "siguen siendo responsables del tratamiento autónomos, según lo previsto en "
                    "las condiciones para vendedores."
                ),
            },
        ),
        Point(
            2,
            _annex_key("subject_matter"),
            {
                "it": "Oggetto, natura e finalità",
                "en": "Subject matter, nature and purpose",
                "de": "Gegenstand, Art und Zweck",
                "fr": "Objet, nature et finalité",
                "es": "Objeto, naturaleza y finalidad",
            },
            {
                "it": (
                    "La Piattaforma:\n"
                    "a) invia al fornitore di intelligenza artificiale scelto dal Venditore i "
                    "dati di prodotto del catalogo del Venditore indicati al punto (n).3, quando "
                    "il Venditore chiede una bozza di testo o una bozza di traduzione di un "
                    "proprio evento;\n"
                    "b) riceve la risposta del fornitore e la mette a disposizione del Venditore "
                    "come bozza da controllare;\n"
                    "c) conserva cifrata la chiave di accesso del Venditore e la usa solo per le "
                    "richieste di cui alla lettera a."
                ),
                "en": (
                    "The Platform:\n"
                    "a) sends to the artificial intelligence provider chosen by the Vendor the "
                    "product data from the Vendor's catalogue listed in point (n).3, when the "
                    "Vendor requests a draft text or a draft translation of one of its events;\n"
                    "b) receives the provider's response and makes it available to the Vendor "
                    "as a draft to be checked;\n"
                    "c) stores the Vendor's access key encrypted and uses it only for the "
                    "requests referred to in letter a."
                ),
                "de": (
                    "Die Plattform\n"
                    "a) sendet dem vom Verkäufer gewählten Anbieter künstlicher Intelligenz die "
                    "in Punkt (n).3 genannten Produktdaten aus dem Katalog des Verkäufers, wenn "
                    "der Verkäufer einen Textentwurf oder einen Übersetzungsentwurf einer "
                    "eigenen Veranstaltung anfordert;\n"
                    "b) empfängt die Antwort des Anbieters und stellt sie dem Verkäufer als zu "
                    "prüfenden Entwurf zur Verfügung;\n"
                    "c) speichert den Zugangsschlüssel des Verkäufers verschlüsselt und "
                    "verwendet ihn nur für die Anfragen nach Buchstabe a."
                ),
                "fr": (
                    "La Plateforme :\n"
                    "a) envoie au fournisseur d'intelligence artificielle choisi par le Vendeur "
                    "les données produit du catalogue du Vendeur indiquées au point (n).3, "
                    "lorsque le Vendeur demande un brouillon de texte ou un brouillon de "
                    "traduction de l'un de ses événements ;\n"
                    "b) reçoit la réponse du fournisseur et la met à la disposition du Vendeur "
                    "comme brouillon à contrôler ;\n"
                    "c) conserve sous forme chiffrée la clé d'accès du Vendeur et ne l'utilise "
                    "que pour les demandes visées à la lettre a."
                ),
                "es": (
                    "La Plataforma:\n"
                    "a) envía al proveedor de inteligencia artificial elegido por el Vendedor "
                    "los datos de producto del catálogo del Vendedor indicados en el punto (n).3, "
                    "cuando el Vendedor solicita un borrador de texto o un borrador de "
                    "traducción de uno de sus eventos;\n"
                    "b) recibe la respuesta del proveedor y la pone a disposición del Vendedor "
                    "como borrador que debe revisarse;\n"
                    "c) conserva cifrada la clave de acceso del Vendedor y solo la utiliza para "
                    "las solicitudes a que se refiere la letra a."
                ),
            },
        ),
        Point(
            3,
            _annex_key("data_subjects"),
            {
                "it": "Dati e interessati",
                "en": "Data and data subjects",
                "de": "Daten und betroffene Personen",
                "fr": "Données et personnes concernées",
                "es": "Datos e interesados",
            },
            {
                "it": (
                    "Dati di prodotto (titolo, codice articolo, attributi, testo del fornitore del "
                    "prodotto) e testi degli eventi del Venditore (titolo, descrizione, luogo, "
                    "orari, contenuti della pagina). Possono contenere dati personali solo nei "
                    "casi ammessi dal punto (n).3, per esempio il nome di un autore, designer o "
                    "artigiano, o il nome e i contatti di chi organizza un evento. Interessati: le "
                    "persone eventualmente nominate nelle schede prodotto o nelle pagine degli "
                    "eventi. Non sono trattati dati dei clienti né dati degli ordini."
                ),
                "en": (
                    "Product data (title, item code, attributes, the product supplier's text) and "
                    "texts of the Vendor's events (title, description, venue, times, page "
                    "content). They may contain personal data only in the cases allowed by point "
                    "(n).3, for example the name of an author, designer or craftsperson, or the "
                    "name and contact details of the person organising an event. Data subjects: "
                    "any persons named in the product listings or on the event pages. No customer "
                    "data or order data is processed."
                ),
                "de": (
                    "Produktdaten (Titel, Artikelnummer, Attribute, Text des Lieferanten des "
                    "Produkts) und Texte der Veranstaltungen des Verkäufers (Titel, Beschreibung, "
                    "Ort, Zeiten, Inhalte der Seite). Sie dürfen personenbezogene Daten nur in den "
                    "nach Punkt (n).3 zulässigen Fällen enthalten, zum Beispiel den Namen eines "
                    "Autors, Designers oder Handwerkers oder den Namen und die Kontaktdaten der "
                    "Person, die eine Veranstaltung organisiert. Betroffene Personen: die "
                    "gegebenenfalls auf den Produktseiten oder den Veranstaltungsseiten genannten "
                    "Personen. Kundendaten und Bestelldaten werden nicht verarbeitet."
                ),
                "fr": (
                    "Données produit (titre, référence de l'article, attributs, texte du "
                    "fournisseur du produit) et textes des événements du Vendeur (titre, "
                    "description, lieu, horaires, contenus de la page). Ces données et textes ne "
                    "peuvent contenir des données à caractère personnel que dans les cas admis par "
                    "le point (n).3, par exemple le nom d'un auteur, d'un designer ou d'un "
                    "artisan, ou le nom et les coordonnées de la personne qui organise un "
                    "événement. Personnes concernées : les personnes éventuellement nommées dans "
                    "les fiches produit ou dans les pages des événements. Aucune donnée client ni "
                    "aucune donnée de commande n'est traitée."
                ),
                "es": (
                    "Datos de producto (título, código de artículo, atributos, texto del proveedor "
                    "del producto) y textos de los eventos del Vendedor (título, descripción, "
                    "lugar, horarios, contenidos de la página). Solo pueden contener datos "
                    "personales en los casos admitidos por el punto (n).3, por ejemplo el nombre "
                    "de un autor, diseñador o artesano, o el nombre y los datos de contacto de "
                    "quien organiza un evento. Interesados: las personas que, en su caso, se "
                    "mencionen en las fichas de producto o en las páginas de los eventos. No se "
                    "tratan datos de clientes ni datos de pedidos."
                ),
            },
        ),
        Point(
            4,
            _annex_key("duration"),
            {
                "it": "Durata",
                "en": "Duration",
                "de": "Dauer",
                "fr": "Durée",
                "es": "Duración",
            },
            {
                "it": (
                    "Dall'accettazione della clausola (n) fino alla disattivazione della funzione "
                    "o alla cessazione del contratto. Alla fine la Piattaforma cancella la chiave "
                    "di accesso del Venditore e smette di inviare dati al fornitore. Le bozze e i "
                    "testi pubblicati restano nel catalogo del Venditore e nelle pagine degli "
                    "eventi, che ne resta titolare."
                ),
                "en": (
                    "From the acceptance of clause (n) until the feature is deactivated or the "
                    "contract ends. At the end, the Platform deletes the Vendor's access key and "
                    "stops sending data to the provider. The drafts and the published texts remain "
                    "in the Vendor's catalogue and on the event pages, and the Vendor remains "
                    "their controller."
                ),
                "de": (
                    "Von der Annahme der Klausel (n) bis zur Deaktivierung der Funktion oder zur "
                    "Beendigung des Vertrags. Am Ende löscht die Plattform den Zugangsschlüssel "
                    "des Verkäufers und sendet keine Daten mehr an den Anbieter. Die Entwürfe und "
                    "die veröffentlichten Texte bleiben im Katalog des Verkäufers und auf den "
                    "Veranstaltungsseiten; der Verkäufer bleibt für sie Verantwortlicher."
                ),
                "fr": (
                    "De l'acceptation de la clause (n) jusqu'à la désactivation de la fonction ou "
                    "à la cessation du contrat. À la fin, la Plateforme efface la clé d'accès du "
                    "Vendeur et cesse d'envoyer des données au fournisseur. Les brouillons et les "
                    "textes publiés restent dans le catalogue du Vendeur et dans les pages des "
                    "événements ; le Vendeur en demeure le responsable du traitement."
                ),
                "es": (
                    "Desde la aceptación de la cláusula (n) hasta la desactivación de la función o "
                    "la terminación del contrato. Al final, la Plataforma borra la clave de acceso "
                    "del Vendedor y deja de enviar datos al proveedor. Los borradores y los textos "
                    "publicados permanecen en el catálogo del Vendedor y en las páginas de los "
                    "eventos, y el Vendedor sigue siendo su responsable."
                ),
            },
        ),
        Point(
            5,
            _annex_key("instructions"),
            {
                "it": "Istruzioni",
                "en": "Instructions",
                "de": "Weisungen",
                "fr": "Instructions",
                "es": "Instrucciones",
            },
            {
                "it": (
                    "La Piattaforma tratta i dati solo su istruzione documentata del Venditore. "
                    "Sono istruzioni la scelta del fornitore, l'inserimento della chiave e ogni "
                    "richiesta di bozza fatta nell'area venditore. Se un'istruzione appare in "
                    "violazione del GDPR o di altre norme sulla protezione dei dati, la "
                    "Piattaforma ne informa subito il Venditore (art. 28 par. 3, ultimo comma)."
                ),
                "en": (
                    "The Platform processes the data only on documented instructions from the "
                    "Vendor. The choice of the provider, the entry of the key and each draft "
                    "request made in the vendor area are instructions. If an instruction appears "
                    "to infringe the GDPR or other data protection provisions, the Platform "
                    "immediately informs the Vendor (Article 28(3), last subparagraph)."
                ),
                "de": (
                    "Die Plattform verarbeitet die Daten nur auf dokumentierte Weisung des "
                    "Verkäufers. Weisungen sind die Wahl des Anbieters, die Eingabe des "
                    "Schlüssels und jede im Verkäuferbereich gestellte Anfrage nach einem "
                    "Entwurf. Erscheint eine Weisung als Verstoß gegen die DSGVO oder andere "
                    "Datenschutzvorschriften, informiert die Plattform den Verkäufer unverzüglich "
                    "(Art. 28 Abs. 3 letzter Unterabsatz)."
                ),
                "fr": (
                    "La Plateforme ne traite les données que sur instruction documentée du "
                    "Vendeur. Constituent des instructions le choix du fournisseur, la saisie de "
                    "la clé et toute demande de brouillon effectuée dans l'espace vendeur. Si "
                    "une instruction lui paraît constituer une violation du RGPD ou d'autres "
                    "dispositions relatives à la protection des données, la Plateforme en "
                    "informe immédiatement le Vendeur (article 28, paragraphe 3, dernier "
                    "alinéa)."
                ),
                "es": (
                    "La Plataforma trata los datos únicamente siguiendo instrucciones "
                    "documentadas del Vendedor. Son instrucciones la elección del proveedor, la "
                    "introducción de la clave y cada solicitud de borrador realizada en el área "
                    "de vendedor. Si una instrucción parece infringir el RGPD u otras normas de "
                    "protección de datos, la Plataforma informa de ello inmediatamente al "
                    "Vendedor (artículo 28, apartado 3, último párrafo)."
                ),
            },
        ),
        Point(
            6,
            _annex_key("confidentiality"),
            {
                "it": "Riservatezza",
                "en": "Confidentiality",
                "de": "Vertraulichkeit",
                "fr": "Confidentialité",
                "es": "Confidencialidad",
            },
            {
                "it": (
                    "Le persone autorizzate dalla Piattaforma a trattare i dati sono vincolate "
                    "alla riservatezza."
                ),
                "en": (
                    "The persons authorised by the Platform to process the data are bound by "
                    "confidentiality."
                ),
                "de": (
                    "Die von der Plattform zur Verarbeitung der Daten befugten Personen sind zur "
                    "Vertraulichkeit verpflichtet."
                ),
                "fr": (
                    "Les personnes autorisées par la Plateforme à traiter les données sont "
                    "tenues à la confidentialité."
                ),
                "es": (
                    "Las personas autorizadas por la Plataforma para tratar los datos están "
                    "sujetas a confidencialidad."
                ),
            },
        ),
        Point(
            7,
            _annex_key("security"),
            {
                "it": "Sicurezza",
                "en": "Security",
                "de": "Sicherheit",
                "fr": "Sécurité",
                "es": "Seguridad",
            },
            {
                "it": (
                    "La Piattaforma adotta misure adeguate ai sensi dell'art. 32 GDPR, tra cui:\n"
                    "- la chiave di accesso cifrata con una chiave dedicata;\n"
                    "- la chiave mai mostrata dopo il salvataggio e mai registrata nei log;\n"
                    "- l'uso della chiave limitato alle richieste del solo Venditore titolare;\n"
                    "- le connessioni cifrate verso il fornitore."
                ),
                "en": (
                    "The Platform takes appropriate measures within the meaning of Article 32 "
                    "GDPR, including:\n"
                    "- the access key encrypted with a dedicated key;\n"
                    "- the key never shown after it is saved and never recorded in logs;\n"
                    "- the use of the key limited solely to the requests of the Vendor that "
                    "holds it;\n"
                    "- encrypted connections to the provider."
                ),
                "de": (
                    "Die Plattform trifft geeignete Maßnahmen im Sinne von Art. 32 DSGVO, "
                    "darunter:\n"
                    "- Verschlüsselung des Zugangsschlüssels mit einem eigens dafür bestimmten "
                    "Schlüssel;\n"
                    "- keine Anzeige des Schlüssels nach dem Speichern und keine Erfassung in "
                    "Protokollen;\n"
                    "- Beschränkung der Verwendung des Schlüssels auf die Anfragen allein des "
                    "Verkäufers, dem er gehört;\n"
                    "- verschlüsselte Verbindungen zum Anbieter."
                ),
                "fr": (
                    "La Plateforme met en œuvre des mesures appropriées au sens de l'article 32 "
                    "du RGPD, notamment :\n"
                    "- la clé d'accès chiffrée au moyen d'une clé dédiée ;\n"
                    "- la clé jamais affichée après sa sauvegarde et jamais consignée dans les "
                    "journaux ;\n"
                    "- l'utilisation de la clé limitée aux demandes du seul Vendeur titulaire ;\n"
                    "- des connexions chiffrées vers le fournisseur."
                ),
                "es": (
                    "La Plataforma adopta medidas adecuadas en el sentido del artículo 32 del "
                    "RGPD, entre ellas:\n"
                    "- la clave de acceso cifrada con una clave específica;\n"
                    "- la clave que nunca se muestra después de guardarse y nunca se anota en "
                    "los registros;\n"
                    "- el uso de la clave limitado únicamente a las solicitudes del Vendedor "
                    "titular;\n"
                    "- las conexiones cifradas con el proveedor."
                ),
            },
        ),
        Point(
            8,
            _annex_key("sub_processors"),
            {
                "it": "Sub-responsabili",
                "en": "Sub-processors",
                "de": "Unterauftragsverarbeiter",
                "fr": "Sous-traitants ultérieurs",
                "es": "Subencargados",
            },
            {
                "it": (
                    "Il fornitore di IA scelto dal Venditore non è un sub-responsabile della "
                    "Piattaforma: agisce per conto del Venditore in base al contratto tra loro. "
                    "La Piattaforma può ricorrere al proprio fornitore di infrastruttura "
                    "(hosting), indicato nel registro pubblico dei sub-responsabili, come "
                    "sub-responsabile per conservare e trasmettere i dati. Il Venditore dà "
                    "un'autorizzazione generale. La Piattaforma comunica ogni modifica con un "
                    "preavviso di 30 giorni sullo stesso registro e per email; entro questo "
                    "termine il Venditore può opporsi disattivando la funzione. La Piattaforma "
                    "impone ai sub-responsabili gli stessi obblighi di questo allegato."
                ),
                "en": (
                    "The AI provider chosen by the Vendor is not a sub-processor of the "
                    "Platform: it acts on behalf of the Vendor under the contract between them. "
                    "The Platform may engage its own infrastructure (hosting) provider, listed "
                    "in the public register of sub-processors, as a sub-processor to store and "
                    "transmit the data. The Vendor gives a general authorisation. The Platform "
                    "gives notice of any change 30 days in advance in the same register and by "
                    "email; within this period the Vendor may object by deactivating the "
                    "feature. The Platform imposes on its sub-processors the same obligations as "
                    "this annex."
                ),
                "de": (
                    "Der vom Verkäufer gewählte KI-Anbieter ist kein Unterauftragsverarbeiter "
                    "der Plattform: Er handelt im Auftrag des Verkäufers auf Grundlage des "
                    "Vertrags zwischen ihnen. Die Plattform kann ihren eigenen "
                    "Infrastrukturanbieter (Hosting), der im öffentlichen Verzeichnis der "
                    "Unterauftragsverarbeiter aufgeführt ist, als Unterauftragsverarbeiter für "
                    "die Speicherung und Übermittlung der Daten einsetzen. Der Verkäufer erteilt "
                    "eine allgemeine Genehmigung. Die Plattform teilt jede Änderung mit einer "
                    "Frist von 30 Tagen im selben Verzeichnis und per E-Mail mit; innerhalb "
                    "dieser Frist kann der Verkäufer durch Deaktivierung der Funktion "
                    "widersprechen. Die Plattform erlegt den Unterauftragsverarbeitern dieselben "
                    "Pflichten wie in dieser Anlage auf."
                ),
                "fr": (
                    "Le fournisseur d'IA choisi par le Vendeur n'est pas un sous-traitant "
                    "ultérieur de la Plateforme : il agit pour le compte du Vendeur en vertu du "
                    "contrat qui les lie. La Plateforme peut recourir à son propre fournisseur "
                    "d'infrastructure (hébergement), indiqué dans le registre public des "
                    "sous-traitants ultérieurs, en tant que sous-traitant ultérieur pour "
                    "conserver et transmettre les données. Le Vendeur donne une autorisation "
                    "générale. La Plateforme communique toute modification avec un préavis de "
                    "30 jours dans ce même registre et par e-mail ; dans ce délai, le Vendeur "
                    "peut s'y opposer en désactivant la fonction. La Plateforme impose à ses "
                    "sous-traitants ultérieurs les mêmes obligations que celles de la présente "
                    "annexe."
                ),
                "es": (
                    "El proveedor de IA elegido por el Vendedor no es un subencargado de la "
                    "Plataforma: actúa por cuenta del Vendedor en virtud del contrato entre "
                    "ambos. La Plataforma puede recurrir a su propio proveedor de "
                    "infraestructura (alojamiento), indicado en el registro público de "
                    "subencargados, como subencargado para conservar y transmitir los datos. El "
                    "Vendedor otorga una autorización general. La Plataforma comunica cualquier "
                    "modificación con un preaviso de 30 días en el mismo registro y por correo "
                    "electrónico; dentro de este plazo, el Vendedor puede oponerse desactivando "
                    "la función. La Plataforma impone a los subencargados las mismas "
                    "obligaciones que el presente anexo."
                ),
            },
        ),
        Point(
            9,
            _annex_key("assistance"),
            {
                "it": "Assistenza",
                "en": "Assistance",
                "de": "Unterstützung",
                "fr": "Assistance",
                "es": "Asistencia",
            },
            {
                "it": (
                    "La Piattaforma assiste il Venditore, per quanto possibile e tenuto conto "
                    "della natura del trattamento:\n"
                    "- nel rispondere alle richieste degli interessati (artt. 15-22 GDPR);\n"
                    "- negli obblighi degli artt. 32-36 GDPR."
                ),
                "en": (
                    "The Platform assists the Vendor, insofar as possible and taking into "
                    "account the nature of the processing:\n"
                    "- in responding to requests from data subjects (Articles 15-22 GDPR);\n"
                    "- with the obligations of Articles 32-36 GDPR."
                ),
                "de": (
                    "Die Plattform unterstützt den Verkäufer, soweit möglich und unter "
                    "Berücksichtigung der Art der Verarbeitung:\n"
                    "- bei der Beantwortung von Anträgen betroffener Personen (Art. 15-22 "
                    "DSGVO);\n"
                    "- bei den Pflichten nach Art. 32-36 DSGVO."
                ),
                "fr": (
                    "La Plateforme aide le Vendeur, dans la mesure du possible et compte tenu de "
                    "la nature du traitement :\n"
                    "- à répondre aux demandes des personnes concernées (articles 15-22 du "
                    "RGPD) ;\n"
                    "- à respecter les obligations des articles 32-36 du RGPD."
                ),
                "es": (
                    "La Plataforma asiste al Vendedor, en la medida de lo posible y teniendo en "
                    "cuenta la naturaleza del tratamiento:\n"
                    "- en la respuesta a las solicitudes de los interesados (artículos 15-22 del "
                    "RGPD);\n"
                    "- en el cumplimiento de las obligaciones de los artículos 32-36 del RGPD."
                ),
            },
        ),
        Point(
            10,
            _annex_key("data_breaches"),
            {
                "it": "Violazioni dei dati",
                "en": "Data breaches",
                "de": "Datenschutzverletzungen",
                "fr": "Violations de données",
                "es": "Violaciones de datos",
            },
            {
                "it": (
                    "La Piattaforma informa il Venditore senza ingiustificato ritardo dopo "
                    "essere venuta a conoscenza di una violazione dei dati trattati in base a "
                    "questo allegato (art. 33 par. 2 GDPR)."
                ),
                "en": (
                    "The Platform informs the Vendor without undue delay after becoming aware "
                    "of a breach of the data processed under this annex (Article 33(2) GDPR)."
                ),
                "de": (
                    "Die Plattform informiert den Verkäufer unverzüglich, nachdem ihr eine "
                    "Verletzung des Schutzes der nach dieser Anlage verarbeiteten Daten bekannt "
                    "geworden ist (Art. 33 Abs. 2 DSGVO)."
                ),
                "fr": (
                    "La Plateforme informe le Vendeur dans les meilleurs délais après avoir pris "
                    "connaissance d'une violation des données traitées en vertu de la présente "
                    "annexe (article 33, paragraphe 2, du RGPD)."
                ),
                "es": (
                    "La Plataforma informa al Vendedor sin dilación indebida después de tener "
                    "conocimiento de una violación de los datos tratados en virtud del presente "
                    "anexo (artículo 33, apartado 2, del RGPD)."
                ),
            },
        ),
        Point(
            11,
            _annex_key("deletion"),
            {
                "it": "Cancellazione",
                "en": "Deletion",
                "de": "Löschung",
                "fr": "Effacement",
                "es": "Supresión",
            },
            {
                "it": (
                    "Alla fine del trattamento la Piattaforma cancella la chiave di accesso e non "
                    "conserva copie dei dati inviati al fornitore oltre quelle che restano nel "
                    "catalogo del Venditore e nelle pagine degli eventi e nell'archivio delle "
                    "versioni dei testi, conservato per la durata del contratto nell'ambito del "
                    "servizio di gestione del catalogo."
                ),
                "en": (
                    "At the end of the processing, the Platform deletes the access key and keeps "
                    "no copies of the data sent to the provider other than those that remain in "
                    "the Vendor's catalogue, on the event pages and in the archive of text "
                    "versions, kept for the term of the contract as part of the catalogue "
                    "management service."
                ),
                "de": (
                    "Am Ende der Verarbeitung löscht die Plattform den Zugangsschlüssel und "
                    "bewahrt keine Kopien der an den Anbieter gesendeten Daten auf, außer "
                    "denjenigen, die im Katalog des Verkäufers, auf den Veranstaltungsseiten und "
                    "im Archiv der Textversionen verbleiben, das für die Dauer des Vertrags im "
                    "Rahmen des Dienstes zur Katalogverwaltung aufbewahrt wird."
                ),
                "fr": (
                    "À la fin du traitement, la Plateforme efface la clé d'accès et ne conserve "
                    "aucune copie des données envoyées au fournisseur en dehors de celles qui "
                    "restent dans le catalogue du Vendeur, dans les pages des événements et dans "
                    "l'archive des versions des textes, conservée pendant la durée du contrat dans "
                    "le cadre du service de gestion du catalogue."
                ),
                "es": (
                    "Al final del tratamiento, la Plataforma borra la clave de acceso y no "
                    "conserva copias de los datos enviados al proveedor distintas de las que "
                    "permanecen en el catálogo del Vendedor, en las páginas de los eventos y en el "
                    "archivo de versiones de los textos, conservado durante la vigencia del "
                    "contrato en el marco del servicio de gestión del catálogo."
                ),
            },
        ),
        Point(
            12,
            _annex_key("audits"),
            {
                "it": "Verifiche",
                "en": "Audits",
                "de": "Überprüfungen",
                "fr": "Audits",
                "es": "Auditorías",
            },
            {
                "it": (
                    "La Piattaforma mette a disposizione del Venditore le informazioni "
                    "necessarie a dimostrare il rispetto di questo allegato e consente "
                    "verifiche, anche tramite un revisore incaricato dal Venditore, con un "
                    "preavviso ragionevole e a spese del Venditore."
                ),
                "en": (
                    "The Platform makes available to the Vendor the information necessary to "
                    "demonstrate compliance with this annex and allows audits, including by an "
                    "auditor appointed by the Vendor, with reasonable notice and at the "
                    "Vendor's expense."
                ),
                "de": (
                    "Die Plattform stellt dem Verkäufer die Informationen zur Verfügung, die zum "
                    "Nachweis der Einhaltung dieser Anlage erforderlich sind, und ermöglicht "
                    "Überprüfungen, auch durch einen vom Verkäufer beauftragten Prüfer, mit "
                    "angemessener Vorankündigung und auf Kosten des Verkäufers."
                ),
                "fr": (
                    "La Plateforme met à la disposition du Vendeur les informations nécessaires "
                    "pour démontrer le respect de la présente annexe et permet des audits, y "
                    "compris par un auditeur mandaté par le Vendeur, moyennant un préavis "
                    "raisonnable et aux frais du Vendeur."
                ),
                "es": (
                    "La Plataforma pone a disposición del Vendedor la información necesaria "
                    "para demostrar el cumplimiento del presente anexo y permite auditorías, "
                    "también a través de un auditor designado por el Vendedor, con un preaviso "
                    "razonable y a cargo del Vendedor."
                ),
            },
        ),
    ),
)
