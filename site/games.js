// The game picker. Tonight comes first, one line a game; last season stays folded until asked for.
const NEWS = /Out|Questionable|Doubtful/;

// Both teams of a game on one line. A team with no sheet is plain text, so it never looks like a choice.
function slateRow(sides, choose) {
  const li = el('li'); const [one] = sides; const line = el('p', 'match');
  const side = (home) => {
    const t = sides.find((s) => Boolean(s.home) === home); const name = team(t?.team ?? one.opp);
    if (!t) return el('span', 'club none', name);
    const b = el('button', 'club', name); b.type = 'button'; b.onclick = () => choose(t); return b;
  };
  line.append(side(false), el('span', 'at', 'at'), side(true));
  const news = sides.flatMap((t) => t.sheets).filter((s) => NEWS.test(s.status)).map((s) => `${surname(s.star)} ${s.status.toLowerCase()}`);
  li.append(line, el('p', 'soft', `${one.tip} ET${news.length ? `. ${news.join(', ')}.` : ''}`)); return li;
}

function nightRow(n, choose) {
  const li = el('li'); const b = el('button', 'past'); b.type = 'button'; b.onclick = () => choose(n);
  b.append(el('b', '', surname(n.star)), el('span', 'soft', `${day(n.date)}, ${matchup(n)}`)); li.append(b); return li;
}

function drawGames({ teams, season, past, fresh, choose }) {
  const ids = [...new Set(teams.map((t) => t.game))];
  $('facing').textContent = !teams.length ? 'Choose a night' : fresh ? 'Who are you facing tonight?' : `Who were you facing on ${day(teams[0].date)}?`;
  $('slate').replaceChildren(...ids.map((id) => slateRow(teams.filter((t) => t.game === id), choose)));
  $('graded').hidden = !season.length; $('gradedlist').replaceChildren(...season.map((n) => nightRow(n, choose)));   // the file is newest first
  $('replaycount').textContent = `${past.length} nights to replay`; $('replaylist').replaceChildren(...past.map((n) => nightRow(n, choose)));
  $('replays').open = !teams.length;
}
