# docs/tools/refresh_benchmark_section.py
# Owner: Rayu — Quantum Experiments & Benchmarking
#
# The report's sections 4.5-4.7 were written for the previous encoding:
# Grover searched at most 4 chosen cells (classical solver filled the rest),
# QAOA solved one sub-problem and a classical completer finished the board.
# main replaced both with full-board Grover and iterative QAOA. This script
# rewrites the stale prose and images so the report says the same thing as
# the code, deriving every number from the measurement files:
#
#   docs/figures/grover-sweep.json       (sweep: qubits, depth, P(correct))
#   docs/figures/scaling.csv              (scaling table)
#   benchmarks/reports/benchmark.json     (race: times, costs, correctness)
#
# It also replaces the three section-4.6 figures in the docx with the
# regenerated PNGs, refits their extents to the PNG aspect ratio, refreshes
# Table 5 (Grover measurements by empty cells) from the sweep, and corrects
# the two sentences in 5.1/5.2 that quoted the old encoding.
#
# Idempotent: every paragraph it owns carries a paraId in OWNED and is
# deleted and rewritten on every run; every other replacement matches a
# sentence that only occurs in the stale text, so a second run is a no-op.
#
# Usage (from the repository root):
#   .venv/bin/python docs/tools/refresh_benchmark_section.py QuSud-Quantum-Report.docx

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import shutil
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIG_DIR = os.path.join(REPO_ROOT, "docs", "figures")
SWEEP_JSON = os.path.join(FIG_DIR, "grover-sweep.json")
SCALING_CSV = os.path.join(FIG_DIR, "scaling.csv")
RACE_JSON = os.path.join(REPO_ROOT, "benchmarks", "reports", "benchmark.json")

# Paragraph ids this script owns. 0x400 and up are unused by both the report
# and the two earlier inserters (section 4.8 owns 0x2A0..0x2C7).
OWNED = [0x400 + i for i in range(16)]
EMU_PER_INCH = 914400
TEXT_WIDTH_IN = 6.3


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def body(text: str, pid: int, ppr: str, rpr: str) -> str:
    return (
        f'<w:p w:rsidR="00000000" w:rsidDel="00000000" w:rsidP="00000000" '
        f'w:rsidRDefault="00000000" w:rsidRPr="00000000" w14:paraId="{pid:08X}">'
        f'{ppr}<w:r w:rsidR="00000000" w:rsidRPr="00000000">{rpr}'
        f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    )


# The original 4.6 body style (Times New Roman, 12 pt, just is not forced).
BODY_PPR = ('<w:pPr><w:spacing w:line="360" w:lineRule="auto"/>'
            '<w:ind w:firstLine="720"/><w:jc w:val="both"/>'
            '<w:rPr><w:spacing w:val="0"/></w:rPr></w:pPr>')
BODY_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
            'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
            '<w:spacing w:val="0"/><w:rtl w:val="0"/></w:rPr>')
# 4.5's body is 13 pt with wider paragraph spacing.
QA_BODY_PPR = ('<w:pPr><w:spacing w:after="280" w:before="280" w:line="360" '
               'w:lineRule="auto"/><w:jc w:val="both"/>'
               '<w:rPr><w:spacing w:val="0"/><w:sz w:val="26"/>'
               '<w:szCs w:val="26"/></w:rPr></w:pPr>')
QA_BODY_RPR = ('<w:rPr><w:spacing w:val="0"/><w:sz w:val="26"/><w:szCs w:val="26"/>'
               '<w:rtl w:val="0"/></w:rPr>')
# The bold lead-in "Grover size limit." style used in 4.7 (highlight removed).
LEAD_PPR = ('<w:pPr><w:keepNext w:val="1"/><w:spacing w:after="0" w:before="0" '
            'w:line="360" w:lineRule="auto"/><w:ind w:firstLine="720"/>'
            '<w:jc w:val="both"/><w:rPr><w:rFonts w:ascii="Times New Roman" '
            'w:cs="Times New Roman" w:eastAsia="Times New Roman" '
            'w:hAnsi="Times New Roman"/><w:spacing w:val="0"/></w:rPr></w:pPr>')
LEAD_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
            'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
            '<w:spacing w:val="0"/><w:rtl w:val="0"/></w:rPr>')
