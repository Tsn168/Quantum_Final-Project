// sudoku.js
// Owner: Reach
// The one Sudoku rule the UI needs: highlight a digit that clashes with its row, column or box.
// Puzzle generation and solving live in the Python backend (backend/puzzle_generator,
// backend/classical_ml, quantum/). Boards are lists of rows; 0 means an empty cell.

// Can `digit` go at (row, col) without breaking a row, column or box rule?
export function canPlace(board, row, col, digit, box) {
  const size = board.length;
  const [boxRows, boxCols] = box;
  for (let i = 0; i < size; i++) {
    if (i !== col && board[row][i] === digit) return false;
    if (i !== row && board[i][col] === digit) return false;
  }
  const top  = Math.floor(row / boxRows) * boxRows;
  const left = Math.floor(col / boxCols) * boxCols;
  for (let r = top; r < top + boxRows; r++) {
    for (let c = left; c < left + boxCols; c++) {
      if ((r !== row || c !== col) && board[r][c] === digit) return false;
    }
  }
  return true;
}
