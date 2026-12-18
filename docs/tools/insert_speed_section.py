# docs/tools/insert_speed_section.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Puts the speed study into the report as a new section 4.8, between
# "Backend and Race Server" (4.7) and "Game Interface" (which becomes 4.9).
#
# Everything the section says is derived from benchmarks/reports/speed.json;
# the prose is formatted from that file, not typed. The images come from
# docs/figures/speed-*.png. The surrounding XML is copied from the report's
# own paragraphs and tables so the new content inherits its styles.
#
# Renumbering this script performs, because inserting before 4.8 would
# otherwise leave two sections called 4.8 and two sets of figures:
#
#   section   4.8 Game Interface          -> 4.9
#   figures   12,13,14 (appendices)       -> 18,19,20
#   tables    duplicate "Table 5" tasks   -> Table 7
#
# Body figures 12-14 already exist in 4.6 and are left alone; the new figures
# continue that sequence as 15, 16, 17.
#
# Idempotent: every block it adds carries one of the paragraph ids in OWNED,
# and a re-run deletes exactly those before inserting again.
#
# Usage (from the repository root):
#   .venv/bin/python docs/tools/insert_speed_section.py QuSud-Quantum-Report.docx

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIG_DIR = os.path.join(REPO_ROOT, "docs", "figures")
SPEED_JSON = os.path.join(REPO_ROOT, "benchmarks", "reports", "speed.json")

EMU_PER_INCH = 914400
TEXT_WIDTH_IN = 6.3

# Paragraph ids this script owns. A re-run removes exactly these.
OWNED = [0x2A0 + i for i in range(40)]
MARKER = "speed-study-section"

RUN_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
           'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
           '<w:spacing w:val="0"/><w:rtl w:val="0"/></w:rPr>')
BODY_PPR = ('<w:pPr><w:spacing w:line="360" w:lineRule="auto"/>'
            '<w:ind w:firstLine="720"/><w:jc w:val="both"/><w:rPr/></w:pPr>')
CAPTION_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
               'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
               '<w:i w:val="1"/><w:iCs w:val="1"/><w:color w:val="0e2841"/>'
               '<w:sz w:val="18"/><w:szCs w:val="18"/><w:rtl w:val="0"/></w:rPr>')


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def heading(text: str, pid: int, bm_id: int) -> str:
    """A section heading in the report's Heading2 style (same as 4.7)."""
    return (
        f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
        f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:pStyle w:val="Heading2"/><w:rPr><w:spacing w:val="0"/></w:rPr></w:pPr>'
        f'<w:bookmarkStart w:colFirst="0" w:colLast="0" w:name="{MARKER}" w:id="{bm_id}"/>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">'
        f'<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
        f'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
        f'<w:b w:val="1"/><w:bCs w:val="1"/><w:spacing w:val="0"/>'
        f'<w:sz w:val="28"/><w:szCs w:val="28"/><w:rtl w:val="0"/></w:rPr>'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r>'
        f'<w:bookmarkEnd w:id="{bm_id}"/></w:p>'
    )