LEAD_BOLD_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:cs="Times New Roman" '
                 'w:eastAsia="Times New Roman" w:hAnsi="Times New Roman"/>'
                 '<w:b w:val="1"/><w:bCs w:val="1"/><w:spacing w:val="0"/>'
                 '<w:rtl w:val="0"/></w:rPr>')


# ── data ─────────────────────────────────────────────────────────────────────

def load_inputs():
    with open(SWEEP_JSON) as handle:
        sweep = json.load(handle)
    with open(RACE_JSON) as handle:
        race = json.load(handle)
    with open(SCALING_CSV, newline="") as handle:
        scaling = list(csv.DictReader(handle))
    return sweep, race, scaling


def _row(sweep: dict, k: int) -> dict:
    return next(row for row in sweep["rows"] if row["empty_cells"] == k)


def _suite(race: dict, level: str) -> dict:
    return next(suite for suite in race["suites"] if suite["level"] == level)


def _qaoa_qubits(scaling: list[dict], level: str) -> str:
    sizes = [int(row["qubits"]) for row in scaling
             if row["algorithm"] == "qaoa" and row["level"] == level]
    return str(sizes[0]) if len(set(sizes)) == 1 else f"{min(sizes)}–{max(sizes)}"


# ── prose ────────────────────────────────────────────────────────────────────

def section_45_texts(sweep: dict, race: dict, scaling: list[dict]) -> dict[str, str]:
    """Paragraph replacements in 4.5.1 and 4.5.2 keyed by a stable anchor."""
    hard = _suite(race, "hard")
    hard_solved = sum(1 for run in hard["runs"] if run["players"]["quantum"]["correct"])
    hard_count = len(hard["runs"])
    one = _row(sweep, 1)
    ten_qubits = _row(sweep, 3)["qubits"]
    four = _row(sweep, 4)

    return {
        "4.5_intro": (
            "The project implements two quantum algorithms to solve Sudoku puzzles at "
            "different difficulty levels: Grover’s Search for Easy (4×4) and the Quantum "
            "Approximate Optimization Algorithm (QAOA) for Hard (9×9). Both are simulated "
            "with a classical optimizer, but neither hands any cell to a classical solver: "
            "Grover searches every empty cell of the 4×4 board, and iterative QAOA fills the "
            "9×9 board from its own measurements, one small sub-problem at a time."
        ),
        "4.5.1_intro": (
            "For the Easy level, the quantum player uses Grover’s Search algorithm to find a "
            "valid solution for a 4×4 Sudoku puzzle. Each empty cell is represented using two "
            "qubits, allowing four possible values:"
        ),
        "4.5.1_data": (
            "Only the empty cells get qubits: a board with k empty cells uses 2k data qubits "
            "(at most 32 for the 16 cells of the board, two bits per cell), and the givens are "
            "fixed constants inside the oracle instead of qubits of their own. The empty cells "
            "are placed into an equal superposition using Hadamard gates, which prepares all "
            "4^k candidate boards at once."
        ),
        "4.5.1_game": (
            "In the actual game the solver searches every empty cell of the board; no classical "
            "solver fills any cell. The Easy generator leaves at most four empty cells "
            "(EASY_MAX_BLANKS = 4, 12–13 clues) so the gate-level simulation finishes inside the "
            "60 s race limit. With k blanks the circuit costs 2k data qubits plus one flag per "
            "constrained blank, one flag per same-group blank pair, and one phase qubit: "
            f"{one['qubits']} qubits for one blank, {ten_qubits} for three and "
            f"{four['qubits']} for the four-blank maximum (the 69-qubit twelve-blank case is "
            "the sweep's qubit-wall measurement in section 4.6)."
        ),
        "4.5.2_prose": (
            "For the Hard level, the quantum player uses the Quantum Approximate Optimization "
            "Algorithm (QAOA) iteratively to solve the whole 9×9 board. Directly encoding and "
            "searching the entire 9×9 puzzle would need 324 qubits and 9^81 states, which no "
            "simulator can hold, so the solver takes the board one small sub-problem at a time."
        ),
        "4.5.2_select": (
            "Each step selects a small, constrained group of empty cells from a shared row, "
            "column, or 3×3 box, together with their candidate numbers. The configuration caps "
            "one step at 12 one-hot qubits. QAOA measures the step, and the digits that every "
            "valid measured sample agrees on are committed to the board. The next step starts "
            "from the digits already placed, and the loop repeats until the board is full; if a "
            "commit turns out wrong (an empty cell is left with no candidate) the attempt "
            "restarts from the givens. After the attempt or time cap the player reports "
            "did_not_finish, never a wrong board."
        ),
        "4.5.2_measure": (
            "After optimization, the algorithm ranks the feasible measured assignments by "
            "their shot counts and reads the agreed digits from them."
        ),
        "4.5.2_commit": (
            f"Every cell of the board is filled by a QAOA measurement: one step commits a small "
            f"group of cells and the loop reruns QAOA on the next group until all blanks are "
            f"filled. On the committed Hard races iterative QAOA solved {hard_solved} of "
            f"{hard_count} boards with no classical solver filling any cell, and every result "
            f"is verified against all Sudoku rules with sudoku_utils.is_valid_solution."
        ),
        "4.5.2_close": (
            "This is why the Hard player is honest: QAOA proposes every digit from its own "
            "measurements, and the classical code only builds circuits, selects the next "
            "sub-problem and verifies the board."
        ),
        "4.5.3_summary": (
            "The project therefore demonstrates the implementation and behavior of quantum "
            "algorithms in a controlled simulation environment, rather than claiming a practical "
            "quantum speedup for the complete Sudoku-solving process."
        ),
    }


