// The "Best snakes" window: the longest, the top rated, and your own last runs.

const $ = (id) => document.getElementById(id);
const tabs = [...document.querySelectorAll('#tabs button')];

const solo = document.documentElement.dataset.mode === 'solo';

async function load(path) {
  if (solo) return (await import('./solo.js')).savedScores();
  const token = localStorage.getItem('snake-token') ?? '';
  const answer = await fetch(path, { headers: { Authorization: `Bearer ${token}` } });
  if (!answer.ok && answer.status !== 401) throw new Error(answer.statusText);
  return answer.ok ? answer.json() : null;
}

function row(rank, who, detail, value) {
  const item = document.createElement('li');
  for (const [name, text] of [...(rank ? [['rank', rank]] : []), ['who', who], ['value', value]]) {
    const part = document.createElement('span');
    part.className = name;
    part.textContent = text;
    if (name === 'who') part.append(Object.assign(document.createElement('small'), { textContent: detail }));
    item.append(part);
  }
  return item;
}

const caught = (count) => (count === 0 ? '' : count === 1 ? 'made 1 snake crash' : `made ${count} snakes crash`);
const ENDINGS = { edge: 'Hit the edge', self: 'Ran into yourself', left: 'Left the arena' };
const lasted = (seconds) => (seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)} min ${seconds % 60} s`);

async function show(list) {
  for (const tab of tabs) tab.setAttribute('aria-pressed', tab.dataset.list === list);
  let rows = [];
  let note = '';
  try {
    if (list === 'mine') {
      const me = await load('api/me');
      rows = (me?.runs ?? []).slice(0, 8).map((run) => {
        const how = run.ending === 'snake' ? `Ran into ${run.ended_by}` : ENDINGS[run.ending];
        return row('', how, [lasted(run.seconds), caught(run.caught)].filter(Boolean).join(', '), `${run.length} long`);
      });
      note = me ? `Your rating is ${me.rating}. Your longest ever is ${me.best}.` : 'Play once and your runs show up here.';
    } else {
      const leaders = (await load('api/leaders'))[list];
      rows = leaders.map((player, i) =>
        row(i + 1, player.name, caught(player.caught), list === 'best' ? `${player.best} long` : player.rating),
      );
      if (!rows.length) note = 'Nobody has finished a run yet. Be the first!';
      else if (list === 'rating') note = 'You gain points when a snake crashes into you, and lose them when you crash.';
    }
  } catch {
    note = "Couldn't load the scores. Try again in a moment.";
  }
  if (tabs.find((tab) => tab.dataset.list === list).ariaPressed !== 'true') return; // changed tab since
  $('list').replaceChildren(...rows);
  $('list-note').textContent = note;
}

if (solo) {
  $('tabs').hidden = true;
  $('open-scores').textContent = $('scores-title').textContent = 'Your runs';
}
for (const tab of tabs) tab.addEventListener('click', () => show(tab.dataset.list));
$('open-scores').addEventListener('click', () => {
  $('scores').showModal();
  show(solo ? 'mine' : 'best');
});
$('scores').addEventListener('click', (event) => event.target === $('scores') && $('scores').close());
