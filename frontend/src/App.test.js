import { render, screen, fireEvent, act, within } from '@testing-library/react';
import App from './App';

// The real game logic runs in the Python backend. These UI tests replace the API client
// with a fixed Easy puzzle and canned replies shaped like docs/api-contract.md.
const ANSWER = [
  [1, 2, 3, 4],
  [3, 4, 1, 2],
  [2, 1, 4, 3],
  [4, 3, 2, 1],
];

jest.mock('./api/client', () => {
  const answer = [[1, 2, 3, 4], [3, 4, 1, 2], [2, 1, 4, 3], [4, 3, 2, 1]];
  const puzzle = [[1, 0, 0, 4], [0, 4, 1, 0], [2, 0, 0, 3], [0, 3, 2, 0]];
  const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
  const copy = board => board.map(row => [...row]);
  const hardAnswer = [
    [1, 2, 3, 4, 5, 6, 7, 8, 9],
    [4, 5, 6, 7, 8, 9, 1, 2, 3],
    [7, 8, 9, 1, 2, 3, 4, 5, 6],
    [2, 3, 4, 5, 6, 7, 8, 9, 1],
    [5, 6, 7, 8, 9, 1, 2, 3, 4],
    [8, 9, 1, 2, 3, 4, 5, 6, 7],
    [3, 4, 5, 6, 7, 8, 9, 1, 2],
    [6, 7, 8, 9, 1, 2, 3, 4, 5],
    [9, 1, 2, 3, 4, 5, 6, 7, 8],
  ];
  const hardPuzzle = copy(hardAnswer);
  hardPuzzle[8][7] = 0;
  hardPuzzle[8][8] = 0;
  const result = (player, algorithm, metric, value, quantum, solution = answer) => ({
    player, algorithm, status: 'done', reason: null, solution: copy(solution), correct: true,
    time_ms: 900, search_cost: { metric, value }, quantum,
  });
  const easyRace = {
    classical: result('classical', 'ml', 'checks', 128, null),
    quantum: result('quantum', 'grover', 'oracle_calls', 6, {
      mode: 'ideal', qubits: 56, circuit_depth: 340, shots: 2048,
      measurement_counts: { '000110': 1900, '010110': 148 },
      cost_history: null, approximation_ratio: null,
    }),
  };
  const hardRace = {
    classical: result('classical', 'ml', 'checks', 2318, null, hardAnswer),
    quantum: result('quantum', 'qaoa', 'circuit_evaluations', 60, {
      mode: 'ideal', qubits: 4, circuit_depth: 20, shots: 1024,
      measurement_counts: null, cost_history: [3, 2, 1], approximation_ratio: 0.9,
    }, hardAnswer),
  };
  let currentLevel = 'easy';
  let human = null;
  return {
    createGame: async level => {
      currentLevel = level;
      await wait(50);
      return {
        game_id: `test-${level}`,
        level,
        size: level === 'hard' ? 9 : 4,
        box: level === 'hard' ? [3, 3] : [2, 2],
        board: copy(level === 'hard' ? hardPuzzle : puzzle),
      };
    },
    solveGame: async () => {
      await wait(1500);
      return currentLevel === 'hard' ? hardRace : easyRace;
    },
    submitHuman: async (gameId, board, timeMs) => {
      await wait(100);
      const expected = currentLevel === 'hard' ? hardAnswer : answer;
      human = { correct: JSON.stringify(board) === JSON.stringify(expected), time_ms: timeMs };
      return human;
    },
    getResults: async () => {
      await wait(100);
      return {
        game_id: `test-${currentLevel}`,
        level: currentLevel,
        human,
        ...(currentLevel === 'hard' ? hardRace : easyRace),
      };
    },
    // Live WebSocket stream is a no-op in tests; the REST replies above drive the UI.
    watchRace: () => () => {},
  };
});

// Read a board back from its cells' labels ("Row 1, column 3: 4" or ": empty").
function readBoard(grid) {
  const cells = within(grid).getAllByRole('gridcell');
  const size = Math.sqrt(cells.length);
  const board = Array.from({ length: size }, () => Array(size).fill(0));
  cells.forEach(cell => {
    const [, r, c, v] = cell.getAttribute('aria-label').match(/Row (\d+), column (\d+): (\w+)/);
    board[r - 1][c - 1] = v === 'empty' ? 0 : Number(v);
  });
  return board;
}