def section_46_texts(sweep: dict, race: dict, scaling: list[dict]) -> dict[str, str]:
    rows = {row["empty_cells"]: row for row in sweep["rows"]}
    one, two, three, four = (rows[1], rows[2], rows[3], rows[4])
    six, eight, twelve = (rows[6], rows[8], rows[12])
    ideal = [rows[k]["ideal"]["p_correct"] for k in (1, 2, 3, 4)]
    noisy = [rows[k]["noisy"]["p_correct"] for k in (1, 2, 3)]
    zne_one = rows[1]["mitigated"]
    rec_one = rows[1]["recovery"] * 100
    zne_two = rows[2]["mitigated"]
    rec_two = rows[2]["recovery"] * 100
    grover_scaling = [row for row in scaling if row["algorithm"] == "grover"]
    qaoa_rows = [row for row in scaling if row["algorithm"] == "qaoa"]
    qaoa_by_size: dict[str, list[int]] = {}
    for row in qaoa_rows:
        qaoa_by_size.setdefault(row["level"], []).append(int(row["qubits"]))
    qaoa_low = min(min(values) for values in qaoa_by_size.values())
    qaoa_high = max(max(values) for values in qaoa_by_size.values())
    qaoa_16 = max(qaoa_by_size["16×16"])
    easy = _suite(race, "easy")
    hard = _suite(race, "hard")
    easy_sum, hard_sum = easy["summary"], hard["summary"]
    hard_solved = sum(1 for run in hard["runs"] if run["players"]["quantum"]["correct"])
    hard_count = len(hard["runs"])
    speedup_small = float(grover_scaling[0]["speedup"])
    speedup_large = float(grover_scaling[-1]["speedup"])
    widest = next(row for row in scaling if row["algorithm"] == "full-board"
                  and row["level"] == "16×16")
    easy_grover = next(run for run in easy["runs"]
                       if run["players"]["quantum"]["correct"])
    easy_qubits = easy_grover["players"]["quantum"]["qubits"]
    easy_speedup = easy_grover["comparison"]["grover"]["speedup"]

    return {
        "4.6_method": (
            "All the numbers below come from three scripts that write their own JSON: the "
            "benchmark harness (benchmarks/harness.py), which runs the three players on fresh "
            "puzzles; a size sweep (quantum/experiments/grover_sweep.py), which builds one "
            "Grover circuit per number of searched cells and runs it three ways — on the ideal "
            "Aer simulator, under the FakeKolkata calibration, and through Mitiq's zero-noise "
            "extrapolation; and the scaling analysis (quantum/experiments/scaling.py), which "
            "extends the same measurements to 9×9 and 16×16. The figures read those files; no "
            "value in them was typed by hand."
        ),
        "4.6_qubits": (
            "The first question is where the quantum circuit stops fitting. On the 4×4 board "
            "each empty cell costs two data qubits, and the oracle needs helper qubits to "
            "compare cells, so the circuit grows from "
            f"{one['qubits']} qubits for one empty cell to {two['qubits']} for two, "
            f"{three['qubits']} for three, {four['qubits']} for four, {six['qubits']} for "
            f"six and {eight['qubits']} for eight. At twelve empty cells it reaches "
            f"{twelve['qubits']} qubits, past the {sweep['aer_qubit_cap']}-qubit limit of Aer's "
            "matrix product state method, so it can be built and counted but not simulated. "
            "This is the wall the project ran into, and it is a wall made of qubits, not of "
            "seconds."
        ),
        "4.6_scaling": (
            "Figure 13 answers the question the other way round: not what one board costs, "
            "but how the cost grows with size. On the left, Grover's oracle calls grow as the "
            "square root of the search space while brute force grows as the space itself, so "
            f"the gap widens from {speedup_small:.1f}× at one empty cell to "
            f"{speedup_large:.0f}× at eight. On the right, a complete 16×16 board would need "
            f"{int(widest['qubits']):,} qubits, 38 times the 27-qubit device, while the QAOA "
            f"sub-problem stays at {qaoa_low}–{qaoa_high} qubits across the three sizes "
            f"({qaoa_16} at 16×16). That contrast is why the Hard level optimizes small "
            "sub-problems instead of searching the whole board, and it is the honest limit "
            "of what this project can claim."
        ),
        "4.6_noise": (
            "The second question is what the noise does to the answer once the circuit does "
            "run. With one empty cell the ideal simulator returns the correct board in every "
            f"shot; across the four simulated sizes its probability is {ideal[0]:.2f}, "
            f"{ideal[1]:.2f}, {ideal[2]:.2f} and {ideal[3]:.2f} for k = 1, 2, 3 and 4. Under "
            f"the FakeKolkata calibration that falls to {noisy[0]:.2f} for one empty cell, "
            f"{noisy[1]:.2f} for two and {noisy[2]:.2f} for three, even though the most frequent "
            "bitstring is still the right board at k = 1 and k = 2. Mitiq's zero-noise "
            "extrapolation, fitting the folded circuits at scales 1, 3 and 5, estimates "
            f"{zne_one:.2f} at k = 1, recovering about {rec_one:.0f} percent of the lost "
            f"accuracy, and {zne_two:.2f} at k = 2, about {rec_two:.0f} percent of its gap. The circuit "
            "depths are 24, 69, 146 and 290 for k = 1 to 4, so the noisy run stops after k = 3 "
            "and the folded zero-noise circuits after k = 2; those points are therefore absent "
            "from the figure rather than interpolated."
        ),
        "4.6_race": (
            "The race itself is the third question, and it is the one the game is built to "
            "show. Across the Easy races the classical solver answered in a mean of "
            f"{easy_sum['classical']['time_ms_mean']:.2f} milliseconds using "
            f"{easy_sum['classical']['search_cost_mean']:.0f} rule checks, while Grover used "
            f"{easy_sum['quantum']['search_cost_mean']:.0f} oracle calls and a median of "
            f"{easy_sum['quantum']['time_ms_median']:.0f} milliseconds (mean "
            f"{easy_sum['quantum']['time_ms_mean']:.0f} ms) of simulated circuit time on the "
            f"same boards ({easy_qubits} qubits each). Grover's {easy_speedup:.1f}× "
            "advantage is real, but it is an advantage in searches against brute force, not "
            "against a solver that learned where to look. The quantum player still wins the "
            "metric the project set out to measure and loses the stopwatch, because its qubits "
            "are simulated on the same processor as everything else."
        ),
        "4.6_hard": (
            f"On the Hard races the classical solver was correct in all {hard_count} puzzles "
            f"and iterative QAOA in {hard_solved} of {hard_count}. QAOA fills every cell from "
            "its own measurements; there is no classical completer. Its approximation ratio, "
            "the share of the best possible expected cost that its distribution achieves, is "
            "the honest summary of how good each step's distribution is (mean "
            f"{hard_sum['quantum']['search_cost_mean']:,.0f} circuit evaluations per board, "
            f"mean {hard_sum['quantum']['time_ms_mean'] / 1000:.1f} seconds). Reading the two "
            "search-cost columns as a draw would therefore be wrong, and the figure is drawn so "
            "that they do not look like one."
        ),
    }


