import unittest

from backend.puzzle_generator.generator import EASY_MAX_BLANKS, generate_puzzle
from backend.puzzle_generator.validator import count_solutions, validate_puzzle


class EasyGeneratorTests(unittest.TestCase):
    def test_easy_puzzles_fit_full_board_grover_and_stay_unique(self):
        blank_counts = set()
        for _ in range(30):
            puzzle = generate_puzzle("easy")
            blanks = sum(value == 0 for row in puzzle["givens"] for value in row)
            blank_counts.add(blanks)
            self.assertLessEqual(blanks, EASY_MAX_BLANKS)
            self.assertGreaterEqual(blanks, 1)
            self.assertEqual(count_solutions(puzzle["givens"]), 1)
            self.assertTrue(validate_puzzle(puzzle["givens"], puzzle["solution"]))


if __name__ == "__main__":
    unittest.main()