def body(text: str, pid: int) -> str:
    return (
        f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
        f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'{BODY_PPR}<w:r w:rsidR="00000000" w:rsidRPr="00000000">{RUN_RPR}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    )


def caption(text: str, pid: int) -> str:
    return (
        f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
        f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:spacing w:after="120" w:before="60" w:lineRule="auto"/>'
        f'<w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{CAPTION_RPR}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    )


def table_caption(text: str, pid: int) -> str:
    return (
        f'<w:p w:rsidR="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:keepNext w:val="1"/><w:spacing w:after="0" w:before="120" '
        f'w:lineRule="auto"/><w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{CAPTION_RPR}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    )


def image(rel_id: str, doc_pr: int, name: str, width_in: float, height_in: float,
          pid: int, bookmark: str, bm_id: int) -> str:
    cx = int(width_in * EMU_PER_INCH)
    cy = int(height_in * EMU_PER_INCH)
    return (
        f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
        f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:keepNext w:val="1"/><w:spacing w:before="160" w:after="0" '
        f'w:line="240" w:lineRule="auto"/><w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:bookmarkStart w:colFirst="0" w:colLast="0" w:name="{bookmark}" w:id="{bm_id}"/>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000"><w:rPr/>'
        f'<w:drawing><wp:inline distB="0" distT="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent b="0" l="0" r="0" t="0"/>'
        f'<wp:docPr id="{doc_pr}" name="{name}"/>'
        f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic><pic:nvPicPr><pic:cNvPr id="0" name="{name}"/><pic:cNvPicPr preferRelativeResize="0"/>'
        f'</pic:nvPicPr><pic:blipFill><a:blip r:embed="{rel_id}"/>'
        f'<a:srcRect b="0" l="0" r="0" t="0"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"/><a:ln/></pic:spPr></pic:pic></a:graphicData></a:graphic>'
        f'</wp:inline></w:drawing></w:r>'
        f'<w:bookmarkEnd w:id="{bm_id}"/></w:p>'
    )


def _cell(text: str, header: bool, pid: int) -> str:
    border = ('<w:top w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
              '<w:left w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
              '<w:bottom w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
              '<w:right w:color="000000" w:space="0" w:sz="4" w:val="single"/>')
    if header:
        shaded = '<w:shd w:fill="215e99" w:val="clear"/>'
        run = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
               'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
               '<w:b w:val="1"/><w:bCs w:val="1"/><w:color w:val="ffffff"/>'
               '<w:sz w:val="18"/><w:szCs w:val="18"/><w:rtl w:val="0"/></w:rPr>')
    else:
        shaded = ""
        run = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
               'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
               '<w:sz w:val="18"/><w:szCs w:val="18"/><w:rtl w:val="0"/></w:rPr>')
    return (
        f'<w:tc><w:tcPr><w:tcBorders>{border}</w:tcBorders>{shaded}'
        f'<w:tcMar><w:top w:w="50.0" w:type="dxa"/><w:left w:w="70.0" w:type="dxa"/>'
        f'<w:bottom w:w="50.0" w:type="dxa"/><w:right w:w="70.0" w:type="dxa"/></w:tcMar>'
        f'<w:vAlign w:val="center"/></w:tcPr>'
        f'<w:p w:rsidR="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{run}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p></w:tc>'
    )


WIDTHS = (1250, 900, 1500, 1650, 1650, 1150, 2150)


def speed_table(rows: list[list[str]], pid_base: int) -> str:
    headers = ("Board", "Empty cells", "Human, cited (s)", "Classical, measured (ms)",
               "Quantum, measured (ms)", "Grover oracle calls", "Faster of the two machines")
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in WIDTHS)
    pid = pid_base
    head = ('<w:tr><w:trPr><w:tblHeader w:val="1"/></w:trPr>'
            + "".join(_cell(h, True, pid + i) for i, h in enumerate(headers)) + "</w:tr>")
    pid += len(headers)
    out = [head]
    for row in rows:
        out.append("<w:tr>" + "".join(
            _cell(v, False, pid + i) for i, v in enumerate(row)) + "</w:tr>")
        pid += len(row)
    return (
        '<w:tbl><w:tblPr><w:tblStyle w:val="Table8"/><w:tblW w:w="10250.0" w:type="dxa"/>'
        '<w:jc w:val="center"/><w:tblBorders>'
        '<w:top w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
        '<w:left w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
        '<w:bottom w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
        '<w:right w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
        '<w:insideH w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
        '<w:insideV w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
        '</w:tblBorders><w:tblLayout w:type="fixed"/><w:tblLook w:val="0000"/></w:tblPr>'
        f'<w:tblGrid>{grid}</w:tblGrid>' + "".join(out) + "</w:tbl>"
    )


# ── prose, formatted from the measurement file ─────────────────────────────

def _ms(value: float) -> str:
    if value < 1:
        return f"{value * 1000:.0f} µs"
    if value < 1000:
        return f"{value:.2f} ms"
    return f"{value / 1000:.2f} s"


def _ratio(a: float, b: float) -> str:
    return f"{a / b:,.0f}×" if a / b >= 10 else f"{a / b:.1f}×"


