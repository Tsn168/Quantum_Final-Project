# docs/tools/insert_benchmark_figures.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# Puts the generated benchmark figures into the report, in section 4.6.
#
# Everything in this script is mechanical: the numbers it writes come from
# docs/figures/grover-sweep.json and benchmarks/reports/benchmark.json, the
# images come from docs/figures/*.png, and the surrounding XML is copied from
# the report's own existing figure and caption paragraphs so the new content
# inherits the document's styles instead of introducing new ones.
#
# It also renumbers, because inserting two figures before the appendices would
# otherwise leave two Figure 12s:
#
#   Figure 12, 13, 14 (level select, three boards, results)
#     -> Figure 14, 15, 16   (body text, captions, anchors, LIST OF FIGURES)
#
# Renumbering is done on <w:t> text and bookmark/anchor names together, so the
# in-text reference to Figure 12 cannot drift from the caption it points at.
#
# Idempotent: the added blocks carry a marker comment-like bookmark name, and a
# second run replaces them rather than appending duplicates.
#
# Usage (from the repository root):
#   .venv/bin/python docs/tools/insert_benchmark_figures.py QuSud-Quantum-Report.docx

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIG_DIR = os.path.join(REPO_ROOT, "docs", "figures")
SWEEP_JSON = os.path.join(FIG_DIR, "grover-sweep.json")
RACE_JSON = os.path.join(REPO_ROOT, "benchmarks", "reports", "benchmark.json")
SCALING_CSV = os.path.join(FIG_DIR, "scaling.csv")

# The captions this script writes. Used both to place them and to find and
# remove them on a re-run, so the insertion stays idempotent.
CAPTION_WALL = "Figure {n}: Grover's circuit size and what noise does to the answer"
CAPTION_SCALING = "Figure {n}: Search cost and qubit need as the problem grows"
CAPTION_RACE = "Figure {n}: The three-player race over six generated puzzles"
TABLE_CAPTION = "Table {n}: Search cost and qubit need by board size"

OWN_CAPTIONS = [c.split(": ", 1)[1] for c in
                (CAPTION_WALL, CAPTION_SCALING, CAPTION_RACE, TABLE_CAPTION)]

# Paragraph ids this script owns (0x1B0..0x1B8). Re-running deletes exactly
# these paragraphs, so the insertion stays idempotent without leaving any
# non-WordprocessingML markup (a comment node) in the document part.
OWNED_IDS = [f"{0x1B0 + i:08X}" for i in range(16)]
EMU_PER_INCH = 914400
# A4 minus the report's 1,000 twip side margins is 6.9 in. The figures are
# drawn at 6.3 in so a figure plus its caption has room to sit with the
# paragraph that introduces it instead of being pushed to the next page,
# and 6.3 in still renders at ~280 dpi from the 300 dpi source.
TEXT_WIDTH_IN = 6.3

RUN_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
           'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/><w:rtl w:val="0"/></w:rPr>')
CAPTION_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
               'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
               '<w:i w:val="1"/><w:iCs w:val="1"/><w:color w:val="0e2841"/>'
               '<w:sz w:val="18"/><w:szCs w:val="18"/><w:rtl w:val="0"/></w:rPr>')
BODY_PPR = ('<w:pPr><w:spacing w:after="0" w:before="0" w:line="360" w:lineRule="auto"/>'
            '<w:ind w:firstLine="720"/><w:jc w:val="both"/><w:rPr/></w:pPr>')


def esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def body_paragraph(text: str, pid: int) -> str:
    return (f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
            f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
            f'{BODY_PPR}<w:r w:rsidR="00000000" w:rsidRPr="00000000">{RUN_RPR}'
            f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>')


def image_paragraph(rel_id: str, doc_pr: int, name: str, width_in: float,
                    height_in: float, pid: int, bookmark: str, bm_id: int) -> str:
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


def table_caption_paragraph(text: str, pid: int) -> str:
    """A table caption: figure-caption styling, kept with the table it labels."""
    return (
        f'<w:p w:rsidR="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:keepNext w:val="1"/><w:spacing w:after="0" w:before="120" '
        f'w:lineRule="auto"/><w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{CAPTION_RPR}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    )


def caption_paragraph(text: str, pid: int) -> str:
    return (
        f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
        f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:spacing w:after="120" w:before="60" w:lineRule="auto"/>'
        f'<w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{CAPTION_RPR}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    )


# ── data ─────────────────────────────────────────────────────────────────────

def _read_scaling(path: str) -> list[dict]:
    """Read docs/figures/scaling.csv, keeping only the columns that carry values."""
    import csv

    with open(path, newline="") as handle:
        rows = list(csv.DictReader(handle))
    keys = ("algorithm", "level", "empty_cells", "qubits", "brute_force",
            "quantum_cost", "speedup", "circuit_evaluations", "grover_calls")
    return [{key: row[key] for key in keys if row.get(key)} for row in rows]


# ── prose ────────────────────────────────────────────────────────────────────

def section_prose(sweep: dict, race: dict, scaling: list[dict]) -> list[str]:
    rows = {row["empty_cells"]: row for row in sweep["rows"]}
    sized = [(k, rows[k]) for k in sorted(rows)]
    above = [row for row in sweep["rows"] if row["above_cap"]]
    first_above = min(above, key=lambda row: row["empty_cells"])
    grover = [{**row, "speedup": float(row["speedup"]),
               "empty_cells": int(row["empty_cells"])}
              for row in scaling if row["algorithm"] == "grover"]
    full = [row for row in scaling if row["algorithm"] == "full-board"]
    widest_board = next(row for row in full if row["level"] == "16×16")
    qaoa_widest = [int(row["qubits"]) for row in scaling
                   if row["algorithm"] == "qaoa" and row["level"] == "16×16"]
    easy = next(s for s in race["suites"] if s["level"] == "easy")
    hard = next(s for s in race["suites"] if s["level"] == "hard")
    easy_sum, hard_sum = easy["summary"], hard["summary"]
    hard_solved = sum(1 for run in hard["runs"] if run["players"]["quantum"]["correct"])
    ideal = [rows[k]["ideal"] for k in (1, 2, 3, 4) if rows[k]["ideal"]]
    noisy = [(k, rows[k]["noisy"]) for k in sorted(rows) if rows[k]["noisy"]]
    mitigated = [(k, rows[k]["mitigated"], rows[k]["recovery"])
                 for k in sorted(rows) if rows[k]["mitigated"] is not None]
    hard_ratios = [run["players"]["quantum"].get("approximation_ratio")
                   for run in hard["runs"]]
    hard_ratios = [ratio for ratio in hard_ratios if ratio is not None]
    qubit_seq = ", ".join(str(row["qubits"]) for _, row in sized[:-1])
    qubit_last = sized[-1][1]["qubits"]
    blanks_seq = ", ".join(str(k) for k, _ in sized)
    ideal_seq = ", ".join(f"{row['p_correct']:.3f}" for row in ideal)
    noisy_seq = ", ".join(f"{point['p_correct']:.3f}" for _, point in noisy)
    qaoa_span = (f"{min(qaoa_widest)}" if min(qaoa_widest) == max(qaoa_widest)
                 else f"{min(qaoa_widest)}–{max(qaoa_widest)}")

    return [
        "All the numbers below come from three scripts that write their own JSON: the "
        "benchmark harness (benchmarks/harness.py), which runs the three players on fresh "
        "puzzles; a size sweep (quantum/experiments/grover_sweep.py), which builds one "
        "Grover circuit per number of searched cells and runs it three ways — on the ideal "
        "Aer simulator, under the FakeKolkata calibration, and through Mitiq's zero-noise "
        "extrapolation; and the scaling analysis (quantum/experiments/scaling.py), which "
        "extends the same measurements to 9x9 and 16x16. The figures read those files; no "
        "value in them was typed by hand.",

        "The first question is where the quantum circuit stops fitting. On the 4×4 board "
        "each empty cell costs two data qubits, and the oracle needs one flag qubit per "
        "constrained blank, one per same-group blank pair and one phase qubit, so the "
        f"circuit takes {qubit_seq} and {qubit_last} qubits for {blanks_seq} empty "
        f"cells. The {first_above['empty_cells']}-blank point ({first_above['qubits']} "
        f"qubits) is the first past the {sweep['aer_qubit_cap']}-qubit limit of Aer's "
        "matrix product state method, so it can be built and counted but not simulated. "
        "This is the wall the project ran into, and it is a wall made of qubits, not of "
        "seconds.",

        "Figure 13 answers the question the other way round: not what one board costs, but how "
        "the cost grows with size. On the left, Grover's oracle calls grow as the square root of "
        "the search space while brute force grows as the space itself, so the gap widens from "
        f"{grover[0]['speedup']:.1f}× at one empty cell to {float(grover[-1]['speedup']):.0f}× "
        "at eight. On the right, a complete 16×16 board would need "
        f"{int(widest_board['qubits']):,} qubits, "
        f"{round(int(widest_board['qubits']) / 27)} times the 27-qubit device, while a QAOA "
        f"sub-problem on the same board stays at "
        f"{qaoa_span} qubits. "
        "That contrast is why the Hard level optimizes a sub-problem instead of searching the "
        "whole board, and it is the honest limit of what this project can claim.",

        "The second question is what the noise does to the answer once the circuit does run. "
        f"Across the four simulated sizes the ideal simulator returns the correct board with "
        f"probability {ideal_seq} for k = 1, 2, 3 and 4. Under the FakeKolkata calibration "
        f"that falls to {noisy_seq} for k = 1, 2 and 3, so most shots land on a wrong board at "
        "two and three blanks, even though at one and two blanks the most frequent bitstring "
        "is still the right one. Mitiq's zero-noise extrapolation, fitting the folded "
        f"circuits at scales 1, 3 and 5, estimates {mitigated[0][1]:.3f} at k = 1, recovering "
        f"about {mitigated[0][2] * 100:.0f} percent of the lost accuracy, and "
        f"{mitigated[1][1]:.3f} at k = {mitigated[1][0]} "
        f"({mitigated[1][2] * 100:.0f} percent of its gap). The circuit depths are "
        f"{'/'.join(str(rows[k]['circuit_depth']) for k in (1, 2, 3, 4))} for k = 1 to 4, "
        "so the noisy run stops after k = 3 and the folded zero-noise circuits after k = 2; "
        "those points are therefore absent from the figure rather than interpolated.",

        "The race itself is the third question, and it is the one the game is built to show. "
        f"Across the Easy races the classical solver answered in a mean of "
        f"{easy_sum['classical']['time_ms_mean']:.2f} milliseconds using "
        f"{easy_sum['classical']['search_cost_mean']:.0f} rule checks, while Grover used "
        f"{easy_sum['quantum']['search_cost_mean']:.0f} oracle calls and a median of "
        f"{easy_sum['quantum']['time_ms_median']:.0f} milliseconds (mean "
        f"{easy_sum['quantum']['time_ms_mean']:.0f} ms) of simulated circuit time. "
        f"Grover's {easy['runs'][0]['comparison']['grover']['speedup']:.1f}× advantage is real, "
        "but it is an advantage in searches against brute force, not against a solver that "
        "learned where to look. The quantum player still wins the metric the project set out "
        "to measure and loses the stopwatch, because its qubits are simulated on the same "
        "processor as everything else.",

        f"On the Hard races the classical solver was correct in all {len(hard['runs'])} puzzles "
        f"and iterative QAOA in {hard_solved} of {len(hard['runs'])}. QAOA fills every cell "
        "from its own measurements; there is no classical completer. Its approximation "
        "ratio, the share of the best possible expected cost that its distribution achieves, "
        f"is the mean over its steps (per board: "
        f"{', '.join(f'{ratio:.3f}' for ratio in hard_ratios)}), and the committed run "
        f"averages {hard_sum['quantum']['search_cost_mean']:,.0f} circuit evaluations and "
        f"{hard_sum['quantum']['time_ms_mean'] / 1000:.1f} seconds per board. Reading the two "
        "search-cost columns as a draw would therefore be wrong, and the figure is drawn so "
        "that they do not look like one.",
    ]


# ── results table ────────────────────────────────────────────────────────────

TABLE_PPR = ('<w:pPr><w:keepNext w:val="1"/><w:spacing w:before="120" w:after="60" '
             '<w:jc w:val="center"/><w:rPr/></w:pPr>')


def _cell(text: str, header: bool, pid: int) -> str:
    """One table cell in the report's own table style (see Table 4)."""
    border = ('<w:top w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
              '<w:left w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
              '<w:bottom w:color="000000" w:space="0" w:sz="4" w:val="single"/>'
              '<w:right w:color="000000" w:space="0" w:sz="4" w:val="single"/>')
    shaded = '<w:shd w:fill="215e99" w:val="clear"/>' if header else ""
    if header:
        run = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
               'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
               '<w:b w:val="1"/><w:bCs w:val="1"/><w:color w:val="ffffff"/>'
               '<w:sz w:val="20"/><w:szCs w:val="20"/><w:rtl w:val="0"/></w:rPr>')
    else:
        run = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
               'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
               '<w:sz w:val="20"/><w:szCs w:val="20"/><w:rtl w:val="0"/></w:rPr>')
    return (
        f'<w:tc><w:tcPr><w:tcBorders>{border}</w:tcBorders>{shaded}'
        f'<w:tcMar><w:top w:w="60.0" w:type="dxa"/><w:left w:w="90.0" w:type="dxa"/>'
        f'<w:bottom w:w="60.0" w:type="dxa"/><w:right w:w="90.0" w:type="dxa"/></w:tcMar>'
        f'<w:vAlign w:val="center"/></w:tcPr>'
        f'<w:p w:rsidR="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'<w:pPr><w:jc w:val="center"/><w:rPr/></w:pPr>'
        f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{run}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p></w:tc>'
    )


def results_table(rows: list[dict], pid_base: int) -> str:
    """
    Table 5: the scaling measurements, one row per board size.

    Columns are the three quantities the section argues about: what the search
    costs, what the encoding costs, and where the device limit falls. The QAOA
    column is a range because each board was sampled several times.
    """
    headers = ("Board", "Search space", "Brute force", "Grover calls",
               "Full-board qubits", "QAOA sub-problem qubits", "Fits the 27-qubit device")

    def band(algorithm):
        return [row for row in rows if row["algorithm"] == algorithm]

    grover, full, qaoa = band("grover"), band("full-board"), band("qaoa")
    by_k = {int(row["empty_cells"]): row for row in grover}
    k = 8
    widest = by_k[k]
    full_wide = next(row for row in full if row["level"] == "16×16")
    qaoa_sizes = [int(row["qubits"]) for row in qaoa]

    def qaoa_cell(level):
        sizes = [int(row["qubits"]) for row in qaoa if row["level"] == level]
        if not sizes:
            return "—"
        return str(sizes[0]) if len(set(sizes)) == 1 else f"{min(sizes)}–{max(sizes)}"

    body = [
        ("4x4 (Easy)", "4^k, k <= 8", f"{int(widest['brute_force']):,}",
         f"{int(widest['quantum_cost'])}", str(next(
             int(row["qubits"]) for row in full if row["level"] == "4×4")),
         qaoa_cell("4×4"), "No"),
        ("9x9 (Hard)", "9^81", "10^77", "10^38.5",
         str(next(int(row["qubits"]) for row in full if row["level"] == "9×9")),
         qaoa_cell("9×9"), "No"),
        ("16x16", "16^256", "10^308", "10^154",
         str(full_wide["qubits"]), qaoa_cell("16×16"), "No"),
    ]

    widths = (1500, 1400, 1350, 1350, 1500, 1650, 1500)
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    pid = pid_base

    head = '<w:tr><w:trPr><w:tblHeader w:val="1"/></w:trPr>' + "".join(
        _cell(h, True, pid + i) for i, h in enumerate(headers)) + "</w:tr>"
    pid += len(headers)

    out = [head]
    for row in body:
        out.append("<w:tr>" + "".join(
            _cell(value, False, pid + i) for i, value in enumerate(row)) + "</w:tr>")
        pid += len(row)

    return (
        '<w:tbl><w:tblPr><w:tblStyle w:val="Table9"/><w:tblW w:w="10250.0" w:type="dxa"/>'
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


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Insert the benchmark figures into the report")
    parser.add_argument("docx")
    parser.add_argument("--keep", action="store_true", help="write alongside instead of in place")
    args = parser.parse_args(argv)

    with open(SWEEP_JSON) as handle:
        sweep = json.load(handle)
    with open(RACE_JSON) as handle:
        race = json.load(handle)
    scaling = _read_scaling(SCALING_CSV)

    source = args.docx
    target = source if not args.keep else source.replace(".docx", ".figures.docx")

    with zipfile.ZipFile(source) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}

    doc = parts["word/document.xml"].decode("utf-8")
    rels = parts["word/_rels/document.xml.rels"].decode("utf-8")

    # ── drop anything a previous run of this script inserted ────────────────
    # 1. the paragraphs it owns (prose, captions, figure paragraphs);
    for pid in OWNED_IDS:
        doc = re.sub(rf'<w:p [^>]*w14:paraId="{pid}".*?</w:p>', "", doc, flags=re.S)
    # 2. the results table, recognised by its distinctive last column;
    doc = re.sub(r"<w:tbl>(?:(?!</w:tbl>).)*?Fits the 27-qubit device.*?</w:tbl>",
                 "", doc, flags=re.S)
    # 3. its LIST OF FIGURES rows, recognised by their caption text.
    for phrase in (OWN_CAPTIONS):
        doc = re.sub(rf"<w:tr[ >](?:(?!</w:tr>).)*?{re.escape(phrase)}.*?</w:tr>",
                     "", doc, flags=re.S)

    # ── media + relationships ────────────────────────────────────────────────
    added = []
    for png, rel_id in (("benchmark-race.png", "rIdBenchRace"),
                        ("qubit-wall.png", "rIdQubitWall"),
                        ("scaling.png", "rIdScaling")):
        with open(os.path.join(FIG_DIR, png), "rb") as handle:
            parts[f"word/media/{png}"] = handle.read()
        rels = rels.replace("</Relationships>",
                            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/'
                            f'officeDocument/2006/relationships/image" Target="media/{png}"/>'
                            "</Relationships>")
        added.append(f"word/media/{png}")

    next_doc_pr = 16
    bm_base = 90

    # Three figures go in, so the appendix figures move down by three
    # (12,13,14 -> 15,16,17) and Table 5 becomes Table 6.
    #
    # The shift is applied to the *source* numbering, but this script may be
    # re-run on a document it already edited. Walk the target rows backwards
    # first so the numbers are restored to 12/13/14 (or 4/5) before shifting,
    # otherwise a second run would produce 18/19/20.
    shift = {12: 15, 13: 16, 14: 17}
    # The report's own "Table 4" (Grover measurements) lives in 4.7, i.e. after
    # this insert point, so the new table takes 4 and both later tables move up.
    table_shift = {4: 5, 5: 6}

    # Undo a previous run: 15/16/17 -> 12/13/14, 6 -> 5. (The loop variables
    # are named low/high deliberately: `target` below is the output path.)
    for low, high in reversed(list(shift.items())):
        doc = doc.replace(f"Figure {high}", f"Figure {low}")
    doc = doc.replace("Table 6", "Table 5")
    doc = doc.replace("Table 5: Grover", "Table 4: Grover")
    for low, high in reversed(list(shift.items())):
        doc = doc.replace(f'w:anchor="f{high}"', f'w:anchor="f{low}"')
        doc = doc.replace(f'w:name="f{high}"', f'w:name="f{low}"')

    # ── renumber the appendices (text, anchors, bookmarks) ───────────────────
    for old_number in sorted(shift, reverse=True):
        doc = re.sub(rf'w:anchor="f{old_number}"',
                     f'w:anchor="f{shift[old_number]}"', doc)
        doc = re.sub(rf'w:name="f{old_number}"',
                     f'w:name="f{shift[old_number]}"', doc)
    for old_number in sorted(shift, reverse=True):
        doc = re.sub(rf"(<w:t[^>]*>)([^<]*Figure ){old_number}\b",
                     lambda m, o=old_number: f"{m.group(1)}{m.group(2)}{shift[o]}", doc)

    # Table 4 -> 5 -> 6, applied high-to-low so 5 does not become 7.
    for old_number, new_number in sorted(table_shift.items(), reverse=True):
        doc = re.sub(rf"(<w:t[^>]*>)([^<]*Table ){old_number}\b",
                     lambda m, t=new_number: f"{m.group(1)}{m.group(2)}{t}", doc)

    # ── the block to insert at 4.6 ────────────────────────────────────────────
    # Figures are numbered in order of appearance: the circuit-size figure is
    # 12, the scaling figure 13, the race figure 14. Table 5 is the scaling
    # measurement table, so the report's own "Table 5" becomes Table 6.
    caption_wall = CAPTION_WALL.format(n=12)
    caption_scaling = CAPTION_SCALING.format(n=13)
    caption_race = CAPTION_RACE.format(n=14)

    prose = section_prose(sweep, race, scaling)
    blocks = [
        body_paragraph(prose[0], 0x1B0),
        body_paragraph(prose[1], 0x1B1),
        image_paragraph("rIdQubitWall", next_doc_pr, "qubit-wall.png",
                        TEXT_WIDTH_IN, TEXT_WIDTH_IN * 775 / 1736, 0x1B2,
                        "f12", bm_base),
        caption_paragraph(caption_wall, 0x1B3),
        body_paragraph(prose[2], 0x1B4),
        image_paragraph("rIdScaling", next_doc_pr + 1, "scaling.png",
                        TEXT_WIDTH_IN, TEXT_WIDTH_IN * 715 / 1750, 0x1B5,
                        "f13", bm_base + 1),
        caption_paragraph(caption_scaling, 0x1B6),
        table_caption_paragraph(TABLE_CAPTION.format(n=4), 0x1B7),
        results_table(scaling, 0x1C0),
        body_paragraph(prose[3], 0x1B8),
        body_paragraph(prose[4], 0x1B9),
        image_paragraph("rIdBenchRace", next_doc_pr + 2, "benchmark-race.png",
                        TEXT_WIDTH_IN, TEXT_WIDTH_IN * 757 / 1777, 0x1BA,
                        "f14", bm_base + 2),
        caption_paragraph(caption_race, 0x1BB),
        body_paragraph(prose[5], 0x1BC),
    ]
    block = "".join(blocks)

    # Insert after the 4.6 heading. The heading's text is split over several
    # runs in the source, so it is located by joining each paragraph's runs.
    # Two cases are supported:
    #   fresh document  — the yellow placeholder paragraph is replaced;
    #   re-run          — the placeholder is gone, the paragraphs this script
    #                     owns were already removed above, so insert straight
    #                     after the heading.
    paragraphs = list(re.finditer(r"<w:p [^>]*>.*?</w:p>", doc, re.S))
    heading_index = None
    for position, match in enumerate(paragraphs):
        text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", match.group(0)))
        if text.strip().startswith("4.6.") and "Noise Experiments" in text:
            heading_index = position
            break
    if heading_index is None:
        raise SystemExit("section 4.6 not found; refusing to guess where to insert")

    heading_end = paragraphs[heading_index].end()
    placeholder = paragraphs[heading_index + 1]
    placeholder_text = "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", placeholder.group(0)))
    if "[Describe the benchmark harness" in placeholder_text:
        doc = doc[:heading_end] + block + doc[placeholder.end():]
    else:
        doc = doc[:heading_end] + block + doc[heading_end:]

    parts["word/document.xml"] = doc.encode("utf-8")
    parts["word/_rels/document.xml.rels"] = rels.encode("utf-8")

    # ── LIST OF FIGURES rows ──────────────────────────────────────────────────
    parts["word/document.xml"] = _add_toc_rows(parts["word/document.xml"],
                                              caption_wall, caption_scaling,
                                              caption_race)

    os.makedirs(os.path.dirname(os.path.abspath(target)) or ".", exist_ok=True)
    if target == source:
        shutil.copyfile(source, source + ".bak")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts.items():
            out.writestr(name, data)
    print(f"wrote {os.path.relpath(target, REPO_ROOT)}  (+{len(added)} images)")


