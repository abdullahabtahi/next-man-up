const $ = (id) => document.getElementById(id);
const RISE = 5;   // extra minutes that count as "a lot more"
const FAR = 5;    // past games this far above our forecast get their number crossed out
const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || '', textContent: text ?? '' });
const surname = (n) => n.replace(/ (Jr\.|Sr\.|I{2,3}|IV)$/, '').split(' ').slice(1).join(' ') || n;
const day = (d) => new Date(`${d}T12:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
const team = (t) => (/Trail Blazers/.test(t) ? 'Trail Blazers' : t.split(' ').pop());
const matchup = (n) => `${team(n.team)} ${n.home ? 'v' : 'at'} ${team(n.opp)}`;
const ago = (m) => (m < 60 ? `${m} minutes` : [`${Math.floor(m / 60)} ${m < 120 ? 'hour' : 'hours'}`, m % 60 ? `${m % 60} minutes` : ''].filter(Boolean).join(' '));
const list = (a) => (a.length < 2 ? a.join('') : `${a.slice(0, -1).join(', ')} and ${a.at(-1)}`);
const ROLE = { G: 'guard', F: 'forward', C: 'center', 'G-F': 'guard-forward', 'F-G': 'forward-guard', 'F-C': 'forward-center', 'C-F': 'center-forward' };
const LATE = 0.08; const EARLY = 0.3;   // chance the team settles it two hours before tip: research/results/habits.txt
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const wide = matchMedia('(min-width: 900px)');   // room for one name's sentence beside the list
const extra = (p) => (p.up === false ? Math.min(RISE - 1, p.a - p.u) : p.a - p.u);   // 4.6 extra is not 5
const signed = (p) => `${extra(p) > 0 ? '+' : extra(p) < 0 ? '−' : ''}${Math.abs(extra(p))}`;
const rose = (p) => p.c != null && (p.up ?? extra(p) >= RISE);
const holder = (n) => n.players.find((p) => p.ball);

function does(x) {
  if (!x) return '';
  const shots = Math.round(x.fga); const threes = Math.round(x.tpa);
  const shoot = shots < 2 ? 'Rarely shoots' : `${shots} shots a game${threes ? `, ${threes === shots ? 'all' : threes} from three` : ', none from three'}`;
  const more = [x.ast >= 2.5 && `${Math.round(x.ast)} assists`, x.reb >= 4.5 && `${Math.round(x.reb)} rebounds`].filter(Boolean);
  return ` ${shoot}${more.length ? `, ${list(more)}` : ''}.`;
}

// "7:30pm" two hours earlier is "5:30pm"
function twoBefore(t) {
  const [, h, m, ap] = t.match(/(\d+):(\d+)(am|pm)/); const v = ((+h % 12) + (ap === 'pm' ? 12 : 0) + 22) % 24;
  return `${v % 12 || 12}:${m}${v >= 12 ? 'pm' : 'am'}`;
}

// Tonight, one entry per team. Its regulars are the question; each regular's prepared sheet is the answer.
function teamsOf(tonight) {
  const teams = new Map();
  (tonight?.sheets ?? []).forEach((s) => {
    const id = `${s.game}-${s.ab}`;
    if (!teams.has(id)) teams.set(id, { id, game: s.game, live: true, date: tonight.day, team: s.team, opp: s.opp, home: s.home, tip: s.tip, players: [], sheets: [] });
    teams.get(id).sheets.push({ ...s, live: true, date: tonight.day, parent: id });
  });
  return [...teams.values()];
}

function start({ replays, tonight, season }) {
  const ASK = -1; const MORNING = 0; const OUT = 1; const DONE = 2;
  const { nights: past, start: first } = replays; const teams = teamsOf(tonight); const sheets = teams.flatMap((t) => t.sheets);
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' }); const fresh = tonight?.day === today;
  const nights = [...teams, ...season, ...past];
  let night; let stage = OUT;
  const known = (n) => n.players.filter((p) => p.c != null).sort((a, b) => b.c - a.c);
  // Our worst miss: none of our three biggest names came through, and someone smaller played the most extra minutes.
  const missed = (n) => { const k = known(n); return k.slice(0, 3).some(rose) ? 0 : Math.max(0, ...k.slice(3).map(extra)); };
  const worst = past.reduce((a, b) => (missed(b) > missed(a) ? b : a));
  const oversold = (n) => known(n).slice(3).filter((p) => !p.ball && p.s != null && p.s - p.e >= FAR).sort((a, b) => (b.s - b.e) - (a.s - a.e))[0];

  // The coach can back his own man. Kept on this device only, one pick a night, so the two calls can be compared.
  const KEY = 'nmu-picks'; let picks = {};
  try { picks = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { picks = {}; }
  const mine = () => night.players.find((p) => p.n === picks[night.id]);
  const back = (p) => { picks = Object.fromEntries(Object.entries({ ...picks, [night.id]: picks[night.id] === p.n ? null : p.n }).filter(([, v]) => v)); try { localStorage.setItem(KEY, JSON.stringify(picks)); } catch { /* private window: the pick lasts until the page closes */ } mark(); paint(); };
  function mark() {
    document.querySelectorAll('.wall li').forEach((li) => { const on = li.dataset.n === picks[night.id]; li.classList.toggle('mine', on); const b = li.querySelector('.back'); if (b) { b.textContent = on ? 'your pick' : 'back him'; b.setAttribute('aria-pressed', on); } });
  }
  // One plain sentence or two, in one voice. A reason only where his name carries a mark.
  function detail(p, cross) {
    const who = `${p.n}${ROLE[p.pos] ? `, ${ROLE[p.pos]}` : ''}.`;
    if (p.c == null) return `${who} Just back or rarely used, so we can’t say.${does(p.x)}`;
    const mark = p.ball ? ' Of those left, he usually shoots and creates the most.' : cross ? ` Past games without ${surname(night.star)} say ${p.s}, from ${p.k} ${p.k === 1 ? 'game' : 'games'}. We don’t buy it.` : '';
    return `${who} ${Math.round(p.c * 100)}% chance of ${RISE}+ extra minutes. Usually ${p.u}. Tonight about ${p.e}, likely ${p.lo} to ${p.hi}.${mark}${does(p.x)}`;
  }
  // Two Currys on one team need their first names.
  const men = () => (night.sheets ? night.sheets.map((s) => ({ n: s.star })) : night.players);
  const shown = (p) => (men().filter((q) => surname(q.n) === surname(p.n)).length > 1 ? p.n.replace(/ (Jr\.|Sr\.|I{2,3}|IV)$/, '') : surname(p.n));
  function item(p, cross) {
    const li = el('li', [p.c == null && 'blind', rose(p) && 'rose'].filter(Boolean).join(' '));
    li.dataset.n = p.n; li.dataset.x = extra(p); li.style.setProperty('--c', p.c ?? 0.17); li.style.setProperty('--len', shown(p).length);
    const b = el('button', 'name'); b.type = 'button'; b.setAttribute('aria-expanded', 'false');
    b.append(el('span', 'nm', shown(p)), el('span', 'vh', p.c == null ? ', no forecast' : `, ${Math.round(p.c * 100)}% chance of ${RISE} or more extra minutes`));
    if (p.ball) b.append(el('span', 'tag ball'));
    if (cross) { const said = el('span', 'tag before'); said.append(el('span', 'vh', ', '), 'past games say ', el('s', '', p.s), el('span', 'vh', ' minutes, which we don’t believe')); b.append(said); }
    if (p.c == null) b.append(el('span', 'tag before', 'can’t say'));
    b.append(el('span', 'tag after', p.c == null ? `played ${p.a}` : signed(p)));
    const more = el('div', 'more'); more.hidden = true; more.append(el('p', '', detail(p, cross)));
    const k = el('button', 'tag back', 'back him'); k.type = 'button'; k.onclick = () => { if (stage !== DONE) back(p); };   // sits beside the name, like every other mark on it
    b.onclick = () => { const show = more.hidden; document.querySelectorAll('.more').forEach((m) => { m.hidden = true; m.parentElement.firstElementChild.setAttribute('aria-expanded', 'false'); m.parentElement.classList.remove('open'); }); more.hidden = !show; b.setAttribute('aria-expanded', show); li.classList.toggle('open', show); };
    li.append(b, ...(p.c == null ? [] : [k]), more); return li;
  }
  // Tonight's question. Every regular is the same size, because nobody is out yet.
  function choice(s) {
    const li = el('li'); li.style.setProperty('--c', 0.3); li.style.setProperty('--len', shown({ n: s.star }).length);
    const b = el('button', 'name'); b.type = 'button'; b.append(el('span', 'nm', shown({ n: s.star })));
    if (s.status && s.status !== 'Available') b.append(el('span', 'tag', s.status.toLowerCase()));
    b.onclick = () => show(s); li.append(b); return li;
  }
  const unlisted = () => (night.off ? ` The biggest jump was not on our list: ${night.off.n}, ${night.off.x} extra.` : '');
  function verdict() {
    const k = known(night); const up = k.filter(rose).sort((a, b) => extra(b) - extra(a)); const off = unlisted();
    if (!up.length) return `None of our names played ${RISE} or more extra minutes.${off}`;
    if (rose(k[0])) return `Our biggest name came through: ${shown(k[0])}, ${extra(k[0])} extra minutes.${off}`;
    const did = shown(up[0]);
    return `Our biggest name did not come through. ${did[0].toUpperCase()}${did.slice(1)} did: ${extra(up[0])} extra minutes.${off}`;
  }
  // One line, and only for teams whose habit is clear. Everyone else gets nothing.
  function advice() {
    if (stage === DONE) return mine() ? `You backed ${shown(mine())}: ${signed(mine())}. Our biggest name, ${shown(known(night)[0])}: ${signed(known(night)[0])}.` : '';
    if (night.live && night.also_out?.length) return `${list(night.also_out.map(surname))} ${night.also_out.length > 1 ? 'are' : 'is'} out too. These sizes run small.`;
    if (night.live && night.reported === false) return `The ${team(night.team)} had not filed their injury report by midnight. Others may be out too.`;
    if (night.wait == null || (night.live && stage === OUT)) return '';
    if (night.id === first) return '';
    if (stage === OUT) return `Ruled out at ${night.news} ET, ${ago(night.mins)} before tip.`;
    return habit();
  }
  function habit() {
    const by = twoBefore(night.tip); const them = `The ${team(night.team)}`;
    if (night.wait < LATE) return `Prepare both ways. ${them} almost never decide before ${by} ET.`;
    if (night.wait > EARLY) return `Check again at ${by} ET. ${them} decide earlier than most teams.`;
    return '';
  }
  // One moment moves. Lights out, then the men who came through, biggest last.
  const still = () => calm.matches || document.hidden;
  const stop = () => $('sheet').getAnimations({ subtree: true }).forEach((a) => a.cancel());
  function reveal() {
    stop(); if (still()) return;
    const up = [...$('wall').querySelectorAll('.rose')].sort((a, b) => a.dataset.x - b.dataset.x); const gap = Math.min(190, 760 / Math.max(1, up.length)); const css = getComputedStyle(document.documentElement);
    up.forEach((li, i) => {
      const at = { delay: 340 + i * gap, fill: 'backwards', easing: 'cubic-bezier(.16,1,.3,1)' };
      li.querySelector('.nm').animate([{ color: css.getPropertyValue('--dim') }, { color: css.getPropertyValue('--ink') }], { ...at, duration: 140 });
      li.querySelector('.after').animate([{ opacity: 0, transform: 'scale(.4)' }, { opacity: 1, transform: 'none' }], { ...at, duration: 260 });
    });
    ['wait', 'key'].forEach((id) => $(id).animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, delay: 340 + up.length * gap, fill: 'backwards' }));
  }
  function paint() {
    const root = document.documentElement.classList; root.toggle('done', stage === DONE); root.toggle('morning', stage === MORNING);
    const game = matchup(night);
    const healthy = night.live && !/Out|Questionable|Doubtful/.test(night.status);
    const title = stage === ASK ? `Who is out${fresh ? ' tonight' : ''}?` : healthy ? `Without ${night.star}` : `${night.star} is ${stage === MORNING ? (night.status ?? 'questionable').toLowerCase() : 'out'}.`;
    $('who').textContent = title; document.title = `${title} ${game} | Next Man Up`; $('wait').textContent = stage === ASK ? '' : advice();
    const size = `${stage === MORNING ? 'If he sits: bigger' : 'Bigger'} name, better chance of ${RISE}+ extra minutes.`;
    $('key').replaceChildren(...(stage === ASK ? [`${game}, ${night.tip} ET. Tap him, and see who to prepare for.${night.sheets.some((s) => s.reported === false) ? ` The ${team(night.team)} had not filed their injury report by midnight, so others may be out too.` : ''}`] : stage === DONE ? [`${night === worst ? 'Our worst miss. ' : ''}${mine() ? unlisted() : verdict()}`.trim()] : [size, ...(stage === OUT ? [el('span', 'hint', ' Tap one for details.')] : [])]));
    const ball = document.querySelector('.ball'); if (ball) ball.textContent = stage !== DONE ? 'has the ball' : night.ballok ? 'ran the offense' : 'did not run the offense';
    $('flip').hidden = stage === ASK; $('flip').textContent = night.live && stage === OUT ? 'Someone else is out' : ['He’s ruled out', 'What happened?', 'Next night'][stage];
    document.querySelector('meta[name=theme-color]').content = stage === DONE ? '#000000' : '#ffffff';
  }
  const unsure = (n) => (n.live ? /Questionable|Doubtful/.test(n.status) : n.wait != null && n.id !== first);
  const place = () => nights.findIndex((n) => n.id === (night.parent ?? night.id));
  const landing = () => (fresh ? teams.find((t) => t.sheets.some((s) => s.status === 'Questionable')) ?? teams[0] : null) ?? past.find((n) => n.id === first) ?? past[0];
  function pick() {
    $('night').hidden = !night; night ??= landing(); stop();   // nothing to go back to on arrival document.documentElement.classList.remove('done', 'morning'); document.querySelector('meta[name=theme-color]').content = '#ffffff';
    $('game').textContent = `Back to ${matchup(night)}`; document.title = `${$('facing').textContent} | Next Man Up`; scrollTo(0, 0); $('facing').focus({ preventScroll: true });
  }
  const picking = () => !$('picker').hidden;
  function open(id, done = false) {
    const choosing = id === 'games' || (!id && fresh && teams.length > 0); const leaving = picking() && !choosing; $('picker').hidden = !choosing; $('sheet').hidden = choosing; document.documentElement.classList.toggle('picking', choosing);
    if (choosing) { pick(); return; }
    $('night').hidden = false;
    if (leaving) $('who').focus({ preventScroll: true });   // only now can it take focus
    const asked = [...nights, ...sheets].find((n) => n.id === id); if (id && !asked) history.replaceState(null, '', location.pathname);
    night = asked ?? landing(); const i = place(); stop();
    stage = night.sheets ? ASK : done && !night.live ? DONE : unsure(night) ? MORNING : OUT;
    $('game').textContent = label(nights[i]); $('prev').setAttribute('aria-disabled', i === 0); $('next').setAttribute('aria-disabled', i === nights.length - 1);
    if (stage === ASK) { $('wall').replaceChildren(...night.sheets.map(choice)); paint(); return; }
    const cross = oversold(night); const blind = night.players.filter((p) => p.c == null);
    $('wall').replaceChildren(...known(night).map((p) => item(p, p === cross)), ...blind.map((p) => item(p, false))); mark(); if (wide.matches) document.querySelector('#wall button').click(); paint(); if (stage === DONE) reveal();
  }
  let next = false; const go = (id, done = false) => { next = done; if (location.hash.slice(1) === id) { next = false; open(id, done); } else location.hash = id; };
  const show = (n, done) => { go(n.id, done); scrollTo(0, 0); $('who').focus({ preventScroll: true }); };
  const step = (by) => { const n = nights[place() + by]; if (n) go(n.id); };
  const label = (n) => `${n.live && fresh ? 'Tonight' : past.includes(n) ? `Replay ${day(n.date)}` : day(n.date)}, ${matchup(n)}`;
  drawGames({ teams, season, past, fresh, choose: (n) => show(n) });
  const leave = () => show(night, stage === DONE);
  $('night').onclick = () => (picking() ? leave() : go('games')); $('prev').onclick = () => step(-1); $('next').onclick = () => step(1);
  $('flip').onclick = () => { if (night.live && stage === OUT) { show({ id: night.parent }); return; } if (stage === DONE) { show(nights[(place() + 1) % nights.length]); return; } stage += 1; scrollTo(0, 0); paint(); if (stage === DONE) reveal(); else stop(); };
  addEventListener('keydown', (e) => { if (e.metaKey || e.ctrlKey || e.altKey) return; if (picking()) { if (e.key === 'Escape') leave(); return; } if (e.key === 'ArrowLeft') step(-1); if (e.key === 'ArrowRight') step(1); });
  $('eg').onclick = () => show(past.find((n) => n.id === first), false); $('worst').onclick = () => show(worst, true); $('am').onclick = () => show(past.find((n) => n.wait != null && n.wait < LATE) ?? past.find((n) => n.wait != null));
  addEventListener('hashchange', () => { open(location.hash.slice(1), next); next = false; });
  tell(tonight);
  $('loading').hidden = true; document.querySelector('header').hidden = false; $('proof').hidden = false; open(location.hash.slice(1));
}
// The numbers under "Can you trust the size?", the ball and the live record come from the files the pipeline measured.
const percent = (x) => `${Math.round(100 * x)}%`;
let proof = {};
function tell(tonight) {
  const { evidence, score } = proof; if (tonight) $('sealed').textContent = `Latest sheets: ${day(tonight.day)}, using what was known at midnight ET, sealed ${new Date(tonight.sealed_at).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: 'America/New_York' }).toLowerCase()} ET. Each team shows its regulars who played the last game.${tonight.skipped?.length ? ` No sheet for ${tonight.skipped.map((k) => `${k.what} (${k.why})`).join(', ')}.` : ''} `;
  if (!evidence) { document.querySelectorAll('.measured').forEach((e) => { e.hidden = true; }); return; }
  const rows = [4, 2, 0].map((k) => evidence.all.fifths[k]);
  document.querySelectorAll('.sizes li').forEach((li, i) => { li.style.setProperty('--c', rows[i][0]); li.querySelector('b').textContent = percent(rows[i][1]); });
  $('tested').textContent = `Tested on ${evidence.all.sheets.toLocaleString('en-US')} real absences, using only what was known at midnight and only earlier seasons. With one regular out the biggest names come through a little less, ${percent(evidence.one_regular_out.fifths[4][1])}; with two or more out, more, ${percent(evidence.two_or_more_out.fifths[4][1])}.`;
  const three = evidence.three_names;
  $('won').textContent = `At least one of our three biggest names came through ${percent(three.ours)} of the time. Pick three from past games without the star and it is ${percent(three.past_games)}. Pick the three who play least among men who played last game, ${percent(three.least_used_active)}. Pick three at random, ${percent(evidence.all.random_three)}.`;
  $('missing').textContent = `We list only men with regular recent minutes. In ${percent(1 - three.biggest_riser_was_listed)} of absences, the biggest jump came from someone we did not list.`;
  $('balls').textContent = `When he plays, he leads his team’s offense ${percent(evidence.ball.right_when_he_played)} of the time.`;
  if (!score?.sheets) return;
  $('record').hidden = false;
  $('recordtext').textContent = score.graded
    ? `${score.graded} ${score.graded === 1 ? 'sheet' : 'sheets'} graded so far, from ${score.team_nights} team ${score.team_nights === 1 ? 'night' : 'nights'}. Our three biggest names caught someone who came through ${percent(score.three)} of the time; a random three would manage ${percent(score.random_three)}.${score.graded < 100 ? ' That is too few to judge yet.' : ''}`
    : `${score.sheets} sheets sealed before tip-off, none graded yet. A sheet counts only if its man really sits.`;
}
$('loading').hidden = false;
const load = (name) => fetch(`data/${name}.json`, { cache: 'no-cache' }).then((r) => { if (!r.ok) throw new Error(`${name}: ${r.status}`); return r.json(); });
const optional = (name, instead) => load(name).catch(() => instead);
Promise.all([load('replays'), optional('tonight', null), optional('season', []), optional('evidence', null), optional('score', null)])
  .then(([replays, tonight, season, evidence, score]) => { proof = { evidence, score }; start({ replays, tonight, season: season ?? [] }); })
  .catch((error) => { console.error(error); $('loading').hidden = true; $('sheet').hidden = true; document.querySelector('header').hidden = true; $('fail').hidden = false; });