function fillYourBoard(grid) {
  const board = readBoard(grid);
  board.forEach((row, r) => row.forEach((v, c) => {
    if (v !== 0) return;
    const cell = within(grid).getByRole('gridcell', { name: new RegExp(`^Row ${r + 1}, column ${c + 1}:`) });
    fireEvent.click(cell);
    fireEvent.keyDown(cell, { key: String(ANSWER[r][c]) });
  }));
}

afterEach(() => jest.useRealTimers());

test('each player gets their own board with the same puzzle', async () => {
  render(<App />);
  fireEvent.click(screen.getByRole('button', { name: /Easy/ }));
  fireEvent.click(await screen.findByRole('button', { name: /Start race/ }));

  const yours     = await screen.findByRole('grid', { name: 'Your Sudoku board' });
  const classical = screen.getByRole('grid', { name: "Classical computer's board" });
  const quantum   = screen.getByRole('grid', { name: "Quantum computer's board" });

  expect(readBoard(classical)).toEqual(readBoard(yours));
  expect(readBoard(quantum)).toEqual(readBoard(yours));

  // Typing on your board does not touch the computers' boards.
  const empty = within(yours).getAllByRole('gridcell', { name: /empty/ })[0];
  fireEvent.click(empty);
  fireEvent.keyDown(empty, { key: '1' });
  expect(readBoard(yours)).not.toEqual(readBoard(classical));
});

test('results open once two players finish, and you win if you finish first', async () => {
  jest.useFakeTimers();
  render(<App />);
  fireEvent.click(screen.getByRole('button', { name: /Easy/ }));
  fireEvent.click(await screen.findByRole('button', { name: /Start race/ }));

  fillYourBoard(screen.getByRole('grid', { name: 'Your Sudoku board' }));

  // Only you have finished, so the results screen stays closed.
  expect(screen.queryByText(/finished first, in/)).not.toBeInTheDocument();

  for (let i = 0; i < 120 && !screen.queryByText(/finished first, in/); i++) {
    await act(async () => { jest.advanceTimersByTime(1000); });
  }

  expect(screen.getByText(/^You finished first, in/)).toBeInTheDocument();
  expect(screen.getByText('Searches needed to solve this puzzle')).toBeInTheDocument();
  // With the short replay both computers finish quickly; at most the second is still solving.
  expect(screen.queryAllByText('Still solving').length).toBeLessThanOrEqual(1);
});

test('the computers fill their own boards with live cursors and can finish before you', async () => {
  jest.useFakeTimers();
  render(<App />);
  fireEvent.click(screen.getByRole('button', { name: /Easy/ }));
  fireEvent.click(await screen.findByRole('button', { name: /Start race/ }));
  await act(async () => { jest.advanceTimersByTime(500); });

  // Both cursors wait above their boards while the solvers work.
  expect(document.querySelectorAll('.cursor--wait')).toHaveLength(2);

  let sawMovingCursors = false;
  for (let i = 0; i < 120 && !screen.queryByText(/finished first, in/); i++) {
    await act(async () => { jest.advanceTimersByTime(1000); });
    if (document.querySelectorAll('.cursor--move, .cursor--aim').length === 2) sawMovingCursors = true;
  }

  expect(sawMovingCursors).toBe(true);
  // Both computers finished before you, so results open and a computer wins.
  expect(screen.getByText(/^The (classical computer|quantum algorithm) finished first, in/)).toBeInTheDocument();
});

test('hard-mode player can resign after both computers finish and see normal results', async () => {
  jest.useFakeTimers();
  render(<App />);
  fireEvent.click(screen.getByRole('button', { name: /Hard/ }));

  // Picking a level opens the instructions screen first.
  fireEvent.click(await screen.findByRole('button', { name: /Start race/ }));

  await act(async () => { jest.advanceTimersByTime(50); });
  expect(screen.getByRole('grid', { name: 'Your Sudoku board' })).toBeInTheDocument();
  const RESIGN = 'Surrender and finish the race';

  expect(screen.queryByRole('button', { name: RESIGN })).not.toBeInTheDocument();

  await act(async () => { jest.advanceTimersByTime(1500); });
  await act(async () => { jest.advanceTimersByTime(12000); });

  const resignButton = screen.getByRole('button', { name: RESIGN });
  fireEvent.click(resignButton);
  for (let i = 0; i < 3; i++) await act(async () => { jest.advanceTimersByTime(500); });

  expect(screen.getByText('Searches needed to solve this puzzle')).toBeInTheDocument();
  expect(screen.getByText('Resigned')).toBeInTheDocument();
  expect(screen.getByText(/^The (classical computer|quantum algorithm) finished first, in/)).toBeInTheDocument();
});