def _row_text(row: str) -> str:
    return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", row))


def _clone_row(template: str, anchor: str, label: str) -> str:
    """
    Clone a front-matter row: new bookmark anchor, new caption with dot
    leaders, and a live PAGEREF field in the page cell.

    The page number in the source rows is a static digit from Word's original
    pagination. This script cannot recompute pagination, so cloning that digit
    would silently give the new entry the page of the row it was copied from.
    The field is filled on the next Word field update, and it always agrees
    with the bookmark on the figure itself.
    """
    row = re.sub(r'w:anchor="f?\d+"', f'w:anchor="{anchor}"', template)
    field = ('<w:fldSimple w:instr=" PAGEREF ' + anchor + ' \\h ">'
             '<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" '
             'w:hAnsi="Times New Roman"/></w:rPr><w:t>0</w:t></w:r></w:fldSimple>')
    row = re.sub(r"(<w:t[^>]*>)\d+(</w:t>)", lambda m: field, row, count=1)
    row = re.sub(r"(<w:t[^>]*>)[^<]*(</w:t>)",
                 lambda m: f"{m.group(1)}{esc(label)}{m.group(2)}", row, count=1)
    return row


def _front_matter_table(document: str, sentinel: str):
    """Find the table whose rows carry `sentinel` (a figure or table caption)."""
    for match in re.finditer(r"<w:tbl>.*?</w:tbl>", document, re.S):
        if sentinel in match.group(0):
            return match
    return None


