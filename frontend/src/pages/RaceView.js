// RaceView.js
// Owner: Reach
// Three-way race: you, the classical computer and the quantum algorithm each get their own
// copy of the same puzzle and fill it at the same time. Whoever finishes their board
// correctly first wins.
//
// The computers play from their real SolverResult (POST /game/{id}/solve). They fill their
// boards one cell at a time, in a short replay, with a live cursor, so the race is watchable;
// their real search counts and times are on the results screen.

import React, { useCallback, useEffect, useRef, useState } from 'react';
import SudokuBoard from '../components/SudokuBoard';
import NumberPad from '../components/NumberPad';
import SolverPanel from '../components/SolverPanel';
import { solveGame, watchRace } from '../api/client';
import { BOTS } from '../players';

// Total budget for replaying a finished board; per-cell pace is derived from the
// blank count so a full Hard board replays in about the same time as Easy.
const REPLAY_MS = { easy: 2400, hard: 4200 };
const MIN_HOP_MS = 30;
const LABELS = { classical: 'Classical', quantum: 'Quantum' };

const copy = board => board.map(row => [...row]);
const emptyCells = board =>
  board.flatMap((row, r) => row.map((v, c) => (v === 0 ? [r, c] : null))).filter(Boolean);

function shuffle(list) {
  const out = [...list];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

function Clock({ startedAt, running }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [running]);
  const s = Math.max(0, Math.floor((now - startedAt) / 1000));
  return (
    <span className="clock" aria-label={`${s} seconds played`}>
      {Math.floor(s / 60)}:{String(s % 60).padStart(2, '0')}
    </span>
  );
}

