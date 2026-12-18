"""Tests for the report figures drawn by ``benchmarks/figures.py``.

Run from the repository root:

    python -m unittest benchmarks.tests.test_figures

The figure functions are exercised on the measurement files that exist in the
repository, into a temporary directory: the tests check that the committed
data has the shape the drawing code reads and that a real PNG comes out, not
that the picture looks a particular way.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from benchmarks import figures
except ImportError:                       # matplotlib not installed
    figures = None

RACE_JSON = REPO_ROOT / "benchmarks" / "reports" / "benchmark.json"
SWEEP_JSON = REPO_ROOT / "docs" / "figures" / "grover-sweep.json"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _load(path):
    with open(path) as handle:
        return json.load(handle)


def _is_png(path):
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return False
    with open(path, "rb") as handle:
        return handle.read(len(PNG_MAGIC)) == PNG_MAGIC


@unittest.skipIf(figures is None, "matplotlib is not installed")
class TimeLabelTests(unittest.TestCase):
    def test_milliseconds_below_one_render_as_microseconds(self):
        self.assertEqual(figures._time_label(0.4), "400 µs")

    def test_milliseconds_render_as_milliseconds(self):
        self.assertEqual(figures._time_label(153.2), "153 ms")

    def test_a_second_or_more_renders_in_seconds(self):
        self.assertEqual(figures._time_label(14400), "14.4 s")

    def test_the_unit_boundaries_round_the_way_the_axis_expects(self):
        self.assertEqual(figures._time_label(0.999), "999 µs")
        self.assertEqual(figures._time_label(1000), "1.0 s")


@unittest.skipIf(figures is None, "matplotlib is not installed")
class MeasuredDataShapeTests(unittest.TestCase):
    """The fields the drawing code indexes must be present and the right kind."""

    @classmethod
    def setUpClass(cls):
        missing = [str(path) for path in (RACE_JSON, SWEEP_JSON) if not path.exists()]
        if missing:
            raise unittest.SkipTest(
                "measurement files not present (fresh checkout?): " + ", ".join(missing))
        cls.race = _load(RACE_JSON)
        cls.sweep = _load(SWEEP_JSON)

    def test_every_race_run_carries_the_three_players(self):
        runs = [run for suite in self.race["suites"] for run in suite["runs"]]
        self.assertTrue(runs, "the race report has no runs")
        for run in runs:
            self.assertEqual(set(run["players"]), {"human", "classical", "quantum"})
            self.assertIn("level", run)
            self.assertIn("comparison", run)

    def test_the_simulated_typist_is_flagged_simulated(self):
        for suite in self.race["suites"]:
            for run in suite["runs"]:
                self.assertTrue(run["players"]["human"]["simulated"])
                self.assertIsInstance(run["players"]["human"]["time_ms"], (int, float))

    def test_the_race_figure_reads_one_comparison_block_per_level(self):
        for suite in self.race["suites"]:
            key = "grover" if suite["level"] == "easy" else "qaoa"
            for run in suite["runs"]:
                self.assertIn(key, run["comparison"])

    def test_each_sweep_row_carries_the_fields_the_wall_figure_plots(self):
        self.assertIn("aer_qubit_cap", self.sweep)
        self.assertTrue(self.sweep["rows"], "the sweep report has no rows")
        for row in self.sweep["rows"]:
            for field in ("empty_cells", "qubits", "circuit_depth",
                          "above_cap", "ideal", "noisy", "mitigated", "recovery"):
                self.assertIn(field, row)
            self.assertIsInstance(row["above_cap"], bool)
            self.assertIsInstance(row["qubits"], int)
            self.assertIsInstance(row["circuit_depth"], int)

    def test_a_measured_row_has_a_quality_block_and_an_unmeasured_one_is_null(self):
        for row in self.sweep["rows"]:
            if row["above_cap"]:
                self.assertIsNone(row["ideal"])
                self.assertIsNone(row["noisy"])
                self.assertIsNone(row["mitigated"])
            elif row["ideal"] is not None:
                self.assertIsInstance(row["ideal"]["p_correct"], float)
            elif row["noisy"] is not None:
                # A noisy run needs an ideal one beside it to measure the gap.
                self.assertIsNotNone(row["ideal"])
            if row["noisy"] is not None:
                self.assertIsInstance(row["noisy"]["p_correct"], float)
            if row["mitigated"] is not None:
                self.assertIsInstance(row["mitigated"], float)
                self.assertIsInstance(row["recovery"], float)
                self.assertEqual(len(row["depth_by_scale"]), len(self.sweep["scale_factors"]))
            else:
                # ZNE can stop before noisy sampling does (the folded circuits
                # are deeper); it must not leave a recovery without a value.
                self.assertIsNone(row["recovery"])


@unittest.skipIf(figures is None, "matplotlib is not installed")
class FigureRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = [str(path) for path in (RACE_JSON, SWEEP_JSON) if not path.exists()]
        if missing:
            raise unittest.SkipTest(
                "measurement files not present (fresh checkout?): " + ", ".join(missing))
        cls.race = _load(RACE_JSON)
        cls.sweep = _load(SWEEP_JSON)
        cls.tmp = tempfile.TemporaryDirectory()
        figures.setup_style()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _out(self, name):
        return os.path.join(self.tmp.name, name)

    def test_race_figure_writes_a_png(self):
        path = self._out("race.png")
        figures.race_figure(self.race, path)
        self.assertTrue(_is_png(path), f"{path} is not a non-empty PNG")

    def test_wall_figure_writes_a_png_with_unmeasured_rows_present(self):
        # The committed sweep has noisy-only rows (no ZNE) and rows above the
        # cap; the figure must draw it rather than fail on the missing points.
        self.assertTrue(any(row["noisy"] is None for row in self.sweep["rows"]))
        self.assertTrue(any(row["above_cap"] for row in self.sweep["rows"]))
        path = self._out("wall.png")
        figures.wall_figure(self.sweep, path)
        self.assertTrue(_is_png(path), f"{path} is not a non-empty PNG")

    def test_wall_figure_survives_a_sweep_with_no_measured_noise(self):
        # A checkout whose sweep only reached the ideal runs must still draw.
        sweep = dict(self.sweep)
        sweep["rows"] = [
            {**row, "noisy": None, "mitigated": None, "recovery": None,
             "depth_by_scale": None}
            for row in self.sweep["rows"]
        ]
        path = self._out("wall-ideal-only.png")
        figures.wall_figure(sweep, path)
        self.assertTrue(_is_png(path))


if __name__ == "__main__":
    unittest.main()
