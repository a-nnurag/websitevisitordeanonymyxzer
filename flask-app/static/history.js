// The matching method of history_demo.py (Su et al., 2017) for the /history page. Every user and link is invented, and
// it all runs in the browser: nothing is sent or stored.
const TOPICS = {
  cricket: ["Match report: a last-over finish", "Why this bowler is hard to read", "Ranking the best catches"],
  cooking: ["A one-pot dinner for tired evenings", "How to rescue a salty dal", "Five ways with leftover rice"],
  coding: ["A bug that took three days", "Notes on writing smaller functions", "What I learned from a slow query"],
  travel: ["Two days in a hill town", "Packing light for a bike trip", "A quiet beach and how to reach it"],
  music: ["Songs for a long bus ride", "Learning guitar at thirty", "The story behind an old raga"],
  films: ["A small film worth your evening", "How that long shot was made", "Best endings, no spoilers"],
  gardening: ["Tomatoes on a balcony", "Why your tulsi is drooping", "Compost without the smell"],
  space: ["What the new moon photos show", "A comet you can see this week", "How a rocket lands itself"],
  photography: ["Shooting in bad light", "One lens for a month", "Street photos before sunrise"],
  running: ["From zero to five kilometres", "Shoes: what matters", "Running in the heat"],
  books: ["A novel I finished in a day", "Reading more, slowly", "Second-hand shops worth a visit"],
  chess: ["An endgame everyone gets wrong", "A trap in the first ten moves", "Learning from my worst loss"],
};
const NAMES = Object.keys(TOPICS);
const MAX_POSTERS = 100; // a link shared by more accounts than this says little about who clicked it
const POSTS = 20, VIRAL = 40;

function random(seed) { // mulberry32: the same seed gives the same network
  return () => {
    seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeNetwork(users = 5000, seed = 1) {
  const rand = random(seed), int = n => Math.floor(rand() * n);
  const cumulative = list => { let sum = 0; return list.map(u => (sum += weight[u])); };
  const pick = (list, sums) => { // weighted choice by binary search
    const x = rand() * sums[sums.length - 1];
    let lo = 0, hi = sums.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (sums[mid] > x) hi = mid; else lo = mid + 1; }
    return list[lo];
  };
  const everyone = Array.from({ length: users }, (_, i) => i);
  const weight = everyone.map(() => 1 / (1 + int(users)) ** 0.8); // a few accounts are very popular
  const topic = everyone.map(() => int(NAMES.length));
  const members = NAMES.map((_, t) => everyone.filter(u => topic[u] === t));
  const memberSums = members.map(cumulative), allSums = cumulative(everyone);
  const followers = everyone.map(() => []);
  const friends = everyone.map(u => {
    const count = Math.min(300, Math.max(20, Math.round(Math.exp(4.2 + 0.7 * Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand())))));
    const chosen = new Set();
    for (let i = 0; i < count; i++) chosen.add(i % 2 ? pick(members[topic[u]], memberSums[topic[u]]) : pick(everyone, allSums));
    chosen.delete(u);
    for (const f of chosen) followers[f].push(u);
    return [...chosen];
  });
  const posters = new Map(), posts = everyone.map(u => {
    const own = Array.from({ length: POSTS }, (_, n) => n < POSTS - 2 ? `${u}/${n}` : `viral/${int(VIRAL)}`);
    for (const link of own) posters.set(link, (posters.get(link) || new Set()).add(u));
    return own;
  });
  const net = { users, rand, topic, friends, followers, posts, posters };
  net.int = n => Math.floor(net.rand() * n);
  return net;
}

// Something for this user to read: mostly from accounts they follow, sometimes from a friend of a friend.
function feedItem(net, user, noise = 0.2) {
  let from = net.friends[user][net.int(net.friends[user].length)];
  const suggested = net.rand() < noise;
  if (suggested) from = net.friends[from][net.int(net.friends[from].length)];
  return { from, suggested, link: net.posts[from][net.int(POSTS)] };
}

function score(hits, links, friends, users) { // Theorem 1 of the paper
  const q = hits / links, p = friends / users;
  if (q <= p) return 0;
  return q * Math.log(q / p) + (q < 1 ? (1 - q) * Math.log((1 - q) / (1 - p)) : 0);
}

// -> {useful, candidates, ranking: [{user, score, hits}], lead}; lead is how many standard deviations first is ahead of second
function identify(net, links) {
  const useful = [...new Set(links)].filter(l => net.posters.has(l) && net.posters.get(l).size <= MAX_POSTERS);
  const hits = new Map();
  for (const link of useful) {
    const saw = new Set();
    for (const poster of net.posters.get(link)) for (const f of net.followers[poster]) saw.add(f);
    for (const u of saw) hits.set(u, (hits.get(u) || 0) + 1);
  }
  const ranking = [...hits].map(([user, h]) => ({ user, hits: h, score: score(h, useful.length, net.friends[user].length, net.users) }))
    .sort((a, b) => b.score - a.score || a.user - b.user);
  let lead = 0;
  if (ranking.length > 1) {
    const mean = ranking.reduce((s, r) => s + r.score, 0) / ranking.length;
    const spread = Math.sqrt(ranking.reduce((s, r) => s + (r.score - mean) ** 2, 0) / ranking.length);
    lead = spread ? (ranking[0].score - ranking[1].score) / spread : 0;
  }
  return { useful: useful.length, candidates: ranking.length, ranking, lead };
}

if (typeof module !== "undefined") module.exports = { makeNetwork, feedItem, identify, score, TOPICS, NAMES };
