'use strict';

const params = new URLSearchParams(window.location.search);
const initialPosition = params.get('setup') === 'endgame'
  ? '4k4/9/R8/R3P4/9/9/9/9/9/3K5 r - - 0 1'
  : 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR r - - 0 1';
let game = new Xiangqi();
window.xiangqiLegalMoves = () => game.moves({verbose: true}).map(({from, to}) => `${from}-${to}`);
const byId = id => document.getElementById(id);
const colors = { r: 'red', b: 'black' };
const names = { red: '红方', black: '黑方' };
for (const side of Object.keys(names)) {
  const label = params.get(side)?.trim();
  if (label) byId(`${side}-model`).textContent = label;
}
const glyphs = { r: { k:'帥', a:'仕', b:'相', n:'傌', r:'俥', c:'炮', p:'兵' }, b: { k:'將', a:'士', b:'象', n:'馬', r:'車', c:'砲', p:'卒' } };
const moveLabels = { Check: '将军', Checkmate: '将死', Stalemate: '困毙' };
const pieces = { k:'general', a:'advisor', b:'elephant', n:'horse', r:'rook', c:'cannon', p:'soldier' };
const files = 'abcdefghi';
const buttons = new Map();
let selected, last, ply, finished, history, pendingNote;

const addAxis = (value, x, y) => {
  const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  label.setAttribute('x', x);
  label.setAttribute('y', y);
  label.textContent = value;
  byId('axes').append(label);
};
for (const [file, label] of [...files].entries()) addAxis(label, file + .5, 9.87);
for (let rank = 9; rank >= 0; rank--) {
  addAxis(rank, .16, 9.5 - rank);
  for (const file of files) {
    const square = file + rank;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'square';
    button.dataset.square = square;
    const token = document.createElement('span');
    button.append(token);
    button.addEventListener('click', () => choose(square));
    byId('squares').append(button);
    buttons.set(square, { button, token });
  }
}

function renderArrow() {
  const arrow = byId('move-arrow');
  if (!last) {
    arrow.setAttribute('hidden', '');
    return;
  }
  const [x1, y1] = [files.indexOf(last.from[0]) + .5, 9.5 - Number(last.from[1])];
  const [x2, y2] = [files.indexOf(last.to[0]) + .5, 9.5 - Number(last.to[1])];
  const d = Math.hypot(x2 - x1, y2 - y1);
  arrow.setAttribute('x1', x1);
  arrow.setAttribute('y1', y1);
  arrow.setAttribute('x2', x2 - .43 * (x2 - x1) / d);
  arrow.setAttribute('y2', y2 - .43 * (y2 - y1) / d);
  arrow.removeAttribute('hidden');
}

function renderPlayer(side, turn, winner) {
  const player = byId(`player-${side}`);
  player.dataset.active = String(finished ? side === winner : side === turn);
  byId(`flag-${side}`).textContent = finished ? (winner === side ? '胜方' : '') : turn === side ? '行棋中' : '';
  const moves = history.filter(move => move.side === side);
  const latest = moves.at(-1);
  byId(`note-${side}`).textContent = latest ? latest.note || '未提供着法说明。' : '尚未落子。';
  byId(`note-detail-${side}`).textContent = latest ? `第 ${latest.ply} 步 · ${latest.from} → ${latest.to}` : '';
  byId(`empty-${side}`).hidden = moves.length !== 0;
  const list = byId(`moves-${side}`);
  list.replaceChildren(...[...moves].reverse().map(move => {
    const row = document.createElement('li');
    const n = document.createElement('span');
    const caption = document.createElement('span');
    const title = document.createElement('strong');
    n.textContent = String(move.ply);
    const glyph = glyphs[move.color][move.piece.toLowerCase()];
    title.textContent = `${glyph} ${move.from} → ${move.to}`;
    caption.append(title);
    if (move.label) {
      const label = document.createElement('small');
      label.textContent = moveLabels[move.label];
      caption.append(label);
    }
    row.append(n, caption);
    return row;
  }));
}

const historyEntry = (board, move, step, note) => {
  const label = board.in_checkmate() ? 'Checkmate' : board.in_stalemate() ? 'Stalemate' : board.in_check() ? 'Check' : '';
  return { ...move, side: colors[move.color], ply: step, note, label };
};

function outcome(board) {
  const turn = colors[board.turn()];
  const reason = board.in_checkmate() ? 'checkmate' : board.in_stalemate() ? 'stalemate' : board.in_draw() ? 'draw' : '';
  const winner = reason === 'checkmate' || reason === 'stalemate' ? (turn === 'red' ? 'black' : 'red') : '';
  return { turn, reason, winner, result: winner ? `${winner}-wins` : reason || 'in-progress' };
}