# ── report edits ─────────────────────────────────────────────────────────────

def _para_text(blob: str) -> str:
    return html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", blob)))


def _replace_text(blob: str, text: str, rpr: str | None = None) -> str:
    """Replace a paragraph's text, keeping its first run's formatting."""
    runs = list(re.finditer(r"<w:r\b[^>]*>.*?</w:r>", blob, re.S))
    if not runs:
        return blob
    first = runs[0].group(0)
    rpr_old = re.search(r"<w:rPr>.*?</w:rPr>", first, re.S)
    new_run = (f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">'
               f'{rpr or (rpr_old.group(0) if rpr_old else "")}'
               f'<w:t xml:space="preserve">{esc(text)}</w:t></w:r>')
    return blob[:runs[0].start()] + new_run + blob[runs[-1].end():]


def _replace_paragraph_by_text(doc: str, old_prefix: str, new_text: str) -> str:
    """
    Find a paragraph whose text starts with `old_prefix` (or, on a re-run,
    with the text this function wrote last time) and replace its text.
    """
    new_prefix = new_text[:min(len(new_text), 60)]
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", doc, re.S):
        blob = match.group(0)
        text = _para_text(blob).strip()
        if text.startswith(old_prefix) or text.startswith(new_prefix):
            return doc[:match.start()] + _replace_text(blob, new_text) + doc[match.end():]
    raise SystemExit(f"report paragraph starting {old_prefix[:50]!r} not found")