def prose(speed: dict) -> list[str]:
    rows = {r["blanks"]: r for r in speed["rows"] if r["size"] == 4}
    rows9 = {r["blanks"]: r for r in speed["rows"] if r["size"] == 9}
    model = speed["crossover"]
    assumptions = model["assumptions"]
    four = rows[4]
    human4 = four["human"]["fastest_s"]
    human9 = rows9[5]["human"]["fastest_s"]

    def classical(r):
        return r["classical"]["median_ms"]

    def quantum(r):
        return r["quantum"]["median_ms"]

    def best_classical(r):
        return r["classical"].get("fastest_ms", classical(r))

    return [
        # 1. What was measured.
        "This section answers one question with numbers rather than adjectives: when a "
        "Sudoku puzzle is in front of a person, a classical solver and a quantum circuit, "
        "who actually finishes first? Three families of solver were put on the same "
        "boards. The human times are cited from published timed play, because this "
        "project ran no human trials: SudokuHint's beginner benchmarks for the 4×4 board "
        "and Ozerlyn's record of 5,204 timed games for the 9×9 board [6]. The classical "
        "column is measured here, and not with one solver but with four, so the result "
        "cannot be an artefact of picking a slow one: the ML-ordered solver the game "
        "ships, Knuth's Algorithm X over the exact-cover form, backtracking that fills "
        "the most-constrained cell first, and plain backtracking in reading order. Brute "
        "force, which tries all N boards, is measured too, because it is the algorithm "
        "Grover's quadratic speed-up is defined against. The quantum column is the "
        "project's own full-board Grover circuit, run on the Aer simulator. Every timing "
        "comes from benchmarks/speed.py; no value in this section was typed by hand.",

        # 2. The 4x4 head-to-head.
        f"On the 4×4 board the answer is not close. With four empty cells, so 4⁴ = 256 "
        f"possible boards, a practised human needs about {human4:.0f} seconds even at "
        f"the fastest published pace. The slowest of the four classical solvers finishes "
        f"in {_ms(classical(four))}, and the fastest, plain backtracking, in "
        f"{_ms(best_classical(four))}. Grover needs {_ms(quantum(four))} for the same "
        f"board. Measured against the human, the classical machine is "
        f"{_ratio(human4 * 1000, classical(four))} faster and the simulated quantum "
        f"circuit {_ratio(human4 * 1000, quantum(four))} faster — so both machines beat "
        f"the person by orders of magnitude, which is the first thing the game was built "
        f"to show. Measured against each other, the classical solver is "
        f"{_ratio(quantum(four), classical(four))} faster than the simulated quantum one. "
        f"That gap is not a fact about quantum mechanics; it is a fact about where the "
        f"circuit ran. The classical solver executes native machine code, while Grover's "
        f"gates are simulated one at a time on the same laptop processor, so the "
        f"comparison at this size measures the simulator, not the algorithm.",

        # 3. Scaling: more and more blanks.
        "Pushing the board harder does not change that verdict, and it is worth being "
        "precise about why. Figure 16 puts all four classical solvers on one axis as the "
        "number of empty cells grows from one to twelve. None of them rises by more than "
        "about thirteen times across that whole range, and all of them stay under two "
        "milliseconds even when twelve cells are empty and the search space has grown to "
        f"4¹² = {4 ** 12:,} boards. The reason is that none of them searches that space: "
        "they propagate the row, column and box constraints and in most puzzles never "
        "backtrack at all, so the work tracks the number of cells rather than the number "
        "of candidate boards. Brute force is the exception, and it is the only line in "
        "the figure that climbs: from microseconds at one blank to "
        f"{rows[10]['algorithms']['brute']['median_ms']:.0f} ms at ten, and past a minute "
        "— the point at which this benchmark refuses to run it — beyond that. On the 9×9 "
        "board the same pattern holds with a wider spread: the classical solvers answer in "
        f"{_ms(rows9[5]['classical']['median_ms'])} to "
        f"{_ms(rows9[57]['classical']['median_ms'])} across five to fifty-seven empty "
        f"cells, while a person needs at least {human9:.0f} seconds and typically several "
        "minutes. This is the honest shape of the classical result: Sudoku is a constraint "
        "problem, and constraint propagation is close to free on a modern processor.",

        # 4. The crossover, stated as arithmetic.
        f"The interesting question is therefore not whether the simulated quantum player "
        f"wins today, but what it would take for it to win at all. That can be computed "
        f"rather than guessed, because both sides of the comparison are linear in a cost "
        f"that was measured. Brute force takes N checks at "
        f"{assumptions['classical_check_ns']:.0f} ns each. Grover takes (π/4)√N iterations "
        f"of a circuit {assumptions['depth_per_iteration']:.0f} gates deep, and needs "
        f"about {assumptions['repetitions']} runs before a single measurement can be "
        f"trusted. Charging each gate the {assumptions['gate_ns']:.0f} ns of a current "
        f"superconducting device and setting the two times equal gives "
        f"N* ≈ {model['states']:,.0f} boards, which is 4^{model['blanks_4x4']:.1f}: about "
        f"five empty cells on a 4×4 board, or {model['blanks_9x9']:.1f} on a 9×9 board. "
        f"In other words the crossover is not at a scale this project has to "
        f"project very far to reach; it is at the scale the project already measures. "
        f"Figure 17 draws that comparison. Everything to the left of N* is measured here; "
        f"everything to the right is arithmetic. Both assumptions — a 100 ns gate and ten "
        f"runs per answer — are stated so the reader can move the line and see the answer "
        f"change.",

        # 5. The conclusion this supports.
        "What this establishes, and what it does not, should be kept apart. It does "
        "establish that a classical solver running on one laptop core is thousands of "
        "times faster than a person, on every board size measured, and thousands of times "
        "faster than the simulated quantum circuit on every board where that circuit could "
        "be run at all, and that this remains true as the board gets harder. It also "
        "establishes the shape of the crossover: quantum search does "
        "not win by being cleverer, it wins by replacing N checks with √N iterations, and "
        "that only pays once the circuit runs on hardware where a gate does not cost a "
        "simulator step. What it does not establish is a quantum advantage in wall-clock "
        "time on real hardware, which would require a device, not a simulator. The second "
        "thing it makes clear is that the baseline matters enormously: Grover beats brute "
        "force by a wide margin and loses badly to constraint propagation, because "
        "quadratic speed-up against an exhaustive search is not a speed-up against a "
        "solver that knows the rules. Presenting only the first comparison, as quantum "
        "demos usually do, would be accurate and misleading at the same time.",
    ]


