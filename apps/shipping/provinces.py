"""Which provinces a postcode can belong to (ORD.42). Pure data and functions, no Django.

The shipping price follows where the parcel goes, so the postcode rules: a province code the
postcode contradicts is refused at checkout and never used to match a zone or a special area.

Slice 1 knows Italy only. An Italian postcode (CAP) is five digits; its first two digits are the
postal area of a historical province, which the newer provinces were carved out of (Monza from
Milan, Fermo from Ascoli...). The table maps each prefix to the provinces whose towns use it, and
a five-digit exception covers a town whose old postcode may still be in stored addresses. Sardinia
reorganised its provinces several times (2005, 2016, 2025), so every Sardinian code is accepted on
every Sardinian prefix: the island is what matters for shipping. Public postal data, a small
in-code table rather than a per-town dataset; a missing entry only means "no check".

Towns that changed province (sources: it.wikipedia.org articles of the towns, read 2026-12-01,
citing the transfer laws; to re-check against the Poste Italiane CAP list):
- Alta Valmarecchia, Pesaro e Urbino -> Rimini: seven towns in 2009 (law 117/2009), Montecopiolo
  and Sassofeltrio in 2021 (law 84/2021). Their new postcodes are 478xx (prefix 47, already RN);
  their old 610xx ones may still be written, so the prefix 61 accepts RN as well as PU.
- Sappada, Belluno -> Udine in 2017 (law 182/2017): now 33012 (prefix 33, UD), formerly 32047.

Towns whose postcode belongs to a neighbouring province's postal area (found 2026-12-07 by
checking every municipality of an ISTAT-derived list against an open CAP dataset):
- Massimino (SV), 12071; Briga Alta (CN), 18025; Torre de' Busi (BG since 2018, before LC), 23806.

A gap is fixed with a one-line change here (`IT_BY_PREFIX` or `IT_EXCEPTIONS`); until then the
customer can confirm the address as written and the seller quotes the shipping (ORD.42).
"""

from typing import Final

# Official province codes, current and former (Sardinia), as `apps.vendors.engine` lists them;
# repeated here because shipping does not import vendors (spec 01 graph). A guard test keeps them
# equal.
IT_PROVINCE_CODES: Final = frozenset(
    """
    AG AL AN AO AP AQ AR AT AV BA BG BI BL BN BO BR BS BT BZ CA CB CE CH CL CN CO CR CS CT CZ
    EN FC FE FG FI FM FR GE GO GR IM IS KR LC LE LI LO LT LU MB MC ME MI MN MO MS MT NA NO NU
    OR PA PC PD PE PG PI PN PO PR PT PU PV PZ RA RC RE RG RI RM RN RO SA SI SO SP SR SS SU SV
    TA TE TN TO TP TR TS TV UD VA VB VC VE VI VR VT VV
    CI OG OT VS
    """.split()  # noqa: SIM905 - compact, reviewable table
)

_SARDINIA: Final = frozenset({"CA", "CI", "NU", "OG", "OR", "OT", "SS", "SU", "VS"})


def _table(text: str) -> dict[str, frozenset[str]]:
    rows = (line.split() for line in text.strip().splitlines())
    return {prefix: frozenset(codes) for prefix, *codes in rows}


# Two-digit CAP prefix -> the provinces whose towns use it.
IT_BY_PREFIX: Final = {
    **_table(
        """
        00 RM
        01 VT
        02 RI
        03 FR
        04 LT
        05 TR
        06 PG
        10 TO
        11 AO
        12 CN
        13 VC BI
        14 AT
        15 AL
        16 GE
        17 SV
        18 IM
        19 SP
        20 MI MB
        21 VA
        22 CO
        23 SO LC
        24 BG
        25 BS
        26 CR LO
        27 PV
        28 NO VB
        29 PC
        30 VE
        31 TV
        32 BL
        33 UD PN
        34 TS GO
        35 PD
        36 VI
        37 VR
        38 TN
        39 BZ
        40 BO
        41 MO
        42 RE
        43 PR
        44 FE
        45 RO
        46 MN
        47 FC RN
        48 RA
        50 FI
        51 PT
        52 AR
        53 SI
        54 MS
        55 LU
        56 PI
        57 LI
        58 GR
        59 PO
        60 AN
        61 PU RN
        62 MC
        63 AP FM
        64 TE
        65 PE
        66 CH
        67 AQ
        70 BA
        71 FG
        72 BR
        73 LE
        74 TA
        75 MT
        76 BT
        80 NA
        81 CE
        82 BN
        83 AV
        84 SA
        85 PZ
        86 CB IS
        87 CS
        88 CZ KR
        89 RC VV
        90 PA
        91 TP
        92 AG
        93 CL
        94 EN
        95 CT
        96 SR
        97 RG
        98 ME
        """
    ),
    "07": _SARDINIA,
    "08": _SARDINIA,
    "09": _SARDINIA,
}

# Old postcodes of towns that moved to another province: both provinces stay valid (addresses
# written before the move or before the new postcode).
IT_EXCEPTIONS: Final = _table(
    """
    32047 BL UD
    12071 CN SV
    18025 IM CN
    23806 LC SO BG
    """
)


def _italy(postcode: str) -> frozenset[str] | None:
    code = postcode.replace(" ", "")
    if len(code) != 5 or not (code.isascii() and code.isdigit()):
        return None
    return IT_EXCEPTIONS.get(code) or IT_BY_PREFIX.get(code[:2])


ITALY: Final = "IT"  # country-literal: Italian postal codes of delivery addresses

_TABLES: Final = {ITALY: _italy}
_KNOWN: Final = {ITALY: IT_PROVINCE_CODES}


def provinces_for(country: str, postcode: str) -> frozenset[str] | None:
    """The province codes `postcode` can belong to in `country`, or None when the platform does
    not know (a country without a table, a malformed postcode, an unused prefix)."""
    lookup = _TABLES.get(country.strip().upper())
    return lookup(postcode.strip()) if lookup is not None else None


def province_code(country: str, state: str) -> str:
    """`state` as a province code of `country` (`ss`, `IT-SS` -> `SS`), or "" when it is not one
    of the codes the platform knows there (a name like "Milano", another country's code)."""
    country = country.strip().upper()
    code = state.strip().upper()
    if code.startswith(f"{country}-"):
        code = code[len(country) + 1 :]
    return code if code in _KNOWN.get(country, frozenset()) else ""


def contradicts(country: str, postcode: str, state: str) -> bool:
    """True when `state` is a known province code of `country` and `postcode` cannot belong to it.
    Unknown data never contradicts: the postcode rules and the province is informative."""
    code = province_code(country, state)
    if not code:
        return False
    allowed = provinces_for(country, postcode)
    return allowed is not None and code not in allowed