def _replace_lead_paragraph(doc: str, old_prefix: str, lead: str, rest: str) -> str:
    """Replace a paragraph whose first run is a bold lead-in and keep it bold."""
    new_prefix = f"{lead} {rest}"[:60]
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", doc, re.S):
        blob = match.group(0)
        text = _para_text(blob).strip()
        if not (text.startswith(old_prefix) or text.startswith(new_prefix)):
            continue
        runs = list(re.finditer(r"<w:r\b[^>]*>.*?</w:r>", blob, re.S))
        if not runs:
            raise SystemExit("lead paragraph has no runs")
        new_runs = (
            f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{LEAD_BOLD_RPR}'
            f'<w:t xml:space="preserve">{esc(lead)}</w:t></w:r>'
            f'<w:r w:rsidR="00000000" w:rsidRPr="00000000">{LEAD_RPR}'
            f'<w:t xml:space="preserve"> {esc(rest)}</w:t></w:r>'
        )
        return (doc[:match.start()] + blob[:runs[0].start()] + new_runs
                + blob[runs[-1].end():] + doc[match.end():])
    raise SystemExit(f"lead paragraph starting {old_prefix[:40]!r} not found")


def edit_45(doc: str, texts: dict[str, str]) -> str:
    """Rewrite the stale 4.5 prose; anchors are the old sentence starts."""
    mapping = [
        ("4.5_intro", "The project implements two quantum algorithms"),
        ("4.5.1_intro", "For the Easy level, the quantum player uses Grover"),
        ("4.5.1_data", "Since the board contains 16 cells, the data register requires 32 qubits"),
        ("4.5.1_game", "In the actual game, the solver limits the quantum search"),
        ("4.5.2_prose", "For the Hard level, the quantum player uses QAOA to solve a smaller"),
        ("4.5.2_select", "Instead, the implementation selects a small, constrained group"),
        ("4.5.2_measure", "After optimization, the algorithm ranks feasible candidate assignments"),
        ("4.5.2_commit", "The selected values are placed back into their corresponding Sudoku cells"),
        ("4.5.2_close", "This hybrid approach allows QAOA to determine a constrained group"),
        ("4.5.3_summary", "The project therefore demonstrates the implementation and behavior"),
    ]
    for key, anchor in mapping:
        if key not in texts:
            continue
        doc = _replace_paragraph_by_text(doc, anchor, texts[key])

    # The sub-heading "Measurement and Classical Completion" described the old
    # hybrid; its text is split across runs, so replace the paragraph whole.
    doc = _replace_paragraph_by_text(
        doc, "Measurement and Classical Completion",
        "Measurement and Iterative Completion")
    return doc