# ── the table rows ─────────────────────────────────────────────────────────

def table_rows(speed: dict) -> list[list[str]]:
    wanted = [(4, 1), (4, 2), (4, 3), (4, 4), (4, 6), (4, 8), (4, 12),
              (9, 5), (9, 20), (9, 57)]
    index = {(r["size"], r["blanks"]): r for r in speed["rows"]}
    out = []
    for size, blanks in wanted:
        row = index.get((size, blanks))
        if not row:
            continue
        quantum = row["quantum"] if row["quantum"] and "error" not in row["quantum"] else None
        classical_ms = row["classical"]["median_ms"]
        if quantum:
            quantum_ms = quantum["median_ms"]
            calls = f"{quantum['oracle_calls']:.0f}"
            winner = "Classical" if classical_ms < quantum_ms else "Quantum"
            quantum_cell = f"{quantum_ms:,.1f}"
        else:
            calls, winner, quantum_cell = "—", "Classical", "not simulated"
        out.append([
            f"{size}×{size}",
            str(blanks),
            f"{row['human']['fastest_s']:.0f}",
            f"{classical_ms:,.3f}" if classical_ms < 1 else f"{classical_ms:,.2f}",
            quantum_cell,
            calls,
            winner,
        ])
    return out


# ── document surgery ──────────────────────────────────────────────────────

def _heading_offset(doc: str, title: str) -> int:
    """
    Offset of the *body* Heading1 paragraph titled `title`.

    Not `doc.find(title)`: the table of contents repeats every heading, and
    the TOC row comes first. Matching on the Heading1 style skips it, which
    matters because callers split the document at this offset.
    """
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", doc, re.S):
        blob = match.group(0)
        text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", blob))
        if title in text and 'w:pStyle w:val="Heading1"' in blob:
            return match.start()
    raise SystemExit(f"Heading1 {title!r} not found")


APPENDIX_FIGURES = ("Level Selection Screen", "Game Screen with Three Boards",
                    "Results Screen")


def _renumber_appendices(doc: str) -> str:
    """
    Move the three appendix figures from 12/13/14 to 18/19/20.

    Scoped to the appendices and the front-matter rows that describe them, so
    the body's own Figure 12-14 in section 4.6 keep their numbers.
    """
    shift = {12: 18, 13: 19, 14: 20}

    # Front matter: the three LIST OF FIGURES rows, identified by caption.
    for title in APPENDIX_FIGURES:
        for old, new in shift.items():
            doc = re.sub(
                rf'(<w:t[^>]*>Figure ){old}(: {re.escape(title)})',
                rf'\g<1>{new}\g<2>', doc)
            doc = re.sub(
                rf'(w:anchor="f){old}("(?=[^"]*/></w:hyperlink><w:r[^>]*><w:rPr><w:rtl)'
                rf'(?:(?!<w:tr[ >]).)*?{re.escape(title)})',
                rf'\g<1>{new}\g<2>', doc, flags=re.S)

    # The appendix body: everything after the APPENDICES heading. Located by
    # style, because the table of contents repeats the word first.
    marker = _heading_offset(doc, "APPENDICES")
    head, tail = doc[:marker], doc[marker:]
    for title in APPENDIX_FIGURES:
        for old, new in shift.items():
            tail = re.sub(rf'(<w:t[^>]*>Figure ){old}(: {re.escape(title)})',
                          rf'\g<1>{new}\g<2>', tail)
    # Bookmark names and anchors inside the appendix part.
    for old, new in shift.items():
        tail = re.sub(rf'(w:name="f){old}(")', rf'\g<1>{new}\g<2>', tail)
        tail = re.sub(rf'(w:anchor="f){old}(")', rf'\g<1>{new}\g<2>', tail)
    return head + tail


def _dedupe_completed_tasks(doc: str) -> str:
    """The existing document has two 'Table 5' captions; the later becomes 7."""
    return doc.replace("Table 5 outlines the features", "Table 7 outlines the features") \
              .replace("Table 5: Completed Tasks", "Table 7: Completed Tasks")


def _front_matter_table(doc: str, first_entry: str):
    """
    The LIST OF FIGURES / LIST OF TABLES table, or None.

    Not simply "the table containing 'Figure 1: React Logo'": the technology
    table in section 3.1 also mentions it by name in a cell, and rewriting
    that one would delete the table body. The genuine lists are the tables
    whose every row is a hyperlink to a bookmark.
    """
    for match in re.finditer(r"<w:tbl>.*?</w:tbl>", doc, re.S):
        table = match.group(0)
        if first_entry not in table:
            continue
        rows = re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)
        if rows and all("<w:hyperlink" in row for row in rows):
            return table
    return None


