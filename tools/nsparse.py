"""Parse one consolidated Nova Scotia statute page into structure.

The Legislature's pages are hand-kept HTML with a steady shape:

    <P><strong>Header</strong>          a section header (not part of the Act)
    <P><b>4 (1)</b> text                Section 4, subsection (1)

Older pages vary: <STRONG> for <b>; the bold opened in the header above
the number ("<b>Header<p>4 </b>text"); or, on pages exported from
FrameMaker, a number set off by tabs with no bold at all.
    <P><b>(2)</b> text                  subsection (2)
    <P>(a) text                         clause (a)
    <P>(i) text                         subclause (i)
    <P>(A) text                         paragraph (A)
    <font size="-2">R.S., c. 46, s. 2.</font>   source note after a section

This module keeps the structure (labels, subdivisions, defined terms)
and hands the reference extractor each paragraph's plain text with the
italic spans marked. It keeps none of the wording in its output.

Subdivision kinds follow the federal and Ontario builds, using Nova
Scotia's own names for the levels:

    ss   subsection   (1)
    cl   clause       (a)
    scl  subclause    (i)
    p    paragraph    (A)
    def  a defined term
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

# Italic spans are kept through tag stripping with these marks, because
# the drafting style italicises the names of Acts.
EM_OPEN = "⟦"
EM_CLOSE = "⟧"

_COMMENT = re.compile(r"<!--.*?-->", re.S)
# Source notes ("R.S., c. 46, s. 2; 2005, c. 47, s. 1.") sit in small type.
_SOURCE_NOTE = re.compile(
    r'<font\b[^>]*size\s*=\s*"?-[12]"?[^>]*>.*?</font[^>]*>'
    r'|<em\b[^>]*class\s*=\s*"?citation"?[^>]*>.*?</em\s*>',
    re.I | re.S,
)
_PARA_SPLIT = re.compile(r"<(p|h[1-6])\b[^>]*>", re.I)
_EM = re.compile(r"<(em|i)\b[^>]*>(.*?)</\1\s*>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_TITLE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.I | re.S)
_WS = re.compile(r"[\s ]+")

_LABEL = r"\d+[A-Z]{0,2}(?:\.\d+)?"
_BOLD = r"(?:b|strong)"
_JUNK = r"(?:\s|&nbsp;|<a\b[^>]*>|</a>)*"
_SP = r"(?:\s|&nbsp;)*"
_OPEN = rf"<{_BOLD}\b[^>]*>"
_CLOSE = rf"</{_BOLD}\s*>"
# A section starts with its number, then optionally "(1)". The pages mark
# the number in three ways: bold ("<b>4 (1)</b>"), bold opened in the
# header above it ("4 </b>"), or, on pages exported from FrameMaker, not
# bold at all but set off by a tab.
_SECTION = re.compile(
    rf"^{_JUNK}\[?(?P<o1>{_OPEN})?{_JUNK}(?P<label>(?-i:{_LABEL}))(?P<gap>{_SP})(?P<c1>{_CLOSE})?\]?{_SP}"
    rf"(?:{_OPEN})?{_SP}(?:\((?P<ss>(?-i:\d+[A-Z]{{0,2}}|l))\))?{_SP}(?P<c2>{_CLOSE})?",
    re.I,
)
_SUBSECTION = re.compile(
    rf"^{_JUNK}(?:{_OPEN})?{_JUNK}\((?P<ss>\d+[A-Za-z]{{0,2}})\)(?P<gap>{_SP})(?P<close>{_CLOSE})?",
    re.I,
)
# After a section number, more numbers in bold: "11, 12 and 12A repealed",
# "38 to 45 amendments". One paragraph then stands for several Sections.
_MORE_LABELS = re.compile(
    rf"{_SP}(?P<join>,|,?{_SP}and|to){_SP}{_OPEN}{_SP}(?P<label>(?-i:{_LABEL})){_SP}{_CLOSE}", re.I
)
# The same run with no bold at all, on pages exported from FrameMaker:
# "14 and 15 amendments".
_MORE_PLAIN = re.compile(
    rf"{_SP}(?P<join>and|to){_SP}(?P<label>(?-i:{_LABEL}))(?={_SP}(?:<[^>]+>{_SP})*(?:amendments?|repealed)\b)", re.I
)
# A repeal provision set in bold from its number to its full stop:
# "<b>105 Subsection 80A(2) is repealed.</b>"
_BOLD_SENTENCE = re.compile(
    rf"[^<]*(?:<(?:em|i)\b[^>]*>[^<]*</(?:em|i)\s*>[^<]*)*\.{_SP}(?:{_CLOSE}|</p\s*>|$)", re.I
)
# "PART I (Sections 2 to 49) [repealed 2002, c. 31, s. 13.]"
_PART_REPEAL = re.compile(
    rf"\(Sections?\s+(?P<first>{_LABEL})(?:\s+(?P<join>to|and)\s+(?P<last>{_LABEL}))?\s*\)\s*{EM_OPEN}?\s*repealed"
)
# Struck-through text is an editor's deletion; what replaces it follows
# in square brackets: "<s>87A</s>[88A]".
_STRUCK = re.compile(r"<(s|strike)\s*>.*?</\1\s*>|<(?:b|strong)>\s*</(?:b|strong)>", re.I | re.S)
_UNCLOSED_BOLD = re.compile(rf"^\s*{_OPEN}[^<]*$", re.I)
_LEADING_NUMBER = re.compile(r"\d+")
# A paragraph that is bold or centred from end to end is a heading.
_HEADING = re.compile(
    r"^\s*(?:<a\b[^>]*>\s*</a>\s*)*<(b|strong|center)\b[^>]*>.*</\1\s*>\s*(?:</p\s*>)?\s*$",
    re.I | re.S,
)
_LOWER_ITEM = re.compile(r"^\(([a-z]{1,4})\)(?:\s|$)")
_UPPER_ITEM = re.compile(r"^\(([A-Z]{1,3})\)(?:\s|$)")
_SCHEDULE = re.compile(r"^(?:FIRST |SECOND |THIRD |FOURTH |FIFTH )?SCHEDULE\b[ A-Z0-9\"]{0,40}$")
_CHAPTER = re.compile(
    r"(?P<sch>SCHEDULE(?:\s+[A-Z])?\s+(?:OF|TO)\s+)?CHAPTER\s+(?P<number>[0-9A-Z-]+)"
    r"(?:\s*\(\s*(?P<supp>\d{4})\s+SUPPLEMENT\s*\))?\s+OF\s+(?:THE\s+)+"
    r"(?P<series>REVISED\s+STATUTES|ACTS\s+OF|(?=\d{4}))\s*,?\s*(?P<year>\d{4}(?:-\d{2,4})?)"
    r"(?:\s*\(\s*(?P<session>\d)\w{2}\s+SESSION\s*\))?",
    re.I,
)
_QUOTED_TERM = re.compile(r'^["“]([^"”]{1,120})["”]')
_TERM_JOIN = re.compile(r"^\s*(?:,|or|and)\s+")
_DEF_VERB = re.compile(
    r"^\s*,?\s*(?:means|includes|has the|does not include|in relation to|"
    r"when used|with respect to|or any|, |(?:to|of|for) (?:a|an|the) [a-z -]{1,30} means\b)",
    re.I,
)
_ROMAN = re.compile(r"^(?=[ivxlc])(x{0,3})(ix|iv|v?i{0,3})$")


@dataclass
class Section:
    ctx: str
    label: str
    subs: list[str] = field(default_factory=list)


@dataclass
class Paragraph:
    """Plain text of one paragraph and the section it belongs to."""

    site: str  # "ctx:label", or "frontmatter" before the first section
    text: str
    heading: bool = False  # a marginal header or centred heading, not enacted text
    kind: str = "other"  # "section", "ss", "cl", "scl", "p", or "other"


@dataclass
class Statute:
    title: str
    citation: str  # for example "R.S. 1989, c. 46" or "2017, c. 2"; "" if not found
    sections: list[Section]
    defs: list[str]
    paragraphs: list[Paragraph]
    schedules: int
    duplicate_labels: list[str]
    repealed: list[str] = field(default_factory=list)  # "ctx:label" of Sections marked repealed
    # (ctx, first, last) of each "8 to 21C repealed" run, which also covers 14A
    repealed_spans: list[tuple[str, str, str]] = field(default_factory=list)


def plain(fragment: str) -> str:
    """Tag-free text of an HTML fragment, italic spans marked."""
    fragment = re.sub(r"&lsqb;", "[", re.sub(r"&rsqb;", "]", fragment or ""))
    marked = _EM.sub(lambda m: f"{EM_OPEN}{m.group(2)}{EM_CLOSE}", fragment)
    marked = re.sub(rf"{EM_CLOSE}(\s*){EM_OPEN}", r"\1", marked)  # one name set in two italic spans
    # ... or broken by an editor's bracket: "[Asssessment] [[Assessment]] [Act]"
    marked = re.sub(rf"{EM_CLOSE}(\s*)\[{EM_OPEN}([^\]{EM_CLOSE}]*){EM_CLOSE}\](\s*){EM_OPEN}", r"\1[\2]\3", marked)
    # ... or opened by one, the struck first word being gone: "[[Assessment]] [Act]"
    marked = re.sub(rf"\[{EM_OPEN}([^\]{EM_CLOSE}]*){EM_CLOSE}\](\s*){EM_OPEN}", rf"{EM_OPEN}[\1]\2", marked)
    text = html.unescape(_TAG.sub(" ", marked))
    return _WS.sub(" ", text).strip()


def _is_roman(label: str) -> bool:
    return bool(_ROMAN.match(label))


def _next_letters(label: str) -> str:
    """The clause label that follows `label` in a.., z, aa, ab.. order."""
    if not label:
        return "a"
    if label[-1] != "z":
        return label[:-1] + chr(ord(label[-1]) + 1)
    return label[:-1] + "aa" if len(label) == 1 else _next_letters(label[:-1]) + "a"


def _lower_kind(label: str, last_clause: str, in_subclauses: bool) -> str:
    """Decide whether a lower-case item is a clause or a subclause.

    "(i)" is the clause after "(h)" and also the first subclause, so the
    label alone cannot say. A roman label continues a run of subclauses,
    or starts one unless it is exactly the next clause in sequence.
    Inserted clauses such as "(ca)" are never roman-only, so they are
    clauses.
    """
    if not _is_roman(label):
        return "cl"
    if in_subclauses:
        return "scl"
    if last_clause and label in (_next_letters(last_clause), _next_letters(last_clause[0])):
        # The second form covers a clause that follows inserted ones:
        # "(i)" after "(hd)".
        return "cl"
    if label == "i":
        return "scl"
    # A roman-looking label with no subclause run open: "(v)" after "(u)",
    # "(x)" after "(w)" were caught above; anything else reads as a clause.
    return "cl"


def _follows(label: str, last: str | None) -> bool:
    """Whether an unbolded number can be the next section after `last`."""
    number = int(_LEADING_NUMBER.match(label).group())
    if last is None:
        return number <= 3
    before = int(_LEADING_NUMBER.match(last).group())
    return (number == before and label != last) or before < number <= before + 30


def label_key(label: str, inserted: bool = True) -> tuple[int, int, str] | None:
    """Sort key for a Section label.

    Lettered Sections are numbered two ways. Inserted between neighbours:
    14A < 14AA < 14B. Or continuing past Z: 14Z < 14AA. `inserted` picks
    the first reading.
    """
    number = _LEADING_NUMBER.match(label or "")
    if not number:
        return None
    suffix = label[number.end():]
    return (int(number.group()), 0 if inserted else len(suffix), suffix)


def in_span(label: str, first: str, last: str) -> bool:
    """Whether a label falls inside the run "first to last" on both ways
    of ordering lettered Sections."""
    for inserted in (True, False):
        key, low, high = (label_key(each, inserted) for each in (label, first, last))
        if None in (key, low, high) or not low <= key <= high:
            return False
    return True


def _next_in_line(label: str, last: str | None) -> bool:
    """Whether a number is the very next Section or close to it. Stricter
    than `_follows`, for forms that could also be a heading."""
    number = int(_LEADING_NUMBER.match(label).group())
    if last is None:
        return number == 1
    before = int(_LEADING_NUMBER.match(last).group())
    return (number == before and label != last) or before < number <= before + 3


def _span(first: str, join: str, last: str) -> list[str]:
    """Labels named by "first <join> last": every whole number for "to"."""
    if join.strip().lower() != "to":
        return [first, last]
    low = int(_LEADING_NUMBER.match(first).group())
    high = int(_LEADING_NUMBER.match(last).group())
    between = [str(n) for n in range(low + 1, min(high, low + 500))]
    return [first, *between, last]


def defined_terms(text: str) -> list[str]:
    """Terms a paragraph defines: it opens with one or more quoted terms."""
    terms: list[str] = []
    rest = text
    while True:
        match = _QUOTED_TERM.match(rest)
        if not match:
            break
        terms.append(_WS.sub(" ", match.group(1)).strip())
        rest = rest[match.end():]
        joined = _TERM_JOIN.match(rest)
        if not joined:
            break
        rest = rest[joined.end():]
    if terms and _DEF_VERB.match(rest):
        return [t for t in terms if t]
    return []


def parse_statute(page: str) -> Statute:
    """Structure of one statute page. Never raises on odd markup."""
    page = page or ""
    title_match = _TITLE.search(page)
    title = plain(title_match.group(1)) if title_match else ""
    body = _STRUCK.sub("", _STRUCK.sub("", _SOURCE_NOTE.sub(" ", _COMMENT.sub(" ", page))))

    chapter = _CHAPTER.search(plain(body[:6000]))
    citation = ""
    if chapter:
        year = chapter.group("year")
        if chapter.group("session"):
            year += f" ({chapter.group('session')}nd Sess.)" if chapter.group("session") == "2" else f" (Sess. {chapter.group('session')})"
        if "REVISED" in chapter.group("series").upper():
            supplement = f" ({chapter.group('supp')} Supp.)" if chapter.group("supp") else ""
            citation = f"R.S. {year}{supplement}, c. {chapter.group('number')}"
        else:
            citation = f"{year}, c. {chapter.group('number')}"
        if chapter.group("sch"):  # an Act enacted as a schedule to another chapter
            citation += ", Sch."

    sections: list[Section] = []
    defs: list[str] = []
    paragraphs: list[Paragraph] = []
    seen: set[tuple[str, str]] = set()
    duplicates: list[str] = []
    ctx = "body"
    schedules = 0
    current: Section | None = None
    last_clause = ""
    in_subclauses = False

    repealed: list[str] = []
    repealed_spans: list[tuple[str, str, str]] = []
    last_label: str | None = None
    body_last: str | None = None  # last Section number seen in the body
    pieces = _PARA_SPLIT.split(body)
    for tag, chunk in zip(pieces[1::2], pieces[2::2]):
        text = plain(chunk)
        if not text:
            continue
        if sections and _SCHEDULE.match(text):  # schedules follow the body
            schedules += 1
            ctx = f"sch{schedules}"
            current = None
            last_label = None
            last_clause, in_subclauses = "", False
            continue

        is_h = tag.lower() != "p"
        section = None if is_h else _SECTION.match(chunk)
        if section and not (section.group("c1") or section.group("c2")):
            label, rest = section.group("label"), chunk[section.end():]
            tabbed = "\t" in section.group("gap") and _follows(label, last_label)
            bold_sentence = bool(section.group("o1") and _BOLD_SENTENCE.match(rest)) and _next_in_line(label, last_label)
            plain_run = bool(_MORE_PLAIN.match(rest)) and not section.group("ss") and _next_in_line(label, last_label)
            if not (tabbed or bold_sentence or plain_run):
                section = None
        subsection = None if (section or is_h) else _SUBSECTION.match(chunk)
        if subsection and not (subsection.group("close") or "\t" in subsection.group("gap")):
            subsection = None
        heading = not section and not subsection and (
            is_h or bool(_HEADING.match(chunk)) or bool(_UNCLOSED_BOLD.match(chunk))
        )
        body_text = text
        kind = "other"
        for part in _PART_REPEAL.finditer(text):
            labels = _span(part.group("first"), part.group("join"), part.group("last")) if part.group("last") else [part.group("first")]
            repealed.extend(f"{ctx}:{label}" for label in labels)
            if part.group("last") and part.group("join").strip().lower() == "to":
                repealed_spans.append((ctx, part.group("first"), part.group("last")))
        if section:
            label = section.group("label")
            if ctx != "body" and label != "1" and body_last and _follows(label, body_last) and not (
                last_label and _follows(label, last_label)
            ):
                ctx = "body"  # a schedule in the middle of an Act has ended
            labels = [label]
            runs: list[tuple[str, str, str]] = []
            end = section.end()
            while not section.group("ss"):
                more = _MORE_LABELS.match(chunk, end) or _MORE_PLAIN.match(chunk, end)
                if not more:
                    break
                if more.group("join").strip().lower() == "to":
                    runs.append((ctx, labels[-1], more.group("label")))
                labels = labels[:-1] + _span(labels[-1], more.group("join"), more.group("label"))
                end = more.end()
            body_text = plain(chunk[end:])
            last_label = labels[-1]
            if ctx == "body":
                body_last = last_label
            if not section.group("ss") and body_text.lstrip(EM_OPEN + " [").lower().startswith("repealed"):
                # "12 [repealed 2005, c. 47, s. 1.]": the Section is gone.
                # "12 (1) [repealed ...]" is different: only that subsection is.
                repealed.extend(f"{ctx}:{each}" for each in labels)
                repealed_spans.extend(runs)
                heading = True
            else:
                kind = "section"
                for each in labels:
                    current = Section(ctx=ctx, label=each)
                    sections.append(current)
                    if (ctx, each) in seen:
                        duplicates.append(f"{ctx}:{each}")
                    seen.add((ctx, each))
                if section.group("ss"):
                    # "(l)" is a page typing the letter l for the figure 1
                    current.subs.append(f"ss:({'1' if section.group('ss') == 'l' else section.group('ss')})")
                last_clause, in_subclauses = "", False
        elif subsection and current is not None:
            kind = "ss"
            current.subs.append(f"ss:({subsection.group('ss')})")
            last_clause, in_subclauses = "", False
            body_text = plain(chunk[subsection.end():])
        elif current is not None:
            lower = _LOWER_ITEM.match(text)
            upper = None if lower else _UPPER_ITEM.match(text)
            if lower:
                item = lower.group(1)
                kind = _lower_kind(item, last_clause, in_subclauses)
                current.subs.append(f"{kind}:({item})")
                if kind == "cl":
                    last_clause, in_subclauses = item, False
                else:
                    in_subclauses = True
                body_text = text[lower.end():].strip()
            elif upper:
                kind = "p"
                current.subs.append(f"p:({upper.group(1)})")
                body_text = text[upper.end():].strip()

        if current is not None:
            for term in defined_terms(body_text):
                current.subs.append(f"def:{term}")
                if term not in defs:
                    defs.append(term)
        site = f"{current.ctx}:{current.label}" if current is not None else "frontmatter"
        paragraphs.append(Paragraph(site=site, text=text, heading=heading, kind=kind))

    return Statute(
        title=title,
        citation=citation,
        sections=sections,
        defs=defs,
        paragraphs=paragraphs,
        schedules=schedules,
        duplicate_labels=duplicates,
        repealed=[r for n, r in enumerate(repealed) if r not in repealed[:n]],
        repealed_spans=repealed_spans,
    )