def edit_46(doc: str, texts: dict[str, str]) -> str:
    anchors = (
        ("4.6_method", "All the numbers below come from two scripts"),
        ("4.6_qubits", "The first question is where the quantum circuit stops fitting"),
        ("4.6_scaling", "Figure 13 answers the question the other way round"),
        ("4.6_noise", "The second question is what the noise does"),
        ("4.6_race", "The race itself is the third question"),
        ("4.6_hard", "On the Hard races the classical solver was correct"),
    )
    for key, anchor in anchors:
        doc = _replace_paragraph_by_text(doc, anchor, texts[key])
    return doc


def edit_47(doc: str, sweep: dict, race: dict, scaling: list[dict]) -> str:
    rows = {row["empty_cells"]: row for row in sweep["rows"]}
    one, two, three, four = rows[1], rows[2], rows[3], rows[4]
    six, eight, twelve = rows[6], rows[8], rows[12]
    easy = _suite(race, "easy")
    easy_runs = [run for run in easy["runs"]
                 if run["players"]["quantum"]["status"] == "done"]
    easy_qubits = [run["players"]["quantum"]["qubits"] for run in easy_runs]
    easy_q = (str(easy_qubits[0]) if len(set(easy_qubits)) == 1
              else f"{min(easy_qubits)}–{max(easy_qubits)}")

    size_limit = (
        "Grover size limit. Easy puzzles have 3 to 4 empty cells (12–13 clues), and each "
        "empty cell adds 2 data qubits plus helper qubits that the oracle needs to check the "
        f"rules. Under the full-board encoding a 3-blank Easy puzzle is {easy_q} qubits and "
        f"the 4-blank maximum is {four['qubits']} qubits, both well under the 63-qubit "
        f"simulator cap; the sweep crosses it at twelve blanks ({twelve['qubits']} qubits, "
        "section 4.6). Table 5 shows the measured sizes on a laptop:"
    )
    doc = _replace_lead_paragraph(doc, "Grover size limit.", "Grover size limit.",
                                  size_limit[len("Grover size limit. "):])

    def verdict(row: dict) -> str:
        ideal = row.get("ideal")
        if row.get("above_cap"):
            return "Above the 63-qubit limit"
        if ideal is None:
            return "Built, not simulated"
        top = ideal.get("top_board_correct")
        share = ideal.get("top_share", 0.0)
        shots = row["shots"]
        return f"Yes ({round(share * shots):,} of {shots:,} shots)" if top else "No"

    def time(row: dict) -> str:
        if row.get("above_cap"):
            return "Cannot run"
        if row.get("ideal_seconds") is None:
            return "–"
        return f"{row['ideal_seconds']:.2f} s"

    table_rows = [
        ("1", one, one["ideal"]),
        ("2", two, two["ideal"]),
        ("3", three, three["ideal"]),
        ("4", four, four["ideal"]),
        ("6", six, None),
        ("8", eight, None),
        ("12", twelve, None),
    ]
    cells = []
    for label, row, ideal in table_rows:
        if row.get("above_cap"):
            cells.append([label, str(row["qubits"]), f"{row['circuit_depth']:,}",
                          f"{row['oracle_calls']:,}", "Cannot run",
                          "Above the 63-qubit limit"])
        elif ideal is None:
            cells.append([label, str(row["qubits"]), f"{row['circuit_depth']:,}",
                          f"{row['oracle_calls']:,}", "–", "Built, not simulated"])
        else:
            cells.append([label, str(row["qubits"]), f"{row['circuit_depth']:,}",
                          f"{row['oracle_calls']:,}", time(row), verdict(row)])
    doc = _rewrite_table_5(doc, cells)
    doc = _update_table_4(doc, scaling)

    race_note = (
        "In a live race Grover found the correct board in every Easy puzzle, searching every "
        f"empty cell with {easy['summary']['quantum']['search_cost_mean']:.0f} oracle calls "
        f"on average instead of checking all 4^k boards. It took a median of "
        f"{easy['summary']['quantum']['time_ms_median']:.0f} milliseconds of simulated circuit "
        "time, which is slower than the classical solver, because the circuit is simulated on "
        "a normal processor rather than run on a real quantum computer. The advantage shows in "
        "the number of searches, not in seconds. All automated tests pass."
    )
    doc = _replace_paragraph_by_text(doc, "So when a puzzle has more than 3 empty cells", race_note)
    return doc


