"""Extract cross-references from a parsed Nova Scotia statute.

The Legislature's pages carry no tagged references, so these are
pattern extractions from the text, the same position as the Ontario
and Saskatchewan builds. Three classes, matching `NsLaw.Basic`:

    internal   "Section 12", "subsection 4(2)", "Sections 5 to 9":
               a section of the same statute
    external   an italicised Act name: another statute
    defRefs    'the definition of "owner"': a term defined here

What is deliberately not extracted:

- a bare "subsection (2)" or "clause (a)", which points inside the
  citing section and names no section;
- "Section 5 of the Assessment Act" and the like, which point into
  another statute (the Act name is recorded as an external reference);
- Act names that are not italicised in the source;
- federal Acts marked "(Canada)";
- lower-case "section 12": Nova Scotia writes its own Sections with a
  capital, and the lower-case form is how it cites federal Acts;
- the items of a list opened by words such as "the following provisions
  of the Criminal Code (Canada):";
- anything in an editorial repeal note, a marginal header or a centred
  heading;
- section numbers cited inside a section that amends another enactment
  ("Chapter 12 of the Acts of 2001 is amended by ...").

Extraction precision is measured, not assumed: see
`results/precision-sample.csv`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from nsparse import EM_CLOSE, EM_OPEN, Paragraph, Statute

_LABEL = r"\d+[A-Z]{0,2}(?:\.\d+)?"
_ITEM = rf"{_LABEL}(?:\([0-9A-Za-z.]+\))*"
_INTERNAL = re.compile(
    rf"\b(?P<word>[Ss]ections?|[Ss]ubsections?|[Cc]lauses?|[Ss]ubclauses?|[Pp]aragraphs?)\s+"
    rf"(?P<items>{_ITEM}(?:\s*(?:,|,?\s*and|,?\s*or|to)\s+{_ITEM})*)"
)
_ITEM_LABEL = re.compile(rf"({_LABEL})(?:\([0-9A-Za-z.]+\))*")
# What follows a citation when it points into some other enactment.
_FOREIGN_TAIL = re.compile(
    rf"^\s*,?\s*(?:of|in|under|to)\s+(?:the\s*|that\s+|the\s+said\s+|the\s+former\s+|"
    rf"such\s+)?(?:{re.escape(EM_OPEN)}|{re.escape(EM_CLOSE)}|"
    # Capitalised as names are: "pursuant to clause 26(1)(b) to act as ..." is no Act.
    rf"(?-i:Act\b(?!\s+is)|Chapter\b|Schedule\b|Rule\b|Code\b|Charter\b|Constitution\b|Accord\b|Convention\b)|"
    rf"the\s+Revised\s+Statutes|the\s+Acts\s+of|the\s+Statutes\s+of|"
    rf"articles\b|by-laws?\b|regulations\b|agreement\b)",
    re.I,
)
# What may sit between a citation and the words that say whose it is:
# "subsections 79(1) and (2) of the ...".
_TAIL_SKIP = re.compile(
    r"^(?:\s*\[[^\]]{0,40}\])?"  # an editor's correction: "320.8 [320.28]"
    r"(?:\s*(?:,?\s*and\b|,?\s*or\b|,?\s*except\b|,|\bto\b|-)?\s*(?:\d+[A-Z]{0,2}(?:\.\d+)?)?(?:\([0-9A-Za-z.]+\))+)*"
)
# What may sit between two citations of one list: "Section 39 and clause
# 40(b) of the ..." names two provisions of the same other Act.
_CHAIN_GAP = re.compile(
    r"^(?:\s|,|\band\b|\bor\b|\bto\b|\bof\b|\([0-9A-Za-z.]+\)|"
    r"[Ss]ubsections?|[Cc]lauses?|[Ss]ubclauses?|[Pp]aragraphs?|[Ss]ections?)*$"
)
# "Section 5 of the Widget Inspection Act", where the name is not italicised.
_NAMED_ACT_TAIL = re.compile(
    r"^\s*,?\s*(?:of|in|under|to)\s+(?:the|that|a|an|any)\s+(?:federal\s+|former\s+|said\s+)?"
    r"(?:[A-Z][\w'\u2019-]*,?\s+(?:(?:of|and|for|the|in|on|to)\s+)*){0,10}?(?:Act|Code)\b"
)
# "any of the following provisions of the [Criminal Code] (Canada):" opens a
# list whose items cite that other Act.
# "any of the following provisions of the [Criminal Code] (Canada):" opens
# a list of that Act's sections. A list that merely follows a named Act does not.
_FOREIGN_LIST = re.compile(
    rf"\b(?:provisions?|sections?|offences?)\s+(?:of|in|under)\s+(?:the\s+)?{re.escape(EM_OPEN)}[^{re.escape(EM_CLOSE)}]*"
    rf"{re.escape(EM_CLOSE)}(?:\s*\(Canada\))?[^.;]{{0,60}}[:\u2014-]\s*$",
    re.I,
)
_RANK = {"section": 0, "ss": 1, "cl": 2, "scl": 3, "p": 4}
# A section that amends some other enactment cites that enactment's sections.
_AMENDING = re.compile(
    r"\bChapter\s+\d+[A-Z]?\s+of\s+the\s+(?:Revised\s+Statutes|Acts\s+of)\b.{0,300}?"
    r"\b(?:is|are)\s+(?:further\s+|hereby\s+)?(?:amended|repealed)\b",
    re.I | re.S,
)
_THAT_ACT_TAIL = re.compile(r"^\s*,?\s*(?:of|in|under)\s+(?:that|the\s+said|the\s+former|such)\s+Act\b", re.I)
_EM_SPAN = re.compile(rf"{re.escape(EM_OPEN)}([^{re.escape(EM_CLOSE)}]{{3,200}}){re.escape(EM_CLOSE)}")
_ACT_NAME = re.compile(r"\b(?:Act|Code|Charter)(?:,\s*\d{4})?$")
_FEDERAL_TAIL = re.compile(r"^\s*\(?\s*(?:\(Canada\)|Canada\)|of\s+Canada\b)", re.I)
_DEF_REF = re.compile(r'definition\s+of\s+["“]([^"”]{1,120})["”]')
_WS = re.compile(r"\s+")
# An editorial note such as "PART XI (Sections 108 and 109) [repealed 1998,
# c. 18, s. 545.]" names sections that are gone; it is not a reference.
_REPEAL_NOTE = re.compile(rf"{re.escape(EM_OPEN)}\s*(?:repealed|rep\.)", re.I)


_BRACKETED = re.compile(r"\s*\[\s*([^\]]*?)\s*\]\s*")


def readings(name: str) -> list[str]:
    """Ways to read a name that carries an editor's bracket.

    "Asssessment [Assessment] Act" corrects a word; "Accord [Implementation]
    Act" supplies one. Both readings are returned, the supplied-word one
    first. A name with no bracket is returned as it is.
    """
    name = name or ""
    if "[" not in name:
        return [name]
    inserted = _WS.sub(" ", _BRACKETED.sub(r" \1 ", name)).strip()
    replaced = _WS.sub(" ", re.sub(r"\S+\s*\[\s*([^\]]*?)\s*\]\s*", r"\1 ", name)).strip()
    return [inserted, replaced]


def normalise_title(name: str) -> str:
    """Key used to match a cited Act name to the statute list."""
    text = _WS.sub(" ", name or "").strip().strip(".,;:").lower()
    text = text.replace("’", "'")
    if text.startswith("the "):
        text = text[4:]
    return text


@dataclass
class Refs:
    internal: list[tuple[str, str]] = field(default_factory=list)  # (site, section label)
    external: list[tuple[str, str]] = field(default_factory=list)  # (site, Act name as written)
    def_refs: list[tuple[str, str]] = field(default_factory=list)  # (site, term)
    federal: int = 0  # Act names marked "(Canada)", counted and not checked


def _is_foreign(tail: str) -> bool:
    tail = tail[_TAIL_SKIP.match(tail).end():]
    return bool(_FOREIGN_TAIL.match(tail) or _THAT_ACT_TAIL.match(tail) or _NAMED_ACT_TAIL.match(tail))


def _internal_in(paragraph: Paragraph) -> list[tuple[str, str]]:
    text = paragraph.text
    matches = list(_INTERNAL.finditer(text))
    foreign = [False] * len(matches)
    for n in range(len(matches) - 1, -1, -1):
        if _is_foreign(text[matches[n].end():]):
            foreign[n] = True
        elif n + 1 < len(matches) and foreign[n + 1]:
            foreign[n] = bool(_CHAIN_GAP.match(text[matches[n].end():matches[n + 1].start()]))
    labels = [[item.group(1) for item in _ITEM_LABEL.finditer(m.group("items"))] for m in matches]
    # Once a paragraph cites Section 118 of another Act, "paragraph 118(4)(c)"
    # later in it is that Act's too.
    theirs = {label for own, other_act in zip(labels, foreign) if other_act for label in own}
    found: list[tuple[str, str]] = []
    for match, own, other_act in zip(matches, labels, foreign):
        if other_act or match.group("word").startswith("section"):  # lower-case "section" is federal style
            continue
        says_own = re.match(r"\s*of\s+this\s+Act\b", text[match.end():])
        if theirs and set(own) <= theirs and not says_own:
            continue
        # No Nova Scotia statute numbers a Section "320.27"; that is federal numbering.
        found.extend((paragraph.site, label) for label in own if "." not in label)
    return found


def _external_in(paragraph: Paragraph) -> tuple[list[tuple[str, str]], int]:
    found: list[tuple[str, str]] = []
    federal = 0
    text = paragraph.text
    for match in _EM_SPAN.finditer(text):
        name = _WS.sub(" ", match.group(1)).strip().strip(".,;:")
        if not _ACT_NAME.search(name):
            continue
        if _FEDERAL_TAIL.match(text[match.end():]):
            federal += 1
            continue
        found.append((paragraph.site, name))
    return found, federal


def extract(statute: Statute) -> Refs:
    refs = Refs()
    amending = {p.site for p in statute.paragraphs if _AMENDING.search(p.text)}
    foreign_rank: int | None = None  # set while inside a list that cites another Act
    for paragraph in statute.paragraphs:
        if paragraph.heading or _REPEAL_NOTE.search(paragraph.text) or paragraph.text.startswith("NOTE"):
            continue
        rank = _RANK.get(paragraph.kind)
        if foreign_rank is not None and rank is not None and rank <= foreign_rank:
            foreign_rank = None
        if paragraph.site not in amending and foreign_rank is None:
            refs.internal.extend(_internal_in(paragraph))
        if foreign_rank is None and rank is not None and _FOREIGN_LIST.search(paragraph.text):
            foreign_rank = rank
        external, federal = _external_in(paragraph)
        refs.external.extend(external)
        refs.federal += federal
        for match in _DEF_REF.finditer(paragraph.text):
            if not _defined_elsewhere(paragraph.text[match.end():]):
                refs.def_refs.append((paragraph.site, _WS.sub(" ", match.group(1)).strip()))
    return refs


def _defined_elsewhere(tail: str) -> bool:
    """Whether 'the definition of "x"' goes on to place it in another Act:
    '... in the [Cog Act]', '... in subsection 127(9) of the Federal Act'."""
    if _is_foreign(tail):
        return True
    located = re.match(r"\s*(?:in|of|under|within)\s+", tail)
    if not located:
        return False
    cited = _INTERNAL.match(tail, located.end())
    return bool(cited and _is_foreign(tail[cited.end():]))


# ---- describing a fault ---------------------------------------------------

_COMMENCEMENT = re.compile(
    r"\bcomes? into force\b|\bcoming into force\b|\b(?:has|have) effect\b"
)
_REPEAL_PROVISION = re.compile(r"\b(?:is|are) (?:hereby )?repealed\b")
_FORM_RANK = {"single": 0, "list": 1, "range": 2}


def citation_form(text: str, label: str) -> str | None:
    """How a paragraph cites a Section label: alone ("single"), among
    others ("list"), or as an end of a run, "37 to 49" ("range"). None if
    it does not cite it. With several citations the most direct one wins."""
    found: list[str] = []
    for match in _INTERNAL.finditer(text or ""):
        items = match.group("items")
        labels = [item.group(1) for item in _ITEM_LABEL.finditer(items)]
        if label not in labels:
            continue
        at = re.escape(label)
        if re.search(rf"\bto\s+{at}(?![\w.])|(?<![\w.]){at}(?:\([0-9A-Za-z.]+\))*\s+to\b", items):
            found.append("range")
        else:
            found.append("list" if len(set(labels)) > 1 else "single")
    return min(found, key=_FORM_RANK.__getitem__) if found else None


def describe_internal(texts: list[str], label: str) -> tuple[str, str]:
    """(form, provision) for a cited label over the paragraphs of one
    Section. provision is "commencement" when every paragraph citing it
    is a commencement or transitional one, else "operative"."""
    forms = [(citation_form(text, label), text) for text in texts]
    citing = [(form, text) for form, text in forms if form]
    if not citing:
        return "", ""
    form = min((f for f, _ in citing), key=_FORM_RANK.__getitem__)
    spent = all(_COMMENCEMENT.search(text) for _, text in citing)
    return form, "commencement" if spent else "operative"


def names_in_repeal_provision(texts: list[str], name: str) -> bool:
    """Whether every paragraph naming an Act is the provision repealing it."""
    naming = [text for text in texts if name and name in text]
    return bool(naming) and all(_REPEAL_PROVISION.search(text) for text in naming)