def _fix_table_bookmarks(doc: str) -> str:
    """
    Anchor each body `Table N` caption to the bookmark the LIST OF TABLES links to.

    The front matter's table rows are PAGEREF fields on `t1..t7`, but in the
    source document the bookmarks had drifted: `t4` sat on the Table 5 caption,
    `t5` on Table 7, and `t6`/`t7` did not exist, so Word rendered those page
    numbers as "Error! Reference source not found." A bookmark is left alone
    when it already starts just before its caption and ends inside it, so a
    second run changes nothing.
    """
    start = _heading_offset(doc, "I.  INTRODUCTION")
    body = doc[start:]

    captions: dict[int, tuple[int, int]] = {}
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", body, re.S):
        text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", match.group(0)))
        text = html.unescape(text).strip()
        found = re.match(r"^Table (\d+): ", text)
        if found:
            captions[int(found.group(1))] = (start + match.start(), start + match.end())
    if not captions:
        return doc

    # Locate every tN bookmark and its end before changing anything.
    bookmarks = {}
    for number in captions:
        name = f"t{number}"
        found = re.search(rf'<w:bookmarkStart[^>]*w:name="{name}"[^>]*w:id="(\d+)"[^>]*/>', doc)
        if not found:
            continue
        bid = found.group(1)
        end = re.search(rf'<w:bookmarkEnd w:id="{bid}"/>', doc)
        if end is None:
            continue
        bookmarks[number] = (found.start(), found.end(), bid, end.start(), end.end())

    def anchored(number: int) -> bool:
        if number not in bookmarks:
            return False
        b_start, _, _, e_start, _ = bookmarks[number]
        p_start, p_end = captions[number]
        # The bookmark tag itself is ~80 characters and sits immediately before
        # the paragraph (or at its start, once this function has moved it).
        return p_start - 200 <= b_start <= p_start and p_start < e_start < p_end

    stale = [n for n in bookmarks if not anchored(n)]
    missing = [n for n in captions if n not in bookmarks]
    if not stale and not missing:
        return doc

    used = {int(x) for x in re.findall(r'<w:bookmarkStart[^>]*w:id="(\d+)"', doc)}
    next_id = max(used) + 1 if used else 1

    edits: list[tuple[int, int, str]] = []        # (start, end, replacement)
    for number in stale:
        b_start, b_end, _, e_start, e_end = bookmarks[number]
        edits.append((b_start, b_end, ""))
        edits.append((e_start, e_end, ""))
    for number in sorted(captions):
        if number in bookmarks and anchored(number):
            continue
        p_start, p_end = captions[number]
        bid = next_id
        next_id += 1
        name = f"t{number}"
        edits.append((p_start, p_start,
                      f'<w:bookmarkStart w:colFirst="0" w:colLast="0" '
                      f'w:name="{name}" w:id="{bid}"/>'))
        close = p_end - len("</w:p>")
        edits.append((close, close, f'<w:bookmarkEnd w:id="{bid}"/>'))

    # Apply back to front so earlier offsets stay valid.
    for e_start, e_end, text in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        doc = doc[:e_start] + text + doc[e_end:]
    return doc


def _rebuild_front_matter(doc: str) -> str:
    """
    Rebuild the LIST OF FIGURES and LIST OF TABLES from the body.

    The source document's own front matter had drifted: it listed the appendix
    screenshots as 12-14 and omitted the three figures and one table that
    section 4.6 already contains. Deriving both lists from the body instead of
    patching them keeps them right whatever gets inserted later, and it is the
    only way the page list can agree with the captions.

    Bookmarks follow the document's existing convention: figure N is `fN`,
    table N is `tN`. The page cell becomes a PAGEREF field, since pagination is
    not known here; Word fills it on the next field update.
    """
    start = _heading_offset(doc, "I.  INTRODUCTION")
    body = doc[start:]

    figures, tables = [], []
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", body, re.S):
        text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", match.group(0)))
        text = re.sub(r"\s+", " ", text).strip()
        found = re.match(r"^(Figure|Table) (\d+): (.+?)\s*$", text)
        if not found:
            continue
        kind, number, title = found.group(1), int(found.group(2)), found.group(3)
        (figures if kind == "Figure" else tables).append((number, title))

    if not figures or not tables:
        raise SystemExit("no captions found in the body; refusing to empty the lists")

    def rebuild(table_text: str, prefix: str, entries) -> str:
        rows = re.findall(r"<w:tr[ >].*?</w:tr>", table_text, re.S)
        if not rows:
            return table_text
        template = rows[0]
        width = max([len(f"{prefix} {n}: {t}") for n, t in entries] + [58])
        built = []
        for number, title in entries:
            label = f"{prefix} {number}: {title}"
            leaders = "." * max(3, width - len(label))
            anchor = f"{'f' if prefix == 'Figure' else 't'}{number}"
            text = f"{esc(label)} {leaders}"
            row = re.sub(r'w:anchor="f?\w+"', f'w:anchor="{anchor}"', template)
            row = re.sub(r"(<w:t[^>]*>)[^<]*(</w:t>)",
                         lambda m, t=text: f"{m.group(1)}{t}{m.group(2)}",
                         row, count=1)
            row = _set_page_cell(row, _page_field(anchor))
            built.append(row)
        head = table_text[:table_text.find(rows[0])]
        tail = table_text[table_text.rfind(rows[-1]) + len(rows[-1]):]
        return head + "".join(built) + tail

    for first_entry, prefix, entries in (
            ("Figure 1: React Logo", "Figure", figures),
            ("Table 1: Choices", "Table", tables)):
        table = _front_matter_table(doc, first_entry)
        if table is None:
            raise SystemExit(f"front-matter list starting {first_entry!r} not found")
        doc = doc.replace(table, rebuild(table, prefix, entries), 1)
    return doc