function render() {
  const { turn, reason, winner, result } = outcome(game);
  finished = Boolean(reason);
  const status = byId('status');
  status.dataset.turn = turn;
  status.dataset.result = result;
  status.dataset.reason = reason;
  const checked = game.in_check();
  byId('match-status').dataset.phase = finished ? 'complete' : checked ? 'check' : 'playing';
  byId('status-kicker').textContent = finished ? '终局' : checked ? '将军' : '对局状态';
  status.textContent = winner
    ? `${names[winner]}胜 · ${reason === 'checkmate' ? '将死' : '困毙'}`
    : reason ? '和棋' : `${names[turn]}行棋`;
  byId('explanation').textContent = reason === 'checkmate' ? `${names[turn]}已无解将走法。`
    : reason === 'stalemate' ? `${names[turn]}已无合法走法。`
    : reason ? '本局结束。'
    : checked ? (game.moves().length === 1 ? `${names[turn]}只有一步可解将。` : `${names[turn]}需要解将。`)
    : '裁判核验走法并落子。';
  byId('ply').textContent = ply;
  byId('position').textContent = game.fen();
  const move = byId('last-move');
  move.dataset.from = last?.from || '';
  move.dataset.to = last?.to || '';
  move.textContent = last ? `${last.from} → ${last.to}` : '—';
  for (const [square, { button, token }] of buttons) {
    const piece = game.get(square);
    const color = piece ? colors[piece.color] : '';
    const type = piece ? piece.type.toLowerCase() : '';
    const glyph = piece ? glyphs[piece.color][type] : '';
    button.dataset.color = color;
    button.dataset.piece = pieces[type] || '';
    button.setAttribute('aria-label', `${square} · ${piece ? `${names[color]}${glyph}` : '空位'}`);
    button.setAttribute('aria-pressed', String(square === selected));
    button.setAttribute('aria-disabled', String(finished));
    button.classList.toggle('last-from', square === last?.from);
    button.classList.toggle('last-to', square === last?.to);
    button.classList.toggle('danger', checked && color === turn && type === 'k');
    token.className = piece ? `piece ${color}` : '';
    token.textContent = glyph;
  }
  renderArrow();
  for (const side of Object.keys(names)) renderPlayer(side, turn, winner);
}

window.addEventListener('san:move-note', event => {
  const detail = event.detail;
  if (detail?.ply === ply + 1 && typeof detail.note === 'string') {
    pendingNote = { ...detail, note: detail.note.trim().slice(0, 180) };
  }
});

function choose(square) {
  if (finished) return;
  const feedback = byId('feedback');
  feedback.textContent = '';
  if (square === selected) {
    selected = null;
  } else if (game.get(square)?.color === game.turn()) {
    selected = square;
  } else if (selected) {
    const move = game.move({ from: selected, to: square });
    if (move) {
      last = move;
      ply++;
      const note = pendingNote?.ply === ply && pendingNote.from === move.from && pendingNote.to === move.to ? pendingNote.note : '';
      history.push(historyEntry(game, move, ply, note));
      pendingNote = null;
      selected = null;
    } else {
      pendingNote = null;
      feedback.textContent = '这步棋不合法。';
    }
  } else {
    feedback.textContent = '请选择当前行棋方的棋子。';
  }
  render();
}

window.xiangqiRestore = entries => {
  const replay = new Xiangqi();
  if (!replay.load(initialPosition)) throw new Error('Cannot load the initial position');
  const prefix = entries[ply - 1];
  const expectedFEN = ply === 0 ? replay.fen() : prefix?.fen;
  if (ply > entries.length || game.fen() !== expectedFEN || history.some((move, i) =>
    `${move.from}->${move.to}` !== `${entries[i].from}->${entries[i].to}`)) {
    throw new Error('Live board has unrecorded or different moves; refusing to replace it');
  }

  // Replay in a separate engine so a corrupt record cannot partially change the board.
  const restored = [];
  let status = outcome(replay);
  for (const [i, entry] of entries.entries()) {
    const step = i + 1;
    if (entry.step !== step || status.result !== 'in-progress' || status.turn !== entry.side) {
      throw new Error(`Invalid turn at recorded ply ${step}`);
    }
    const move = replay.move({ from: entry.from, to: entry.to });
    if (!move || replay.fen() !== entry.fen) throw new Error(`Illegal move or FEN mismatch at recorded ply ${step}`);
    status = outcome(replay);
    if (status.result !== entry.result || status.reason !== entry.reason) {
      throw new Error(`Rule result mismatch at recorded ply ${step}`);
    }
    restored.push(historyEntry(replay, move, step, entry.note.trim().slice(0, 180)));
  }

  game = replay;
  history = restored;
  ply = restored.length;
  last = restored.at(-1) ?? null;
  selected = pendingNote = null;
  byId('feedback').textContent = '';
  render();
};

function reset() {
  game.load(initialPosition);
  selected = last = pendingNote = null;
  history = [];
  ply = 0;
  byId('feedback').textContent = '';
  render();
}
byId('reset').addEventListener('click', reset);
reset();