def _add_front_matter_rows(document: bytes, table_id: str, anchor_after: str,
                           entries: list[tuple[str, str]]) -> bytes:
    """
    Insert rows into a front-matter table after the row matching `anchor_after`.

    `entries` is a list of (bookmark, label). Leaders are sized so the new rows
    end at the same character column as the longest existing row, which is why
    the dot leaders line up in the page-number column.
    """
    doc = document.decode("utf-8")
    match = _front_matter_table(doc, table_id)
    if match is None:
        return document

    table = match.group(0)
    rows = re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)
    width = max(len(_row_text(row)) for row in rows)
    template = next(row for row in rows if anchor_after in _row_text(row))

    new_rows = []
    for bookmark, label in entries:
        leaders = "." * max(3, width - len(label))
        new_rows.append(_clone_row(template, bookmark, f"{label} {leaders}"))

    anchor_row = next(row for row in rows if anchor_after in _row_text(row))
    updated = table.replace(anchor_row, anchor_row + "".join(new_rows), 1)
    return doc.replace(table, updated, 1).encode("utf-8")


def _add_toc_rows(document: bytes, caption_wall: str, caption_scaling: str,
                  caption_race: str) -> bytes:
    """Add the three figure rows and the one table row to the front matter."""
    # Tables first: the new table caption must not be renumbered by the
    # figure pass, which only rewrites "Figure N".
    # Renumber the two later table rows first, so the row we anchor on still
    # reads "Table 4" when we look for it.
    doc = document.decode("utf-8")
    doc = doc.replace("Table 5: Completed Tasks", "Table 6: Completed Tasks")
    doc = doc.replace("Table 4: Grover Measurements", "Table 5: Grover Measurements")
    document = _add_front_matter_rows(
        doc.encode("utf-8"), "Table 1: Choices of Technologies", "Table 3:",
        [("t4", TABLE_CAPTION.format(n=4))])

    return _add_front_matter_rows(
        document, "Figure 1: React Logo", "Figure 11:",
        [("f12", caption_wall), ("f13", caption_scaling), ("f14", caption_race)])


if __name__ == "__main__":
    main()
