"""Can a browsing history without a name be matched to a profile? A simulation of the method in "De-anonymizing Web
Browsing Data with Social Networks" (Su, Shukla, Goel, Narayanan, 2017).

Everyone here is made up: the program invents a social network, lets invented users click links, removes their names and
tries to find them again. It reads no real data and is not connected to the visitor pages of this project.

python3 history_demo.py                       the full experiment (a table; --csv results.csv also saves it)
python3 history_demo.py --one --links 30      follow one invented user through search, crawl and rank

The three steps are the paper's. Search: who posted each visited link? Crawl: who follows those posters? These are the
candidates. Rank: whose feed explains the history best?
"""
import argparse
import csv
import math
import random
from collections import Counter

METHODS = ("mle", "intersection", "jaccard")
MAX_POSTERS = 100  # a link shared by more accounts than this says little about who clicked it


class Network:
    """Users follow popular accounts and accounts from their own interest group, so members of a group look alike."""

    def __init__(self, users=20000, groups=100, links_each=20, viral=200, seed=1):
        self.rng = rng = random.Random(seed)
        self.users = users
        ids = range(users)
        weights = [1 / (i + 1) ** 0.8 for i in ids]  # a few accounts are very popular
        rng.shuffle(weights)
        group = [rng.randrange(groups) for _ in ids]
        members = [[] for _ in range(groups)]
        for i in ids:
            members[group[i]].append(i)
        member_weights = [[weights[i] for i in m] for m in members]
        everyone = list(ids)
        total = []
        for w in weights:
            total.append(w + (total[-1] if total else 0))
        self.friends, self.followers = [], [[] for _ in ids]
        for i in ids:
            count = min(300, max(20, int(rng.lognormvariate(4.2, 0.7))))  # 20 to 300, as in the paper's sample
            near = rng.choices(members[group[i]], member_weights[group[i]], k=count // 2)
            far = rng.choices(everyone, cum_weights=total, k=count - count // 2)
            self.friends.append(sorted({*near, *far} - {i}))
            for f in self.friends[i]:
                self.followers[f].append(i)
        self.posts, self.posters = [], {}
        for i in ids:
            own = [f"{i}/{n}" for n in range(links_each - 2)]
            self.posts.append(own + [f"viral/{rng.randrange(viral)}" for _ in range(2)])
            for link in self.posts[i]:
                self.posters.setdefault(link, set()).add(i)

    def history(self, user, links, noise=0.0):
        """Links one user clicked: from their feed, and with probability noise from a friend of a friend."""
        found = set()
        while len(found) < links:
            source = self.rng.choice(self.friends[user])
            if self.rng.random() < noise:
                source = self.rng.choice(self.friends[source])
            found.add(self.rng.choice(self.posts[source]))
        return found


def candidates(net, history):
    """Search and crawl. -> (links kept, {user: how many kept links appeared in their feed})"""
    useful = [link for link in sorted(history) if 0 < len(net.posters.get(link, ())) <= MAX_POSTERS]
    hits = Counter()
    for link in useful:
        hits.update({follower for poster in net.posters[link] for follower in net.followers[poster]})
    return useful, hits


def score(method, hits, links, friends, users):
    if method == "intersection":
        return hits
    if method == "jaccard":  # history and feed: shared links / all links, with a feed about as big as the friend list
        return hits / (links + friends * 20 - hits)
    q, p = hits / links, friends / users  # share of the history in this feed; chance of that for a random link
    if q <= p:
        return 0.0
    return q * math.log(q / p) + ((1 - q) * math.log((1 - q) / (1 - p)) if q < 1 else 0)


def rank(net, history, method="mle"):
    """The likeliest users, best first: [(score, user)]"""
    useful, hits = candidates(net, history)
    scored = [(score(method, h, len(useful), len(net.friends[u]), net.users), u) for u, h in hits.items()]
    return sorted(scored, key=lambda x: (-x[0], x[1]))


def eccentricity(ranking):
    """How far the winner is ahead, in standard deviations. The paper's measure of how sure to be."""
    scores = [s for s, _ in ranking]
    if len(scores) < 2:
        return 0.0
    mean = sum(scores) / len(scores)
    spread = math.sqrt(sum((s - mean) ** 2 for s in scores) / len(scores))
    return (scores[0] - scores[1]) / spread if spread else 0.0


def found(net, user, history, method="mle"):
    """Was this user the single best match? A tie counts as a miss."""
    r = rank(net, history, method)
    return bool(r) and r[0][1] == user and (len(r) == 1 or r[0][0] > r[1][0]), eccentricity(r)


def experiment(net, sizes=(2, 3, 5, 10, 20, 30), trials=200, noise=0.2, visible=1.0):
    """-> [{links, mle, intersection, jaccard, sure}]; visible is the share of clicks a tracker manages to see."""
    out = []
    for size in sizes:
        right, results = Counter(), []
        for _ in range(trials):
            user = net.rng.randrange(net.users)
            history = net.history(user, size, noise)
            seen = {x for x in sorted(history) if net.rng.random() < visible}
            for method in METHODS:
                ok, gap = found(net, user, seen, method) if seen else (False, 0.0)
                right[method] += ok
                if method == "mle":
                    results.append((gap, ok))
        surest = sorted(results, key=lambda x: -x[0])[:trials // 2]
        out.append({"links": size, **{m: right[m] / trials for m in METHODS}, "sure": sum(ok for _, ok in surest) / len(surest)})
    return out


def show_one(net, links, noise):
    user = net.rng.randrange(net.users)
    history = net.history(user, links, noise)
    useful, hits = candidates(net, history)
    print(f"A user clicked {links} links. Name removed.\n")
    print(f"1. Search: {len(useful)} of the links are rare enough to help")
    print(f"2. Crawl:  {len(hits)} of {net.users} users follow someone who posted one of them")
    print("3. Rank:   best matches")
    ranking = rank(net, history)
    for s, u in ranking[:5]:
        print(f"     user {u:<6} score {s:5.2f}   {hits[u]} of {len(useful)} links in their feed, follows {len(net.friends[u])}"
              f"{'   <- the real one' if u == user else ''}")
    print(f"\nThe winner is {eccentricity(ranking):.1f} standard deviations ahead of second place.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--users", type=int, default=20000)
    p.add_argument("--links", type=int, default=30, help="with --one: links in the history")
    p.add_argument("--noise", type=float, default=0.2, help="share of clicks on links from outside the user's own feed")
    p.add_argument("--visible", type=float, default=1.0, help="share of clicks the tracker sees; a tracker blocker lowers it")
    p.add_argument("--trials", type=int, default=200)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--one", action="store_true")
    p.add_argument("--csv")
    a = p.parse_args()
    print(f"Inventing a network of {a.users} users...", flush=True)
    net = Network(a.users, seed=a.seed)
    if a.one:
        show_one(net, a.links, a.noise)
    else:
        table = experiment(net, trials=a.trials, noise=a.noise, visible=a.visible)
        print(f"\nFound the right user ({a.trials} tries per row)\n{'Links':>5}{'Paper method':>15}{'Intersection':>15}{'Jaccard':>10}{'Surest half':>14}")
        for r in table:
            print(f"{r['links']:>5}{r['mle']:>15.0%}{r['intersection']:>15.0%}{r['jaccard']:>10.0%}{r['sure']:>14.0%}")
        if a.csv:
            with open(a.csv, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, table[0].keys())
                w.writeheader()
                w.writerows(table)