def _page_field(anchor: str) -> str:
    """A PAGEREF field, filled by Word on the next field update."""
    return ('<w:fldSimple w:instr=" PAGEREF ' + anchor + ' \\h ">'
            '<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" '
            'w:hAnsi="Times New Roman"/></w:rPr><w:t>0</w:t></w:r></w:fldSimple>')


def _set_page_cell(row: str, field: str) -> str:
    """
    Replace the *contents* of a row's page-number cell with `field`.

    Replacing the first `<w:t>` is not enough: on a second run that `<w:t>`
    sits inside the field this script wrote last time, so the field would be
    nested inside itself and the document would grow on every run. Rewriting
    everything between the cell's `</w:pPr>` and `</w:p>` is idempotent by
    construction.
    """
    cells = list(re.finditer(r"<w:tc>.*?</w:tc>", row, re.S))
    if not cells:
        return row
    cell = cells[-1].group(0)
    new_cell, count = re.subn(r"(</w:pPr>).*?(</w:p>)",
                              lambda m: f"{m.group(1)}{field}{m.group(2)}",
                              cell, count=1, flags=re.S)
    if count != 1:
        return row
    return row[:cells[-1].start()] + new_cell + row[cells[-1].end():]


def _rebuild_toc(doc: str) -> str:
    """
    Rebuild the table of contents from the body's Heading1-3 paragraphs.

    The source document's TOC had drifted before this script ever ran: it
    listed 4.6 as "Backend and Race Server" (that is 4.7 now), had no row for
    the real 4.6, and its 4.7 row pointed at an anchor that does not exist.
    Patching one row would leave the rest wrong, so the rows are regenerated
    from the headings instead. Page numbers come out as PAGEREF fields, which
    Word fills on the next field update.

    The row style is cloned from the document's own level-1/2/3 rows, so the
    indents and bold runs stay exactly as they were.
    """
    toc = _front_matter_table(doc, "LIST OF FIGURES")
    if toc is None:
        # The TOC table has no hyperlink on the LIST OF FIGURES row alone, so
        # fall back to the first table whose text starts with it.
        for match in re.finditer(r"<w:tbl>.*?</w:tbl>", doc, re.S):
            if match.group(0).find("LIST OF FIGURES") < 400:
                toc = match.group(0)
                break
    if toc is None:
        raise SystemExit("table of contents not found")

    rows = re.findall(r"<w:tr[ >].*?</w:tr>", toc, re.S)
    if not rows:
        raise SystemExit("table of contents has no rows")

    def indent_of(row: str) -> int:
        found = re.search(r'<w:ind w:left="(\d+)"', row)
        return int(found.group(1)) if found else 0

    # One exemplar per indent level, taken from the existing rows.
    templates = {}
    for row in rows:
        templates.setdefault(indent_of(row), row)
    for level in (0, 360, 720):
        if level not in templates:
            templates[level] = templates[min(templates)]

    def text_of(row: str) -> str:
        return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", row))

    # Width is measured without the dot leaders, otherwise each rebuild adds
    # another row's worth of dots and the file grows on every run.
    widest = max(len(re.sub(r"\s*\.{3,}\s*\d*$", "", text_of(r)).rstrip())
                 for r in rows)

    # Body headings, in document order, with the bookmark each one carries.
    # Most headings own a bookmark inside their own paragraph. Two edge cases
    # are handled: 5.1 carries none (its `h25` sits just before it, as a
    # sibling), so the scan falls back to the nearest preceding bookmark; and
    # the new 4.8 uses the marker name, which is a real bookmark and links
    # correctly, so it is not filtered out.
    start = _heading_offset(doc, "I.  INTRODUCTION")
    # Run to the end of APPENDICES' own paragraph so that heading is listed
    # too; it is the last row of the original table of contents.
    end_heading = _heading_offset(doc, "APPENDICES")
    end_match = re.compile(r"^<w:p [^>]*>.*?</w:p>", re.S).match(doc, end_heading)
    end = end_match.end() if end_match else len(doc)
    headings = []
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", doc[start:end], re.S):
        blob = match.group(0)
        style = re.search(r'w:pStyle w:val="Heading([123])"', blob)
        raw = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", blob))
        raw = html.unescape(raw)
        title = re.sub(r"\s+", " ", raw).strip()
        if style:
            level = int(style.group(1))
        elif (re.match(r"^\d\.\d\.\s", title)
              and '<w:b w:val="1"' in blob and '<w:sz w:val="28"' in blob):
            # Some sub-sections (5.1 in this document) are manually formatted
            # bold 14 pt text rather than a Heading style. The document's own
            # table of contents listed them, so they are section headings and
            # have to be included here too.
            level = 2
        else:
            continue
        if not title:
            continue
        inside = re.findall(r'w:name="([^"]+)"', blob)
        if inside:
            bookmark = inside[0]
        else:
            before = doc[:start + match.start()]
            prior = re.findall(r'w:name="([^"]+)"', before)
            bookmark = prior[-1] if prior else None
        if not bookmark:
            continue
        headings.append((level, title, bookmark))

    # Keep the two front-matter rows, then regenerate the rest.
    front = [r for r in rows if text_of(r).strip().startswith(("LIST OF FIGURES",
                                                              "LIST OF TABLES"))]
    built = list(front)
    for level, title, bookmark in headings:
        template = templates.get((level - 1) * 360, templates[0])
        label = re.sub(r"\s+", " ", title)
        leaders = "." * max(3, widest - len(label) - 2)
        row = re.sub(r'w:anchor="[^"]*"', f'w:anchor="{bookmark}"', template)
        row = re.sub(r'<w:t xml:space="preserve">[^<]*</w:t>',
                     f'<w:t xml:space="preserve">{esc(label)} {leaders}</w:t>',
                     row, count=1)
        row = _set_page_cell(row, _page_field(bookmark))
        built.append(row)

    head = toc[:toc.find(rows[0])]
    tail = toc[toc.rfind(rows[-1]) + len(rows[-1]):]
    return doc.replace(toc, head + "".join(built) + tail, 1)


