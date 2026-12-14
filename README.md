# lean-nova-scotia-law

A statutes-only pilot of Nova Scotia for
[Lean Canadian Law](https://github.com/richardsondx/lean-canadian-law).
It follows the layout of the other province builds
(`lean-ontario-law`, `lean-saskatchewan-law`): the structure of every
consolidated public statute as Lean data, the cross-references found in
it, and kernel-checked lists of the references that point at nothing.

**Status: pilot.** Not official, not legal advice, not reviewed by a
lawyer.

## What is in the repository

| Path | What it is |
|---|---|
| `NsLaw/Basic.lean` | Hand-written types and the three fault checks. Adapted from `SkLaw.Basic` with only the namespace changed. |
| `NsLaw/Index.lean` | Generated. The index: one entry per statute. |
| `Gen/acts-NN.lean` | Generated. One `Instr` value per statute and three theorems stating its fault lists, each proved `by decide`. |
| `results/` | The same data as JSON, the fault lists as CSV, and the totals. |
| `tools/` | Fetch, parse, extract, generate, measure. Python standard library only. |
| `tests/` | Tests on invented text in the shape of the source pages. |

**No statute text is here.** The data holds titles, citations, section
and subdivision labels, the names of defined terms, and reference
pairs. The fetched pages stay in a local cache that is never committed.

## Source

The consolidated public statutes published by the Office of the
Legislative Counsel at
<https://nslegislature.ca/legislative-business/bills-statutes/consolidated-public-statutes>,
fetched Dec 11, 2026 (the list then read "consolidated to
Nov 17, 2026"). One request every 10 seconds, the crawl delay in the
site's `robots.txt`. Regulations are not included.

## Results

Every number is in `results/counts.json`. `results/status.json` gives the build state in the form the other province repositories use.

| | Count |
|---|---|
| Statutes parsed | 618 |
| Statutes listed but not parsed (47 PDF only, 2 dead links; in the index by title) | 49 |
| Sections | 21,765 |
| Subsections, clauses, subclauses, paragraphs and definitions | 100,448 |
| Defined terms | 6,728 |
| Internal references | 11,544 |
| **Internal faults** | **52**, in 21 statutes |
| References to another Act | 5,389 |
| **Act names that match no title on the list** | **685** (292 different names) |
| References to a definition | 52 |
| **Definition faults** | **3** |
| Federal Acts named with "(Canada)", counted and not checked | 584 |
| Theorems, three per statute, in 16 shards | 1,854 |

A fault means "the target is not in the consolidated page". It does not
mean "the law is wrong". Each fault is sorted mechanically so a reader
can start with the strongest.

### Internal faults (`results/internal-faults.csv`)

A Section cites another Section of the same statute that the page
marks repealed, or does not contain.

| Target | How it is cited | Rows | Reading |
|---|---|---|---|
| Repealed | Alone, in an operative provision | 11 | Strongest. The Assessment Act, s. 153(3), cites Section 160; Sections 154 to 166 were repealed in 1998. |
| Repealed | In a list or as an end of a run | 25 | Weaker. "Sections 37 to 49" still reads sensibly when 49 is gone. |
| Repealed | In a commencement or transitional provision | 10 | Mostly spent. |
| Absent | Alone | 6 | Three rows are one finding: the Municipal Elections Act, s. 140A, cites a Section 81A that is not in the page. The other three are extraction mistakes (Condominium Act, s. 44D; Oil Refineries and L.N.G. Plants Municipal Taxation Act, s. 2). |

### Unmatched Act names (`results/external-faults.csv`)

| Kind | Rows | Names | Reading |
|---|---|---|---|
| repeal-provision | 155 | 151 | Named only in the provision that repeals it. Not a defect. |
| federal-name | 73 | 29 | A federal Act cited without "(Canada)". Not a defect. |
| near-title | 22 | 17 | Close to a listed title, given in the `near` column. Likely misspellings: "Public Inquires Act", "Specials Places Protection Act", "Limitations of Actions Act". |
| amending-act | 3 | 3 | An amending Act, which the list does not carry. |
| other | 432 | 165 | Mostly Acts since repealed or renamed and still cited by a live provision (Planning Act 30, Municipal Act 23, Municipal Affairs Act 19). Includes some federal Acts with plain names and a few extraction mistakes. Whether each citation still has effect needs a person. |

### Definition faults (`results/defref-faults.csv`)

One plural ("committal orders" where the Act defines "committal
order"), one reference to a definition of "sundries" that the Act does
not contain, and one extraction mistake.

## How it works

The source pages have no tagged references, so references are pattern
matches on the text (`tools/nsrefs.py`):

- **Internal:** `Section 12`, `subsection 4(2)`, `clause 21(1)(a)`,
  `Sections 5 to 9` (both ends). A Section of another Act is skipped.
- **External:** an italicised name ending in Act, Code or Charter.
- **Definitions:** `the definition of "term"`.

The Lean theorems prove that each fault list is exact for the extracted
data. Whether the extraction is right is checked separately:

| Check | Result |
|---|---|
| Random sample of 120 extracted references, read against the source (`results/precision-sample.csv`) | 119 right |
| Numbered citations the extractor leaves out (`tools/recall.py`, `results/recall.json`) | Of 10,218, 9,221 are extracted, 990 cite another enactment or sit in a note or amending section, 7 are unexplained |
| Section numbers that skip without a repeal note | One: the Sales Tax Act page goes from Section 5 to Section 9 |
| Duplicate Section labels | None |
| Every internal fault read against the source | Done; mistakes found are named above |
| Lean 4.23.0 on all 16 shards, plus a deliberately wrong fault list | All accepted; the wrong list rejected |

The sample and the readings were done by an AI agent, not a lawyer.

## Limits

- **Structure, not meaning.** Nothing here models what a provision
  requires.
- **Repealed Sections are not Sections.** A Section the page shows
  only as "repealed" is left out of the structure, so a citation of it
  is a fault.
- **Extraction mistakes concentrate in the fault lists**, because a
  wrong extraction rarely lands on a real Section. Read a fault against
  the source before relying on it.
- **HTML pages only.** Statutes published as PDF only are in the index
  by title, so a citation to one resolves, but their contents are not
  parsed.
- **Point in time.** The pages are consolidations as of the fetch date.
- **CI checks the committed shards.** The GitHub workflow reruns the
  Python tests and the Lean check on every push. The source cache is
  not in the repository, so it cannot regenerate the shards.

## Reproduce

See [REPRODUCE.md](REPRODUCE.md).

## Licence

Code: MIT. The statutes are Crown copyright, © Crown in right of the
Province of Nova Scotia, used here for non-commercial research under
the terms recorded in [LICENSE](LICENSE). Material will be removed if
the Province objects.