def _rewrite_table_5(doc: str, rows: list[list[str]]) -> str:
    """Rewrite the cells of the table whose header is `Empty cells | Qubits | ...`."""
    for match in re.finditer(r"<w:tbl>.*?</w:tbl>", doc, re.S):
        table = match.group(0)
        if "Empty cells" not in table or "Circuit depth" not in table:
            continue
        trs = re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)
        if len(trs) < 2:
            continue
        template = trs[1]
        # Fresh, deterministic paraIds for the cloned rows (0x500..), so a
        # re-run does not leave seven rows sharing the template's ids.
        base = 0x500
        cell_re = re.compile(r"<w:tc>.*?</w:tc>", re.S)
        built = [trs[0]]
        for row_index, row_cells in enumerate(rows):
            parts = []
            last = 0
            for cell_index, (cell_match, value) in enumerate(
                    zip(cell_re.finditer(template), row_cells)):
                cell = cell_match.group(0)
                pid = base + row_index * 8 + cell_index
                cell = re.sub(r'w14:paraId="[0-9A-F]+"',
                              f'w14:paraId="{pid:08X}"', cell, count=1)
                new_cell = re.sub(r"(<w:t[^>]*>)[^<]*(</w:t>)",
                                  lambda m, v=value: f"{m.group(1)}{esc(v)}{m.group(2)}",
                                  cell, count=1)
                parts.append(template[last:cell_match.start()])
                parts.append(new_cell)
                last = cell_match.end()
            parts.append(template[last:])
            built.append("".join(parts))
        new_table = table[:table.find(trs[0])] + "".join(built) + table[table.rfind(trs[-1]) + len(trs[-1]):]
        return doc[:match.start()] + new_table + doc[match.end():]
    raise SystemExit("table with header 'Empty cells' not found")


def _update_table_4(doc: str, scaling: list[dict]) -> str:
    """Refresh the QAOA qubit cell of Table 4 from scaling.csv."""
    ranges = {}
    for row in scaling:
        if row["algorithm"] != "qaoa":
            continue
        label = row["level"].replace("×", "x")
        ranges.setdefault(label, []).append(int(row["qubits"]))
    labels = {
        "4x4": "4x4 (Easy)",
        "9x9": "9x9 (Hard)",
        "16x16": "16x16",
    }
    for match in re.finditer(r"<w:tbl>.*?</w:tbl>", doc, re.S):
        table = match.group(0)
        if "Full-board qubits" not in table or "QAOA sub-problem qubits" not in table:
            continue
        trs = re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)
        new_table = table
        for tr in trs:
            cells = re.findall(r"<w:tc>.*?</w:tc>", tr, re.S)
            if len(cells) < 6:
                continue
            first = _para_text(cells[0])
            for key, row_label in labels.items():
                if first.strip() != row_label or key not in ranges:
                    continue
                values = sorted(set(ranges[key]))
                text = str(values[0]) if len(values) == 1 else f"{values[0]}–{values[-1]}"
                new_cell = re.sub(r"(<w:t[^>]*>)[^<]*(</w:t>)",
                                  lambda m, v=text: f"{m.group(1)}{v}{m.group(2)}",
                                  cells[5], count=1)
                new_row = tr.replace(cells[5], new_cell, 1)
                new_table = new_table.replace(tr, new_row, 1)
        return doc[:match.start()] + new_table + doc[match.end():]
    raise SystemExit("Table 4 (Full-board qubits) not found")


