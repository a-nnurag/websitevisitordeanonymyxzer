"""Run: python3 test_history.py"""
import history_demo as h

net = h.Network(users=3000, groups=30, seed=2)
assert all(20 * 0.4 <= len(f) <= 300 and i not in f for i, f in enumerate(net.friends))
assert all(u in net.followers[f] for u in range(50) for f in net.friends[u])
# scores: more links in the feed is better, a bigger feed is worse, no better than chance is nothing
assert h.score("mle", 9, 10, 50, 3000) > h.score("mle", 5, 10, 50, 3000) > h.score("mle", 5, 10, 200, 3000) > 0
assert h.score("mle", 1, 100, 300, 3000) == 0 and h.score("mle", 10, 10, 50, 3000) > 0
# widely shared links are thrown away
net.posters["everyone"] = set(range(500))
assert h.candidates(net, {"everyone", "nobody"})[1] == {}
assert h.rank(net, set()) == [] and h.found(net, 1, set()) == (False, 0.0)
# long histories are found, short ones often not; hiding clicks from the tracker protects the user
rows = h.experiment(net, sizes=(2, 20), trials=60)
assert rows[1]["mle"] > 0.9 and rows[1]["mle"] > rows[0]["mle"] and rows[1]["mle"] >= rows[1]["jaccard"]
assert h.experiment(net, sizes=(5,), trials=60, visible=0.2)[0]["mle"] < h.experiment(net, sizes=(5,), trials=60)[0]["mle"]
# the same seed gives the same result, so the report can be checked
again = [h.experiment(h.Network(users=1000, groups=10, seed=5), sizes=(5,), trials=30) for _ in range(2)]
assert again[0] == again[1]
print("all history tests passed")
