"""Tests for the Nova Scotia statutes pilot.

Every fixture here is invented text in the shape of the Legislature's
pages. No statute wording is used.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import fetch  # noqa: E402
import generate  # noqa: E402
import nsparse  # noqa: E402
import nsrefs  # noqa: E402
import recall  # noqa: E402

WIDGET_ACT = """<HTML><head><!-- made up --><TITLE>Widget Act</TITLE></head><body>
<center><H1>Widget Act</H1></center>
<p><center>CHAPTER 7 <!-- Chapter --><p>OF THE <p>REVISED STATUTES, 1989</p></center>
<P><strong>Short title</strong>
<P><b>1</b>\tThis Act may be cited as the <em>Widget Act</em>.  <font size="-2">R.S., c.&nbsp;7, s.&nbsp;1.</font></P>
<P><strong>Interpretation</strong>
<P><b>2</b> In this Act,</P>
<P>(a)\t"gadget" means a small widget;</P>
<P>(b)\t"maker" or "builder" includes a person described in Section 4;</P>
<P>(ba)\t"owner" has the same meaning as in the <em>Sprocket Act</em>;</P>
<P>(c)\t<em>repealed 2001, c.&nbsp;3, s.&nbsp;1.</em></P>
<P><strong>Duties</strong>
<P><b>3\t(1)</b>\tA maker shall, subject to subsection (2) and Sections 4 to 6,</P>
<P>(g)\tkeep records;</P>
<P>(h)\tfile them;</P>
<P>(i)\tpost them, including</P>
<P>(i)\tthe first kind, and</P>
<P>(ii)\tthe second kind, being</P>
<P>(A)\tlarge, or</P>
<P>(B)\tsmall;</P>
<P>(j)\tcomply with Section 9.</P>
<P><b>(2)</b>\tSubsection (1) does not apply where Section 12 of the <em>Sprocket Act</em> applies,
or under clause 4(1)(a), or within the definition of "gadget" or the definition of "gizmo".</P>
<P><b>4</b>\tSee Section 3 of this Act, the <em>Cog Act</em> and the <em>Gear Code</em> (Canada).</P>
<P><b>5A</b> Nothing.</P>
<P><b>6</b> Nothing, <em>mutatis mutandis</em>.</P>
<P><center>SCHEDULE</center></P>
<P><b>1</b> A schedule item that cites Section 2.</P>
</body></HTML>
"""

SPROCKET_ACT = """<HTML><head><TITLE>Sprocket Act</TITLE></head><body>
<p><center>CHAPTER 3 <p>OF THE <p>ACTS OF 2001</p></center>
<P><b>1</b> This Act may be cited as the <em>Sprocket Act</em>.</P>
<P><b>1</b> A second Section 1, by mistake.</P>
</body></HTML>
"""


@pytest.fixture
def widget() -> nsparse.Statute:
    return nsparse.parse_statute(WIDGET_ACT)


# ---- the statute list -------------------------------------------------------


def test_parse_index_reads_both_list_shapes():
    page = (
        '<ul><li>Widget Act &nbsp;&nbsp;<a href="/sites/default/files/legc/statutes HTML/widget.htm">'
        '<span>HTML</span></a>&nbsp;<a href="/sites/default/files/legc/statutes/widget.pdf"><span>PDF</span></a></li>'
        '<li><a href="/sites/default/files/legc/statutes/oldcog.htm">Old Cog Act</a>*&ensp;'
        "(<b>repealed; repeal not proclaimed in force</b>)</li>"
        '<li><a href="/sites/default/files/legc/PDFs/annual%20statutes/2025/c004.pdf">Pdf Only Act</a></li>'
        '<li>Template <a href="/sites/default/files/legc/statutes HTML/xxxxx.htm">HTML</a></li>'
        '<li><a href="/somewhere/else.htm">Elsewhere</a></li></ul>'
    )
    entries = fetch.parse_index(page)
    assert [(e.key, e.title, e.note) for e in entries] == [
        ("oldcog", "Old Cog Act", "repealed; repeal not proclaimed in force"),
        ("widget", "Widget Act", ""),
    ]


@pytest.mark.parametrize("page", ["", None, "<html>no list here</html>"])
def test_parse_index_handles_empty_pages(page):
    assert fetch.parse_index(page) == []


# ---- structure --------------------------------------------------------------


def test_title_and_citation(widget):
    assert widget.title == "Widget Act"
    assert widget.citation == "R.S. 1989, c. 7"
    assert nsparse.parse_statute(SPROCKET_ACT).citation == "2001, c. 3"


@pytest.mark.parametrize(
    "heading, citation",
    [
        ("CHAPTER 8 <p>OF THE <p>THE REVISED STATUTES, 1989", "R.S. 1989, c. 8"),
        ("CHAPTER 1 (1992 SUPPLEMENT) <p>OF THE <p>REVISED STATUTES, 1989", "R.S. 1989 (1992 Supp.), c. 1"),
        ("CHAPTER 1 <p>OF THE <p>1997 (2nd Session)", "1997 (2nd Sess.), c. 1"),
        ("CHAPTER 2 <p>OF THE <p>ACTS OF 1995-96", "1995-96, c. 2"),
        ("CHAPITRE 10 <p>DES <p>LOIS DE 2023", ""),
    ],
)
def test_citation_forms(heading, citation):
    assert nsparse.parse_statute(f"<p><center>{heading}</center></p>").citation == citation


def test_sections_and_schedule_context(widget):
    assert [(s.ctx, s.label) for s in widget.sections] == [
        ("body", "1"), ("body", "2"), ("body", "3"), ("body", "4"),
        ("body", "5A"), ("body", "6"), ("sch1", "1"),
    ]
    assert widget.schedules == 1
    assert widget.duplicate_labels == []  # schedule numbering restarts


def test_defined_terms(widget):
    assert widget.defs == ["gadget", "maker", "builder", "owner"]
    assert widget.sections[1].subs == [
        "cl:(a)", "def:gadget", "cl:(b)", "def:maker", "def:builder",
        "cl:(ba)", "def:owner", "cl:(c)",
    ]


def test_clause_i_after_h_then_subclauses_then_paragraphs(widget):
    assert widget.sections[2].subs == [
        "ss:(1)", "cl:(g)", "cl:(h)", "cl:(i)", "scl:(i)", "scl:(ii)",
        "p:(A)", "p:(B)", "cl:(j)", "ss:(2)",
    ]


def test_clause_i_after_inserted_clauses():
    page = "<P><b>1</b> x</P><P>(h) a</P><P>(ha) b</P><P>(hb) c</P><P>(i) d</P><P>(i) e</P>"
    assert nsparse.parse_statute(page).sections[0].subs == [
        "cl:(h)", "cl:(ha)", "cl:(hb)", "cl:(i)", "scl:(i)",
    ]


def test_source_notes_are_not_read_as_text(widget):
    first = [p.text for p in widget.paragraphs if p.site == "body:1"][0]
    assert "R.S." not in first


def test_duplicate_section_labels_are_reported():
    assert nsparse.parse_statute(SPROCKET_ACT).duplicate_labels == ["body:1"]


def test_older_pages_mark_sections_with_strong():
    page = (
        "<P><STRONG>Duties</STRONG></P><P><STRONG>4\t(1)\t</STRONG>Text.</P>"
        "<P><STRONG>(2)\t</STRONG>More.</P><P><STRONG>5\t</STRONG>Text.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [("4", ["ss:(1)", "ss:(2)"]), ("5", [])]


def test_bold_opened_in_the_header_above():
    page = (
        "<p><b>\nShort title<p>\n\n1\t</b>Text.<p>\n<b>Members<p>\n\n2\t(1)\t</b>Text.<p>\n"
        "<b>Others<p>\n\n(2)\t</b>Text citing Section 1.<p>"
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [("1", []), ("2", ["ss:(1)", "ss:(2)"])]
    assert [p.heading for p in statute.paragraphs] == [True, False, True, False, True, False]


def test_unbolded_tabbed_sections_must_follow_in_order():
    page = (
        '<H4 CLASS="header"><A NAME="x"></A>Purpose</H2>'
        '<P CLASS="body"><A NAME="a"></A>\t\t1\tText. <EM CLASS="citation">R.S., c. 9, s. 1.</EM></P>'
        '<P CLASS="body"><A NAME="b"></A>\t\t2\t(1)\tText.</P>'
        '<P CLASS="body"><A NAME="c"></A>\t\t\t(2)\tText.</P>'
        '<P CLASS="in-1x"><A NAME="d"></A>\t\t\t(a)\titem;</P>'
        "<P>60\tdays is not a section, nor is this:</P>"
        "<P>1\tan item in a form.</P>"
        '<P CLASS="body"><A NAME="e"></A>\t\t3\tText.</P>'
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [
        ("1", []), ("2", ["ss:(1)", "ss:(2)", "cl:(a)"]), ("3", []),
    ]
    assert all("R.S." not in p.text for p in statute.paragraphs)


def test_bold_text_that_is_not_a_label_starts_no_section():
    page = "<P><b>1</b> Text.</P><P><b>12 months</b> is a period.</P><P>2020 was a year.</P>"
    assert [s.label for s in nsparse.parse_statute(page).sections] == ["1"]


def test_spent_amendment_runs_keep_their_sections():
    page = (
        "<P><b>35</b> Text.</P><P><b>36</b> <em>amendment</em></P>"
        "<P><b>38</b> to <b>41</b> <em>amendments</em></P>"
        "<P><b>42</b> to <b>44</b> <em>repealed 2001, c. 3, s. 1.</em></P>"
        "<P><b>45</b> Sections 36 and 39 to 41 come into force on proclamation, as does Section 43.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert [s.label for s in statute.sections] == ["35", "36", "38", "39", "40", "41", "45"]
    assert statute.repealed == ["body:42", "body:43", "body:44"]
    assert nsrefs.extract(statute).internal == [("body:45", "36"), ("body:45", "39"), ("body:45", "41"), ("body:45", "43")]


def test_repealed_sections_in_lists_and_part_notes():
    page = (
        "<P><b>1</b> Text citing Sections 12 and 30 and Section 99.</P>"
        "<P>PART I (Sections 2 to 9) <em>repealed 2002, c. 31, s. 13.</em></P>"
        "<P><b>11</b>, <b>12</b> and <b>12A</b> <em>repealed 2013, c. 37, s. 8.</em></P>"
        "<P><b>13 (1)</b> Text.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [("1", []), ("13", ["ss:(1)"])]
    assert statute.repealed == [f"body:{n}" for n in (2, 3, 4, 5, 6, 7, 8, 9, 11, 12, "12A")]


def test_repeal_provisions_set_wholly_in_bold_are_sections():
    page = (
        "<P><b>1</b> Text.</P>"
        "<P><b>2 Chapter 3 of the Acts of 1990, the <em>Cog Act</em>, is repealed.</b></P>"
        "<P><b>3 (1) The former Act is repealed.</b></P><P><b>(2)</b> Text.</P>"
        "<P><b>4 year review of the Act</b></P>"  # a heading: no full stop
        "<P><b>9 Something far from the last number.</b></P>"
        "<P><b>4 (l)</b> Text.</P>"
        "<P><b>5 (1) The Old Cog Act is repealed.</P>"  # bold never closed
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [
        ("1", []), ("2", []), ("3", ["ss:(1)", "ss:(2)"]), ("4", ["ss:(1)"]), ("5", ["ss:(1)"]),
    ]


def test_unbolded_run_of_spent_amendments():
    page = (
        "<P><b>13</b> Text.</P><P CLASS=\"x\"> 14 and 15 amendments</EM> </P>"
        "<P> 16 to 18 <em>repealed 2001, c. 1, s. 1.</em></P><P> 19 and 20 members were present.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert [s.label for s in statute.sections] == ["13", "14", "15"]
    assert statute.repealed == ["body:16", "body:17", "body:18"]


def test_lettered_section_inside_a_repealed_run_counts_as_repealed():
    page = (
        "<TITLE>A Act</TITLE><P><b>1</b> See Sections 14A to 14F and Section 22.</P>"
        "<P><b>8</b> to <b>21C</b> <em>repealed 2011, c. 5, s. 370.</em></P>"
        "<P>PART II (Sections 30 to 39) <em>repealed 2002, c. 31, s. 13.</em></P>"
    )
    statute = nsparse.parse_statute(page)
    assert statute.repealed_spans == [("body", "8", "21C"), ("body", "30", "39")]
    instr = generate.Instr("a", "c", "A Act", statute.sections, [], [], [], [], 0, 0, [], statute.repealed, statute.repealed_spans)
    assert [generate.fault_status(instr, "body:1", t) for t in ("14A", "14F", "21C", "21D", "22", "35A", "x")] == [
        "repealed", "repealed", "repealed", "absent", "absent", "repealed", "absent",
    ]
    assert nsparse.label_key("14B") > nsparse.label_key("14AA") > nsparse.label_key("14") and nsparse.label_key("") is None
    # "14A to 14F" holds 14AA only if AA sits between A and B, so it is not counted
    assert nsparse.in_span("14C", "14A", "14F") and not nsparse.in_span("14AA", "14A", "14F")


def test_bracketed_names_with_entities_or_a_struck_first_word():
    page = (
        "<P><b>1</b> Under the <em>Proceedings <s>Against</s></em> &lsqb;<em>against</em>&rsqb; <em>the Crown Act</em> "
        "and the <s><em>Asssessment</em></s> [<em>Assessment</em>] <em>Act</em>.</P>"
    )
    refs = nsrefs.extract(nsparse.parse_statute(page))
    assert refs.external == [("body:1", "Proceedings [against] the Crown Act"), ("body:1", "[Assessment] Act")]
    assert nsrefs.readings("[Assessment] Act")[0] == "Assessment Act"


def test_lower_case_act_and_lists_after_a_named_act_are_not_foreign():
    page = (
        "<P><b>1 (1)</b> The persons appointed pursuant to clause 3(1)(b) to act as members may sit.</P>"
        "<P><b>(2)</b> The Registrar may publish the following, including information as defined in the <em>Cog Act</em>:</P>"
        "<P>(a) an order issued under Section 4;</P>"
        "<P><b>(3)</b> An offence under any of the following provisions of the <em>Criminal Code</em> (Canada):</P>"
        "<P>(a) Section 160;</P>"
    )
    assert nsrefs.extract(nsparse.parse_statute(page)).internal == [("body:1", "3"), ("body:1", "4")]


def test_of_this_act_keeps_a_number_shared_with_another_act():
    page = "<P><b>1</b> By the joint operation of Section 9 of this Act and section 9 of the federal Implementation Act.</P>"
    assert nsrefs.extract(nsparse.parse_statute(page)).internal == [("body:1", "9")]


def test_defined_term_with_a_qualifier_before_means():
    assert nsparse.defined_terms('"tax consequences" to a person means the amount') == ["tax consequences"]
    assert nsparse.defined_terms('"widget" to the Minister seemed fine') == []


def test_citation_form_and_provision():
    text = "Sections 37 to 49, Section 5, Sections 7, 8 and 9 and subsection 12(1) apply."
    assert [nsrefs.citation_form(text, t) for t in ("37", "49", "5", "8", "12", "99")] == [
        "range", "range", "single", "list", "single", None,
    ]
    assert nsrefs.citation_form("Sections 3 to 5 and Section 5 apply.", "5") == "single"
    assert nsrefs.describe_internal(["Section 5 comes into force on proclamation."], "5") == ("single", "commencement")
    assert nsrefs.describe_internal(["Section 5 comes into force later.", "See Section 5."], "5") == ("single", "operative")
    assert nsrefs.describe_internal([], "5") == ("", "") and nsrefs.citation_form(None, "5") is None


def test_external_kind_sorts_unmatched_names():
    titles = ["limitation of actions act", "widget act"]
    kind = generate.external_kind
    assert kind("Old Cog Act", ["Chapter 3, the Old Cog Act, is repealed."], titles) == ("repeal-provision", "")
    assert kind("Old Cog Act", ["The Old Cog Act is repealed.", "Under the Old Cog Act."], titles)[0] == "other"
    assert kind("An Act to Amend the Cog Act", [], titles) == ("amending-act", "")
    assert kind("Canada Labour Code", [], titles) == ("federal-name", "")
    assert kind("Limitations of Actions Act", [], titles) == ("near-title", "limitation of actions act")
    assert kind("Sprocket Act", [], titles) == ("other", "")


def test_listed_statute_whose_page_is_missing_still_resolves(tmp_path):
    (tmp_path / "a.htm").write_text("<TITLE>A Act</TITLE><P><b>1</b> Under the <em>Gone Act</em>.</P>", encoding="utf-8")
    catalogue = [{"key": "a", "title": "A Act"}, {"key": "gone", "title": "Gone Act"}]
    instruments, index, missing = generate.build(catalogue, tmp_path, [])
    assert missing == ["gone"] and "list:Gone Act" in index
    assert generate.external_faults(index, instruments[0]) == []


def test_federal_numbering_and_long_foreign_lists_are_skipped():
    page = (
        "<P><b>1</b> A demand under subsection 320.27(1) or (2) is covered, and subsections 152(1) to (3.1) and (4) "
        "to (9), 153(1) to (3), except 153(1.02) to (1.04), and 156.1(4) of the Federal Act apply, and "
        "subsections 9A(1)-(4) of Chapter 508 of the Revised Statutes, 1989, and Section 2.</P>"
    )
    assert nsrefs.extract(nsparse.parse_statute(page)).internal == [("body:1", "2")]


def test_section_whose_first_subsection_is_repealed_is_still_a_section():
    page = (
        "<P><b>1</b> See subsection 2(2) and Section 3.</P>"
        "<P><b>2 (1)</b> <em>repealed 2025, c. 6, s. 22.</em></P><P><b>(2)</b> Text.</P>"
        "<P><b>3</b> <em>repealed 2025, c. 6, s. 23.</em></P>"
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [("1", []), ("2", ["ss:(1)", "ss:(2)"])]
    assert statute.repealed == ["body:3"]


def test_numbering_gaps_ignore_repealed_sections():
    page = (
        "<P><b>1</b> Text.</P><P><b>2</b> <em>repealed 2001, c. 1, s. 1.</em></P>"
        "<P><b>4</b> Text.</P><P><b>5</b> to <b>7A</b> <em>repealed 2001, c. 1, s. 2.</em></P><P><b>9</b> Text.</P>"
    )
    statute = nsparse.parse_statute(page)
    instr = generate.Instr("a", "c", "A Act", statute.sections, [], [], [], [], 0, 0, [], statute.repealed, statute.repealed_spans)
    assert generate.numbering_gaps(instr) == [3, 8]
    assert generate.numbering_gaps(generate.Instr("b", "c", "B", [], [], [], [], [], 0, 0, [])) == []


def test_fault_status_tells_repealed_from_absent(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "a.htm").write_text(
        "<TITLE>A Act</TITLE><P><b>1</b> See Sections 3 and 9.</P><P><b>3</b> <em>repealed 2001, c. 1, s. 1.</em></P>",
        encoding="utf-8",
    )
    instruments, _, _ = generate.build([{"key": "a", "title": "A Act", "path": "/x/a.htm", "note": ""}], cache)
    faults = generate.internal_faults(instruments[0])
    assert faults == [("body:1", "3"), ("body:1", "9")]
    assert [generate.fault_status(instruments[0], *f) for f in faults] == ["repealed", "absent"]


def test_schedule_in_the_middle_of_an_act_returns_to_the_body():
    page = (
        "<P><b>51</b> Text.</P><P><b>52</b> Text.</P><P><center>SCHEDULE TO PART III</center></P>"
        "<P>Fees table.</P><P><b>53</b> Text.</P><P><center>SCHEDULE</center></P><P><b>1</b> Item.</P><P><b>2</b> Item.</P>"
    )
    assert [(s.ctx, s.label) for s in nsparse.parse_statute(page).sections] == [
        ("body", "51"), ("body", "52"), ("body", "53"), ("sch2", "1"), ("sch2", "2"),
    ]


def test_a_list_of_citations_of_another_act_is_all_foreign():
    cases = {
        "Section 39 and clause 40(b) of the <em>Cog Act</em> do not apply.": [],
        "Subsections (2) and (3) of Section 120 and Sections 121 and 122 of the <em>Cog Act</em> apply.": [],
        "Subsections 118(4), (5) and (6) of the Federal Act apply to Sections 3 and 4.": ["3", "4"],
        "pursuant to Section 92 of the Charter or subsection 79(1) and (2) of the <em>Cog Act</em> (Canada)": [],
        "Section 55 of the</em> Cog Act<em>, and Section 7 of this Act": ["7"],
        "Section 5 and, under the <em>Cog Act</em>, Section 6": ["5", "6"],
    }
    for text, expected in cases.items():
        statute = nsparse.parse_statute(f"<P><b>1</b> {text}</P>")
        assert [t for _, t in nsrefs.extract(statute).internal] == expected, text


def test_act_enacted_as_a_schedule_is_not_read_as_one():
    page = (
        "<p><center>SCHEDULE OF CHAPTER 15 <p>OF THE <p>ACTS OF 2025</center></p>"
        "<P><b>1</b> Text.</P><P><center>SCHEDULE A</center></P><P><b>1</b> Item.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert statute.citation == "2025, c. 15, Sch."
    assert [(s.ctx, s.label) for s in statute.sections] == [("body", "1"), ("sch1", "1")]


def test_citations_of_federal_provisions_are_not_internal():
    page = (
        "<P><b>1 (1)</b> An offence contrary to section 9 or under subsection 131(2) of the federal Act, or</P>"
        "<P>(a) any of the following provisions of the <em>Criminal Code</em> (Canada):</P>"
        "<P>(i) section 151,</P><P>(ii) subsection 286.1(2);</P>"
        "<P>(b) subsection 2(1).</P>"
        "<P><b>2 (1)</b> Text.</P>"
    )
    assert nsrefs.extract(nsparse.parse_statute(page)).internal == [("body:1", "2")]


def test_repeal_notes_are_not_references():
    page = (
        "<P><b>46</b> Text citing Section 3.</P>"
        "<P><center>PART III (Sections 47 to 75) <em>repealed 2001, c. 39, s. 4.</em></center></P>"
        "<P><b>76</b> More.</P>"
    )
    assert nsrefs.extract(nsparse.parse_statute(page)).internal == [("body:46", "3")]


def test_headings_are_not_read_for_references():
    page = (
        "<P><b>19</b> Text.</P>"
        "<P><strong>Interpretation of Sections 21 to 26</strong></P>"
        "<P><center>PART II, see Section 40</center></P>"
        "<P><b>20</b> In Section 19, text.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert [p.heading for p in statute.paragraphs] == [False, True, True, False]
    assert nsrefs.extract(statute).internal == [("body:20", "19")]


def test_sections_of_a_named_or_amended_act_are_not_internal():
    page = (
        "<P><b>1</b> See Section 7 of the Widget Inspection Act and Section 2.</P>"
        "<P><b>2 (1)</b> Chapter 12 of the Acts of 2001, the <em>Cog Act</em>, is amended by</P>"
        "<P>(a) adding after Section 5 the following Section;</P>"
        "<P><b>(2)</b> Section 9 of Chapter 12 is repealed.</P>"
    )
    refs = nsrefs.extract(nsparse.parse_statute(page))
    assert refs.internal == [("body:1", "2")]
    assert refs.external == [("body:2", "Cog Act")]


@pytest.mark.parametrize("page", ["", None, "<html><body>nothing</body></html>", "<P><b>(2)</b> orphan</P>"])
def test_parse_statute_never_raises(page):
    statute = nsparse.parse_statute(page)
    assert statute.sections == []
    assert statute.defs == []


# ---- references -------------------------------------------------------------


def test_internal_references(widget):
    refs = nsrefs.extract(widget)
    assert refs.internal == [
        ("body:2", "4"),                    # Section 4
        ("body:3", "4"), ("body:3", "6"),   # Sections 4 to 6 (both ends)
        ("body:3", "9"),                    # Section 9
        ("body:3", "4"),                    # clause 4(1)(a)
        ("body:4", "3"),                    # Section 3 of this Act
        ("sch1:1", "2"),                    # Section 2, cited from the schedule
    ]


def test_reference_into_another_act_is_not_internal(widget):
    assert ("body:3", "12") not in nsrefs.extract(widget).internal


def test_external_and_federal_references(widget):
    refs = nsrefs.extract(widget)
    assert refs.external == [
        ("body:1", "Widget Act"), ("body:2", "Sprocket Act"),
        ("body:3", "Sprocket Act"), ("body:4", "Cog Act"),
    ]
    assert refs.federal == 1  # the Gear Code (Canada)


def test_definition_references(widget):
    assert nsrefs.extract(widget).def_refs == [("body:3", "gadget"), ("body:3", "gizmo")]


def test_editor_brackets_in_act_names():
    assert nsrefs.readings("Asssessment [Assessment] Act") == ["Asssessment Assessment Act", "Assessment Act"]
    assert nsrefs.readings("Cog Accord [Implementation] Act") == ["Cog Accord Implementation Act", "Cog Implementation Act"]
    assert nsrefs.readings("Cog Act") == ["Cog Act"] and nsrefs.readings(None) == [""]
    page = "<P><b>1</b> Under the <em>Sprokket</em> [<em>Sprocket</em>] <em>Act</em> and section 9 [10] of the <em>Cog Act</em>.</P>"
    refs = nsrefs.extract(nsparse.parse_statute(page))
    assert refs.external == [("body:1", "Sprokket [Sprocket] Act"), ("body:1", "Cog Act")]
    assert refs.internal == []


def test_later_mentions_of_another_acts_section_stay_foreign():
    page = (
        "<P><b>1</b> Subsections 118(4), (5) and (6) of the Federal Act apply to Section 2, except that "
        "paragraphs 118(4)(c) and (d) are replaced, and subsection 50(1) or (3) or 54(2) of the federal Act applies.</P>"
    )
    assert nsrefs.extract(nsparse.parse_statute(page)).internal == [("body:1", "2")]


def test_definitions_located_in_another_act_are_not_checked_here():
    page = (
        '<P><b>1</b> For the definition of "department" in the <em>Cog Act</em>, and the definition of "credit" '
        'of subsection 127(9) of the Federal Act, and the definition of "service" under subclauses 2(f)(vi) to (ix) '
        'of the <em>Cog Act</em>, and the definition of "gadget" in Section 2.</P>'
    )
    assert nsrefs.extract(nsparse.parse_statute(page)).def_refs == [("body:1", "gadget")]


def test_struck_text_is_dropped_and_its_replacement_read():
    page = (
        "<P><b>31 <s>(1)</s></b> Under the <em>Cog Act <s>Old Cog Act</s></em>.</P>"
        "<P><b><s>87A</s></b>[<b>88A</b>] Text.</P>"
    )
    statute = nsparse.parse_statute(page)
    assert [(s.label, s.subs) for s in statute.sections] == [("31", []), ("88A", [])]
    assert nsrefs.extract(statute).external == [("body:31", "Cog Act")]


def test_normalise_title():
    assert nsrefs.normalise_title(" The  Widget Act. ") == "widget act"
    assert nsrefs.normalise_title(None) == ""


# ---- faults and Lean output -------------------------------------------------


@pytest.fixture
def corpus(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "widget.htm").write_text(WIDGET_ACT, encoding="utf-8")
    (cache / "sprocket.htm").write_text(SPROCKET_ACT, encoding="utf-8")
    catalogue = [
        {"key": "sprocket", "title": "Sprocket Act", "path": "/x/sprocket.htm", "note": ""},
        {"key": "widget", "title": "Widget Act", "path": "/x/widget.htm", "note": ""},
        {"key": "never fetched", "title": "Absent Act", "path": "/x/absent.htm", "note": ""},
    ]
    return generate.build(catalogue, cache, pdf_only=["Gizmo Act"])


def test_build_index_and_missing(corpus):
    instruments, index, missing = corpus
    assert index == ["2001, c. 3", "R.S. 1989, c. 7", "list:Gizmo Act", "list:Absent Act"]  # listed, page missing
    assert [i.title for i in instruments] == ["Sprocket Act", "Widget Act"]
    assert missing == ["never fetched"]


def test_fault_lists(corpus):
    instruments, index, _ = corpus
    widget = instruments[1]
    # Section 9 does not exist; in the schedule, "Section 2" is read in the
    # schedule's own numbering, where there is no Section 2.
    assert generate.internal_faults(widget) == [("body:3", "9"), ("sch1:1", "2")]
    # The Cog Act is not in the corpus; the Sprocket Act and the Act itself are.
    assert generate.external_faults(index, widget) == [("body:4", "Cog Act")]
    assert generate.def_ref_faults(widget) == [("body:3", "gizmo")]


def test_positions_point_at_their_targets(corpus):
    instruments, index, _ = corpus
    widget = instruments[1]
    ids = [(s.ctx, s.label) for s in widget.sections]
    for site, target, position in widget.internal_refs:
        if (site, target) not in generate.internal_faults(widget):
            assert ids[position] == generate.target_pair(site, target)
    assert ("body:2", "2001, c. 3", 0) in widget.external_refs
    # "may be cited as the Widget Act" is not a reference to another statute
    assert all(target != "R.S. 1989, c. 7" for _, target, _ in widget.external_refs)


def test_alternate_language_pages_are_skipped_and_both_titles_resolve(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    page = "<TITLE>Cog Act</TITLE><P><b>1</b> See the <em>Loi sur les rouages</em>.</P>"
    for key in ("cog", "cog fr", "cog bilingual"):
        (cache / f"{key}.htm").write_text(page, encoding="utf-8")
    title = "Cog Act \u2022\u2022\u2022 Loi sur les rouages \u00bb English version"
    catalogue = [{"key": k, "title": title, "path": f"/x/{k}.htm", "note": ""} for k in ("cog", "cog bilingual", "cog fr")]
    instruments, index, missing = generate.build(catalogue, cache)
    assert [i.key for i in instruments] == ["cog"] and index == ["key:cog"] and missing == []
    assert generate.list_titles(title) == ["Cog Act", "Loi sur les rouages"]
    assert generate.list_titles(None) == []


def test_citation_to_a_pdf_only_statute_resolves(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "a.htm").write_text(
        "<TITLE>A Act</TITLE><P><b>1</b> See the <em>Gizmo Act</em> and the <em>Lost Act</em>.</P>",
        encoding="utf-8",
    )
    catalogue = [{"key": "a", "title": "A Act", "path": "/x/a.htm", "note": ""}]
    instruments, index, _ = generate.build(catalogue, cache, pdf_only=["Gizmo Act"])
    assert index == ["key:a", "list:Gizmo Act"]
    assert instruments[0].external_refs == [("body:1", "list:Gizmo Act", 1), ("body:1", "Lost Act", 2)]
    assert generate.external_faults(index, instruments[0]) == [("body:1", "Lost Act")]


def test_parse_pdf_only_titles():
    legc = "/sites/default/files/legc"
    page = (
        f'<ul><li><a href="{legc}/PDFs/annual%20statutes/2025/c004.pdf#page=11">Gizmo Act</a>*&ensp;'
        f'(<b>not proclaimed in force</b>)<br> amended <a href="{legc}/PDFs/x.pdf">2023, c. 15</a></li>'
        f'<li>Supply Act <a href="{legc}/PDFs/a.pdf">1998</a>* &#149;&#149;&#149; <a href="{legc}/PDFs/b.pdf">1999</a></li>'
        f'<li><a href="{legc}/statutes/cog.pdf"><i>Loi sur les rouages</i> &#149;&#149;&#149; Cog Act</a></li>'
        f'<li>Widget Act <a href="{legc}/statutes HTML/widget.htm">HTML</a> <a href="{legc}/statutes/widget.pdf">PDF</a></li>'
        '<li><a href="/about/annual-report.pdf">Annual report</a></li></ul>'
    )
    assert fetch.parse_pdf_only(page) == ["Cog Act", "Gizmo Act", "Loi sur les rouages", "Supply Act"]
    assert fetch.parse_pdf_only(None) == []


def test_lean_string_escaping():
    assert generate.lean_str('say "hi" \\ there') == '"say \\"hi\\" \\\\ there"'
    assert generate.lean_str("two\nlines") == '"two lines"'
    assert generate.lean_str(None) == '""'


def test_rendered_lean_states_the_fault_lists(corpus):
    instruments, index, _ = corpus
    text = generate.render_shard(0, instruments, index)
    assert text.startswith("import NsLaw.Basic\nimport NsLaw.Index\n")  # imports must come first
    assert text.rstrip().endswith("end NsLaw")
    assert 'internalFaults instr_1 = [("body:3", "9"), ("sch1:1", "2")] := by decide' in text
    assert 'externalFaults index instr_1 = [("body:4", "Cog Act")] := by decide' in text
    assert "sorry" not in text and "native_decide" not in text
    index_text = generate.render_index(index)
    assert index_text.startswith("import NsLaw.Basic\n")
    assert 'def index_0 : List String :=\n  ["2001, c. 3", "R.S. 1989, c. 7", "list:Gizmo Act", "list:Absent Act"]' in index_text


def test_outputs_hold_no_statute_wording(corpus, tmp_path, monkeypatch):
    instruments, index, missing = corpus
    for name in ("LIB_DIR", "GEN_DIR", "RESULTS_DIR"):
        monkeypatch.setattr(generate.config, name, tmp_path / name)
    counts = generate.write_outputs(instruments, index, missing)
    assert counts["instruments"] == 2 and counts["theorems"] == 6
    assert counts["duplicateSectionLabels"] == 1
    written = "".join(
        p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file() and "cache" not in p.parts
    )
    for wording in ("keep records", "small widget", "by mistake", "Nothing"):
        assert wording not in written
    data = json.loads((tmp_path / "RESULTS_DIR" / "generated.json").read_text(encoding="utf-8"))
    assert data[1]["defs"] == ["gadget", "maker", "builder", "owner"]


# ---- fetching ---------------------------------------------------------------


def test_pending_skips_cached_and_given_up(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch.config, "CACHE_DIR", tmp_path)
    entries = [fetch.Entry(key=k, title=k, path=f"/x/{k}.htm", note="") for k in ("a", "b", "c")]
    (tmp_path / "a.htm").write_text("cached", encoding="utf-8")
    left = fetch.pending(entries, {"b": fetch.MAX_ATTEMPTS, "c": 1})
    assert [e.key for e in left] == ["c"]


def test_fetch_all_records_failures_and_carries_on(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch.config, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(fetch.config, "FAILURES_FILE", tmp_path / "failures.json")
    monkeypatch.setattr(fetch.config, "CRAWL_DELAY_SECONDS", 0)

    def fake_get(url):
        if "bad" in url:
            raise TimeoutError("timed out")
        return b"<html>ok</html>"

    monkeypatch.setattr(fetch, "_get", fake_get)
    entries = [fetch.Entry(key=k, title=k, path=f"/x/{k}.htm", note="") for k in ("bad", "good")]
    assert fetch.fetch_all(entries) == 2
    assert (tmp_path / "cache" / "good.htm").read_bytes() == b"<html>ok</html>"
    assert not (tmp_path / "cache" / "bad.htm").exists()
    assert json.loads((tmp_path / "failures.json").read_text(encoding="utf-8")) == {"bad": 1}


def test_recall_tally_sorts_citations_the_extractor_left_out():
    page = (
        "<P><b>1</b> See Section 2. Section 5 of the <em>Cog Act</em> applies to persons named for the purpose of clause 7(a).</P>"
        "<P><b>2</b> Text.</P>"
        "<P><b>3</b> <em>repealed 2001, c. 1, s. 1.</em></P>"
    )
    counts, unexplained = recall.tally(nsparse.parse_statute(page))
    assert counts == {"extracted": 2, "another enactment": 1}
    assert unexplained == []
    assert recall.tally(nsparse.parse_statute(""))[0] == {}


def test_status_file_agrees_with_the_counts():
    results = Path(__file__).resolve().parent.parent / "results"
    status = json.loads((results / "status.json").read_text(encoding="utf-8"))
    counts = json.loads((results / status["counts_file"].split("/", 1)[1]).read_text(encoding="utf-8"))
    assert status["repo"] == "lean-nova-scotia-law"
    assert status["shards"] == counts["shards"]
    assert status["build_result"] == f"{counts['shards']} PASS, 0 FAIL"
    assert status["lean_version"] in (Path(__file__).resolve().parent.parent / "lean-toolchain").read_text(encoding="utf-8")
    for key in ("jurisdiction", "claim_issue", "build_state", "verifier_verdict", "judge_verdict", "updated_at"):
        assert status.get(key), key