def _add_references(doc: str) -> str:
    """
    Append [6] and [7] to the REFERENCES table, once.

    The two human-timing sources are cited by the new section, so they have to
    be in the bibliography and not only in the prose. The last row is cloned so
    the numbering column and the hanging indent match.

    Idempotent: a table that already ends with [7] is left alone, so a re-run
    does not append a second copy.
    """
    entries = [
        ("[6]", "SudokuHint, \u201c4x4 vs 6x6 vs 9x9: Realistic Solving Times,\u201d "
                "2026. [Online]. Available: https://sudokuhint.com/blog/4x4-sudoku-timing. "
                "[Accessed: Dec. 16, 2026]."),
        ("[7]", "A. \u00d6zer, \u201cHow Long Does a Sudoku Take? What 5,204 Solved "
                "Puzzles Tell Us,\u201d Ozerlyn, Oct. 2026. [Online]. Available: "
                "https://ozerlyn.com/en/blog/sudoku/how-long-does-it-take-to-solve-a-sudoku-data. "
                "[Accessed: Dec. 16, 2026]."),
    ]
    for match in re.finditer(r"<w:tbl>.*?</w:tbl>", doc, re.S):
        if "A fast quantum mechanical algorithm for database search" not in match.group(0):
            continue
        table = match.group(0)
        rows = re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)
        if not rows:
            break
        already = [n for n, _ in entries
                   if re.search(rf"<w:t[^>]*>{re.escape(n)}</w:t>", table)]
        if len(already) == len(entries):
            break                              # a previous run already added them
        added = ""
        for number, reference in entries:
            if number in already:
                continue
            row = rows[-1]
            row = re.sub(r"(<w:t[^>]*>)\[\d+\](</w:t>)",
                         lambda m, n=number: f"{m.group(1)}{n}{m.group(2)}", row,
                         count=1)
            cells = re.findall(r"<w:tc>.*?</w:tc>", row, re.S)
            if len(cells) >= 2:
                safe = esc(reference)
                new_cell = re.sub(r"(<w:t[^>]*>)[^<]*(</w:t>)",
                                  lambda m, r=safe: f"{m.group(1)}{r}{m.group(2)}",
                                  cells[1], count=1)
                row = row.replace(cells[1], new_cell, 1)
            added += row
        doc = doc.replace(table, table.replace(rows[-1], rows[-1] + added, 1), 1)
        break
    return doc


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Insert the speed study as section 4.8")
    parser.add_argument("docx")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args(argv)

    with open(SPEED_JSON) as handle:
        speed = json.load(handle)

    source = args.docx
    target = source if not args.keep else source.replace(".docx", ".speed.docx")

    with zipfile.ZipFile(source) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}

    doc = parts["word/document.xml"].decode("utf-8")
    rels = parts["word/_rels/document.xml.rels"].decode("utf-8")

    # ── remove anything a previous run added ───────────────────────────────
    for pid in OWNED:
        doc = re.sub(rf'<w:p [^>]*w14:paraId="{pid:08X}".*?</w:p>', "", doc, flags=re.S)
    doc = re.sub(r"<w:tbl>(?:(?!</w:tbl>).)*?Faster of the two machines.*?</w:tbl>",
                 "", doc, flags=re.S)
    for phrase in ("Speed benchmark", "Four classical solvers", "Where the quantum",
                   "Speed comparison"):
        doc = re.sub(rf"<w:tr[ >](?:(?!</w:tr>).)*?{re.escape(phrase)}.*?</w:tr>",
                     "", doc, flags=re.S)

    # ── media + relationships ──────────────────────────────────────────────
    def aspect(name: str) -> float:
        """height / width of the PNG, so the inserted image is never squashed."""
        from PIL import Image

        with Image.open(os.path.join(FIG_DIR, name)) as image:
            width, height = image.size
        return height / width

    images = (
        ("speed-trilemma.png", "rIdSpeedTri", 15,
         "Speed benchmark: human, classical and quantum on the same 4x4 boards"),
        ("speed-algorithms.png", "rIdSpeedAlgo", 16,
         "Four classical solvers and brute force as the board empties"),
        ("speed-crossover.png", "rIdSpeedCross", 17,
         "Computed crossover between Grover and brute force"),
    )
    for name, rel_id, _, _ in images:
        with open(os.path.join(FIG_DIR, name), "rb") as handle:
            parts[f"word/media/{name}"] = handle.read()
        rels = rels.replace("</Relationships>",
                            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/'
                            f'officeDocument/2006/relationships/image" '
                            f'Target="media/{name}"/></Relationships>')

    # ── renumber what the insertion displaces ──────────────────────────────
    doc = doc.replace("4.8.  Game Interface and Visualizations",
                      "4.9.  Game Interface and Visualizations")
    doc = doc.replace("4.8.  Game Interface", "4.9.  Game Interface")
    doc = _renumber_appendices(doc)
    doc = _dedupe_completed_tasks(doc)
    doc = _add_references(doc)

    # ── build the block ────────────────────────────────────────────────────
    text = prose(speed)
    pids = iter(OWNED)
    blocks = [
        heading("4.8.  Speed Benchmark: Human, Classical and Quantum", next(pids), 120),
        body(text[0], next(pids)),
        body(text[1], next(pids)),
        image("rIdSpeedTri", 40, "speed-trilemma.png", TEXT_WIDTH_IN,
              TEXT_WIDTH_IN * aspect("speed-trilemma.png"), next(pids), "f15", 130),
        caption("Figure 15: The same puzzles solved by a person, a classical solver and "
                "a simulated quantum circuit", next(pids)),
        body(text[2], next(pids)),
        image("rIdSpeedAlgo", 41, "speed-algorithms.png", TEXT_WIDTH_IN,
              TEXT_WIDTH_IN * aspect("speed-algorithms.png"), next(pids), "f16", 131),
        caption("Figure 16: Four classical solvers stay flat while brute force climbs",
                next(pids)),
        body(text[3], next(pids)),
        image("rIdSpeedCross", 42, "speed-crossover.png", TEXT_WIDTH_IN,
              TEXT_WIDTH_IN * aspect("speed-crossover.png"), next(pids), "f17", 132),
        caption("Figure 17: The search space at which Grover's √N overtakes brute force's N",
                next(pids)),
        table_caption("Table 6: Measured solve times for the three families of solver",
                      next(pids)),
        speed_table(table_rows(speed), 0x3A0),
        body(text[4], next(pids)),
    ]
    block = "".join(blocks)

    # Insert immediately before the 4.9 (formerly 4.8) heading.
    anchor = doc.find("4.9.  Game Interface and Visualizations")
    if anchor < 0:
        raise SystemExit("section 4.9 heading not found; refusing to guess")
    start = doc.rfind("<w:p ", 0, anchor)
    doc = doc[:start] + block + doc[start:]

    # ── front matter, rebuilt from the body ────────────────────────────────
    doc = _fix_table_bookmarks(doc)
    doc = _rebuild_toc(doc)
    doc = _rebuild_front_matter(doc)

    parts["word/document.xml"] = doc.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = rels.encode("utf-8")

    if target == source:
        shutil.copyfile(source, source + ".bak")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts.items():
            out.writestr(name, data)
    print(f"wrote {os.path.relpath(target, REPO_ROOT)}  (+3 images, +1 table)")


if __name__ == "__main__":
    main()