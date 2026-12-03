// Instructions.js
// Shown after a level is picked and before the race starts, so the player can read the rules.

import React from 'react';

const LEVEL_TEXT = {
  easy: 'The quantum player uses Grover’s search on the 4×4 board.',
  hard: 'The quantum player uses QAOA on a small part of the 9×9 board. The classical computer fills in the rest.',
};

function Instructions({ level, onStart }) {
  return (
    <section>
      <div className="intro">
        <h1>How the race works</h1>
        <ol>
          <li>Fill every empty cell so each row, column and box contains each number once.</li>
          <li>Pick a cell, then type a number or use the pad. Numbers that break a rule turn red.</li>
          <li>You, the classical computer and the quantum algorithm all get the same puzzle.</li>
          <li>{LEVEL_TEXT[level]}</li>
          <li>
            The results screen opens when any two of the three players have finished. Only correct
            boards can win. If your board is not full by then, it locks.
          </li>
        </ol>
      </div>
      <button className="btn btn-primary" onClick={onStart}>Start race</button>
    </section>
  );
}

export default Instructions;