function RaceView({ game, onRaceEnd }) {
  const size = game.board.length;
  const total = emptyCells(game.board).length;

  const [board, setBoard] = useState(() => copy(game.board));          // your board
  const [selected, setSelected] = useState(null);
  const [botBoards, setBotBoards] = useState(() => ({ classical: copy(game.board), quantum: copy(game.board) }));
  const [cursors, setCursors] = useState({
    // Parked above the board until their solver answers.
    classical: { r: -0.5, c: 0, mode: 'wait' },
    quantum:   { r: -0.5, c: 0, mode: 'wait' },
  });
  const [botDone, setBotDone] = useState({ classical: null, quantum: null });   // race ms when finished
  const [yourTime, setYourTime] = useState(null);
  const [solve, setSolve] = useState(null);
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState({});   // per-player live status from WS /ws/{id}
  const [finished, setFinished] = useState(false);
  const startedAt = useRef(Date.now());

  useEffect(() => {
    let cancelled = false;
    solveGame(game.game_id)
      .then(result => { if (!cancelled) setSolve(result); })
      .catch(err => {
        console.error('Solve failed:', err);
        if (!cancelled) {
          setFailed(true);
          setCursors({});
          // No solver answered, so both count as finished (gave up) for the 2-of-3 rule.
          const gaveUp = Date.now() - startedAt.current;
          setBotDone({ classical: gaveUp, quantum: gaveUp });
        }
      });
    return () => { cancelled = true; };
  }, [game.game_id]);

  // Live status/timing over WebSocket while the solvers run. The full solution
  // still arrives from solveGame(); this only drives the live badge + elapsed ms.
  useEffect(() => {
    if (!game.game_id) return undefined;
    return watchRace(game.game_id, event => {
      if (!event.player) return;
      setLive(prev => ({ ...prev, [event.player]: event }));
    });
  }, [game.game_id]);

  // Each computer fills its own board once its result arrives.
  useEffect(() => {
    if (!solve) return;
    const timers = [];
    const later = (fn, ms) => timers.push(setTimeout(fn, ms));
    const moveCursor = (who, cursor) => setCursors(prev => ({ ...prev, [who]: cursor }));

    const costs = BOTS.map(who => solve[who]?.search_cost?.value ?? Infinity);
    const fasterIndex = costs[0] <= costs[1] ? 0 : 1;
    const blanks = emptyCells(game.board);
    const baseInterval = Math.max(MIN_HOP_MS, REPLAY_MS[game.level] / Math.max(blanks.length, 1) / 1.3);

    BOTS.forEach((who, i) => {
      const result = solve[who];
      if (!result || result.status !== 'done' || !result.solution) {
        // This solver gave up, so it counts as finished for the 2-of-3 rule.
        const stamp = Date.now() - startedAt.current;
        moveCursor(who, null);
        setBotDone(prev => ({ ...prev, [who]: stamp }));
        return;
      }
      const interval = baseInterval * (i === fasterIndex ? 1 : 1.3);

      // Classical works through the board in reading order, like backtracking.
      // Quantum fills cells in a random order and glances at other cells first.
      const order = who === 'classical' ? blanks : shuffle(blanks);

      const step = k => {
        if (k >= order.length) {
          moveCursor(who, null);
          const stamp = Date.now() - startedAt.current;
          setBotDone(prev => ({ ...prev, [who]: stamp }));
          return;
        }
        const target = order[k];
        const rest = order.slice(k + 1);
        const probes = who === 'quantum' && rest.length > 1 ? shuffle(rest).slice(0, 2) : [];

        // Divide the per-cell interval across the (probes + 1) timed hops so the
        // board finishes after exactly one `interval` per cell, whatever the
        // probe count. (Dividing by probes+2 made the probing player — quantum —
        // finish later than its interval, so the fewer-search bot lost the race.)
        const hop = (interval * (0.95 + Math.random() * 0.1)) / (probes.length + 1);
        probes.forEach(([r, c], n) => later(() => moveCursor(who, { r, c, mode: 'move' }), hop * n));
        later(() => moveCursor(who, { r: target[0], c: target[1], mode: 'aim' }), hop * probes.length);
        later(() => {
          const [r, c] = target;
          setBotBoards(prev => {
            const next = copy(prev[who]);
            next[r][c] = result.solution[r][c];
            return { ...prev, [who]: next };
          });
          moveCursor(who, { r, c, mode: 'move' });
          step(k + 1);
        }, hop * (probes.length + 1));
      };

      later(() => step(0), 300 + i * 100);
    });

    return () => timers.forEach(clearTimeout);
  }, [solve, game.level, game.board]);

  // Your race time is taken the moment your board is full.
  useEffect(() => {
    if (yourTime == null && emptyCells(board).length === 0) setYourTime(Date.now() - startedAt.current);
  }, [board, yourTime]);

  const botsBothDone = botDone.classical != null && botDone.quantum != null;
  const finishedCount = [yourTime, botDone.classical, botDone.quantum].filter(t => t != null).length;
  // Two of the three finish the race. The one exception is Hard, where both
  // computers are done and you are still on your board: ending immediately
  // would navigate away in the same tick the surrender button appeared, so the
  // race stays open until you solve it or surrender.
  const raceOver = finishedCount >= 2
    && !(game.level === 'hard' && yourTime == null && botsBothDone);
  useEffect(() => {
    if (finished || !raceOver) return;
    setFinished(true);
    setCursors({});
    onRaceEnd(yourTime != null ? board : null, { you: yourTime, ...botDone });
  }, [finished, raceOver, yourTime, board, botDone, onRaceEnd]);

  const handleInput = useCallback((r, c, digit) => {
    if (finished || game.board[r][c] !== 0) return;
    setBoard(prev => {
      const next = copy(prev);
      next[r][c] = digit;
      return next;
    });
  }, [finished, game.board]);

  const handleResign = useCallback(() => {
    if (finished) return;
    setFinished(true);
    setCursors({});
    onRaceEnd(null, { you: Date.now() - startedAt.current, ...botDone, resigned: true });
  }, [botDone, finished, onRaceEnd]);

  const title = game.level === 'easy' ? 'Easy 4×4' : 'Hard 9×9';
  const yourFilled = total - emptyCells(board).length;
  const selectedIsGiven = selected && game.board[selected[0]][selected[1]] !== 0;
  // Offered once both computers are done and you are still on your own board,
  // so the race can end with a result you actually see.
  const canResign = game.level === 'hard'
    && botDone.classical != null
    && botDone.quantum != null
    && yourTime == null;

  return (
    <section>
      <div className="race-head">
        <h2>{title}</h2>
        <p>
          Same puzzle, three boards. First to finish correctly wins. The computers fill
          their boards in a short replay; their real speed is on the results screen.
        </p>
      </div>

      <div className="race race--three">
        <div className="panel panel--you">
          <div className="panel-head">
            <h3>You</h3>
            <span className="race-meta">
              <Clock startedAt={startedAt.current} running={!finished} />
              <span className="badge badge-outline">{yourFilled} of {total} cells</span>
            </span>
          </div>
          <SudokuBoard
            player="you"
            label="Your Sudoku board"
            puzzle={game.board}
            board={board}
            box={game.box}
            interactive
            selected={selected}
            onSelect={setSelected}
            onInput={handleInput}
            disabled={finished}
          />
          <NumberPad
            size={size}
            disabled={!selected || finished || selectedIsGiven}
            onDigit={d => selected && handleInput(selected[0], selected[1], d)}
          />
          <p className="hint">
            Pick a cell, then type a number or use the pad. Numbers that break a rule turn red.
          </p>
          {canResign && (
            <div className="resign-action">
              <button type="button" className="btn btn-primary" onClick={handleResign}>
                Surrender and finish the race
              </button>
            </div>
          )}
        </div>

        {BOTS.map(who => (
          <SolverPanel
            key={who}
            playerType={who}
            result={solve?.[who]}
            failed={failed}
            progress={{ filled: total - emptyCells(botBoards[who]).length, total }}
            raceMs={botDone[who]}
            live={live[who]}
          >
            <SudokuBoard
              player={who}
              label={`${LABELS[who]} computer's board`}
              puzzle={game.board}
              board={botBoards[who]}
              box={game.box}
              cursor={cursors[who]}
              cursorLabel={LABELS[who]}
            />
          </SolverPanel>
        ))}
      </div>

    </section>
  );
}

export default RaceView;
