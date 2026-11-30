import { canPlace } from './sudoku';

const board = [
  [1, 0, 0, 0],
  [0, 0, 3, 0],
  [0, 0, 0, 0],
  [0, 2, 0, 0],
];

test('a digit clashes with its row, column and box', () => {
  expect(canPlace(board, 0, 3, 1, [2, 2])).toBe(false);  // same row as the 1
  expect(canPlace(board, 2, 1, 2, [2, 2])).toBe(false);  // same column as the 2
  expect(canPlace(board, 0, 3, 3, [2, 2])).toBe(false);  // same box as the 3
  expect(canPlace(board, 2, 2, 4, [2, 2])).toBe(true);
});