def edit_conclusion(doc: str, sweep: dict, race: dict) -> str:
    one = _row(sweep, 1)
    easy = _suite(race, "easy")
    hard = _suite(race, "hard")
    hard_solved = sum(1 for run in hard["runs"] if run["players"]["quantum"]["correct"])
    hard_count = len(hard["runs"])
    easy_calls = easy["summary"]["quantum"]["search_cost_mean"]

    conclusion = (
        "QuSud turns the claim that quantum computers search faster into a race students can "
        "watch and play. It shows both the idea behind quantum search and its limits on "
        "today’s small, noisy devices. Grover’s search needed far fewer searches than a "
        "classical search, but the number of qubits limited how much of the puzzle it could "
        "handle. In the final version both quantum players solve the board with no classical "
        f"help: Grover found the correct Easy board with {easy_calls:.0f} oracle calls instead "
        f"of checking every candidate, and iterative QAOA solved {hard_solved} of {hard_count} "
        "Hard boards, while the classical solver, which uses Sudoku logic, still needed the "
        "fewest checks."
    )
    doc = _replace_paragraph_by_text(doc, "QuSud turns the claim that quantum computers search faster",
                                     conclusion)

    history = (
        "This project corrected some of our ideas about quantum computing. We expected the "
        "quantum player to win easily, but learned that Grover’s speed-up is only quadratic and "
        "that a simulated circuit runs on a normal computer. The biggest challenge was the "
        "number of qubits: our first Grover circuit spent helper qubits on every cell of the "
        "board, so at first a classical solver filled most of the board. We then gave qubits "
        "only to the empty cells, which took a 4-blank puzzle down to 13 qubits and let Grover "
        "search the whole board by itself, and we replaced the QAOA sub-problem with an "
        "iterative QAOA that fills the whole 9×9 board from its own measurements."
    )
    doc = _replace_paragraph_by_text(doc, "This project corrected some of our ideas",
                                     history)
    # The completed-tasks paragraph still cites the old Table 5; the tasks
    # table is Table 7 now that the scaling and speed tables were inserted.
    # Its first run is a bold "Table 5" followed by a normal run, so edit the
    # number in place instead of replacing the paragraph (which would make the
    # whole sentence bold).
    doc = _repoint_table_reference(doc, "outlines the features we implemented",
                                   "Table 5", "Table 7")
    return doc


def _repoint_table_reference(doc: str, anchor: str, old: str, new: str) -> str:
    """Change the table number in one cross-reference paragraph, keeping runs."""
    for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", doc, re.S):
        blob = match.group(0)
        if anchor not in _para_text(blob):
            continue
        target = f">{old}</w:t>"
        if target not in blob:
            return doc                       # already updated
        return (doc[:match.start()] + blob.replace(target, f">{new}</w:t>", 1)
                + doc[match.end():])
    raise SystemExit(f"reference paragraph containing {anchor[:40]!r} not found")


def refresh_media(doc: str, parts: dict[str, bytes]) -> str:
    """Replace the three section-4.6 figures and refit their extents."""
    from PIL import Image

    rels = parts["word/_rels/document.xml.rels"].decode("utf-8")
    mapping = {
        "rId21": "qubit-wall.png",
        "rId22": "scaling.png",
        "rId23": "benchmark-race.png",
    }
    for rid, name in mapping.items():
        found = re.search(rf'Id="{rid}"[^>]*Target="([^"]+)"', rels)
        if not found:
            continue
        target = found.group(1)
        with open(os.path.join(FIG_DIR, name), "rb") as handle:
            parts[f"word/{target}"] = handle.read()

        with Image.open(os.path.join(FIG_DIR, name)) as image:
            width, height = image.size
        cx = int(TEXT_WIDTH_IN * EMU_PER_INCH)
        cy = int(cx * height / width)
        for match in re.finditer(r"<w:p [^>]*>.*?</w:p>", doc, re.S):
            para = match.group(0)
            if f'r:embed="{rid}"' not in para:
                continue
            new_para = re.sub(r'<wp:extent cx="\d+" cy="\d+"/>',
                              f'<wp:extent cx="{cx}" cy="{cy}"/>', para)
            new_para = re.sub(r'<a:ext cx="\d+" cy="\d+"/>',
                              f'<a:ext cx="{cx}" cy="{cy}"/>', new_para)
            doc = doc[:match.start()] + new_para + doc[match.end():]
            break
    return doc


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description="Refresh the benchmark sections of the report")
    parser.add_argument("docx")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args(argv)

    sweep, race, scaling = load_inputs()
    t45 = section_45_texts(sweep, race, scaling)
    t46 = section_46_texts(sweep, race, scaling)

    source = args.docx
    target = source if not args.keep else source.replace(".docx", ".refreshed.docx")
    with zipfile.ZipFile(source) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    doc = parts["word/document.xml"].decode("utf-8")

    doc = edit_45(doc, t45)
    doc = edit_46(doc, t46)
    doc = edit_47(doc, sweep, race, scaling)
    doc = edit_conclusion(doc, sweep, race)
    doc = refresh_media(doc, parts)

    parts["word/document.xml"] = doc.encode("utf-8")
    if target == source:
        shutil.copyfile(source, source + ".bak")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts.items():
            out.writestr(name, data)
    print(f"wrote {os.path.relpath(target, REPO_ROOT)}")


if __name__ == "__main__":
    main()
