"""
Brand map: which brands get talked about together, and which communities they form.

Graph:  one node per brand. Two brands are linked when the same comment mentions both
        (a link counts double when the comment is about dupes or alternatives).
        A comment under a brand's own video also links that brand to every brand it names.
Communities: Girvan–Newman (repeatedly remove the edge with the highest betweenness).
        Of all the splits it produces, the one with the highest modularity is kept.
Also:   betweenness centrality (bridge brands that connect communities) and
        PageRank (brands everyone compares themselves to).

Writes site/data/graph.json.
"""
import itertools
import re

import networkx as nx
from networkx.algorithms import community as nxc

ALIASES = {  # pattern -> display name
    r"e\.?l\.?f\.?": "e.l.f.", r"nyx": "NYX", r"maybelline": "Maybelline", r"lakm[eé]": "Lakmé",
    r"wet ?n ?wild": "Wet n Wild", r"milani": "Milani", r"colou?rpop": "ColourPop", r"essence": "Essence",
    r"(makeup )?revolution": "Makeup Revolution", r"l'?or[eé]al": "L'Oréal", r"mac": "MAC", r"nykaa": "Nykaa",
    r"sugar( cosmetics)?": "Sugar", r"swiss beauty": "Swiss Beauty", r"kay beauty": "Kay Beauty",
    r"vaseline": "Vaseline", r"aquaphor": "Aquaphor", r"burt'?s bees": "Burt's Bees", r"laneige": "Laneige",
    r"summer fridays": "Summer Fridays", r"rhode": "Rhode", r"fenty": "Fenty Beauty", r"rare beauty": "Rare Beauty",
    r"dior": "Dior", r"glossier": "Glossier", r"charlotte tilbury|\bct\b": "Charlotte Tilbury", r"huda": "Huda Beauty",
    r"benefit": "Benefit", r"mars": "MARS", r"insight": "Insight", r"faces canada": "Faces Canada",
    r"minimalist": "Minimalist", r"the ordinary": "The Ordinary", r"cerave": "CeraVe", r"dot ?(and|&) ?key": "Dot & Key",
    r"plum": "Plum", r"mamaearth": "Mamaearth",
}
PATTERNS = [(re.compile(rf"(?<![a-z]){p}(?![a-z])"), name) for p, name in ALIASES.items()]
TIER = {
    "Luxury": {"Dior", "Charlotte Tilbury", "Fenty Beauty", "Rare Beauty", "Huda Beauty", "Benefit", "Glossier",
               "Rhode", "Laneige", "Summer Fridays", "MAC"},
    "Drugstore": {"e.l.f.", "NYX", "Maybelline", "Wet n Wild", "Milani", "ColourPop", "Essence",
                  "Makeup Revolution", "L'Oréal"},
    "Indian": {"Lakmé", "Nykaa", "Sugar", "Swiss Beauty", "Kay Beauty", "MARS", "Insight", "Faces Canada",
               "Minimalist", "Dot & Key", "Plum", "Mamaearth"},
    "Skincare basics": {"The Ordinary", "CeraVe", "Vaseline", "Aquaphor", "Burt's Bees"},
}
TIER_OF = {b: t for t, bs in TIER.items() for b in bs}
LABEL = {"Luxury": "Luxury favourites", "Drugstore": "Drugstore dupes", "Indian": "Indian brands",
         "Skincare basics": "Skincare basics"}


def brands_in(text):
    t = text.lower()
    return {name for rx, name in PATTERNS if rx.search(t)}


def video_brand(b):
    if not isinstance(b, str) or b == "Multi":
        return None
    found = brands_in(b)
    return next(iter(found), None)


def build_graph(c, min_co=3, min_node=5, top_k=4):
    """Co-mention graph. Edge strength = cosine association co(a,b) / sqrt(m(a) m(b)), so a brand
    that is mentioned everywhere (e.l.f.) doesn't link to everything. Each brand keeps only its
    top_k strongest links, which leaves the real structure for Girvan–Newman to find."""
    co, mentions = {}, {}
    for text, own, is_dupe in zip(c["text"], c["brand"], c["asp_dupe"]):
        named = brands_in(text)
        for b in named:
            mentions[b] = mentions.get(b, 0) + 1
        ob = video_brand(own)
        group = named | ({ob} if ob and named and is_dupe else set())
        w = 2 if is_dupe else 1
        for pair in itertools.combinations(sorted(group), 2):
            co[pair] = co.get(pair, 0) + w
    strength = {p: n / ((mentions.get(p[0], 1) * mentions.get(p[1], 1)) ** 0.5)
                for p, n in co.items() if n >= min_co and mentions.get(p[0], 0) >= min_node and mentions.get(p[1], 0) >= min_node}
    keep = set()
    for node in {x for p in strength for x in p}:
        mine = sorted((p for p in strength if node in p), key=lambda p: -strength[p])[:top_k]
        keep.update(mine)
    G = nx.Graph()
    for a, b in keep:
        G.add_edge(a, b, weight=round(strength[(a, b)], 4), co=co[(a, b)])
    if G.number_of_nodes():  # keep the biggest connected piece so the map reads as one picture
        G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    return G, mentions


def girvan_newman_best(G, max_levels=12):
    """Girvan–Newman (remove the edge with the highest betweenness, recompute, repeat).
    Each level gives one more community; keep the level with the highest modularity."""
    best, best_q, history = [set(G)], -1.0, []
    for parts in itertools.islice(nxc.girvan_newman(G.copy()), max_levels):
        q = nxc.modularity(G, parts, weight="weight")
        history.append({"communities": len(parts), "modularity": round(q, 3)})
        if q > best_q:
            best, best_q = [set(p) for p in parts], q
    return best, best_q, history


GROUPS = {  # what a community is about, judged by who is in it
    "Lip care": {"Laneige", "Vaseline", "Aquaphor", "Rhode", "Summer Fridays", "Burt's Bees"},
    "Skincare actives": {"Minimalist", "The Ordinary", "CeraVe", "Dot & Key", "Plum", "Mamaearth"},
    "Indian makeup": {"Lakmé", "Nykaa", "Sugar", "Swiss Beauty", "Kay Beauty", "MARS", "Insight", "Faces Canada"},
    "Drugstore dupes": TIER["Drugstore"],
    "Luxury makeup": TIER["Luxury"] - {"Laneige", "Rhode", "Summer Fridays"},
}


def community_label(members, used):
    score = {g: len(members & s) / len(members) for g, s in GROUPS.items()}
    top = sorted(score.items(), key=lambda x: -x[1])
    if top[0][1] == 0:
        label = "Other"
    elif {top[0][0], top[1][0]} == {"Drugstore dupes", "Luxury makeup"} and top[1][1] >= 0.25:
        label = "Makeup: high-end vs dupes"
    else:
        label = top[0][0]
    base, k = label, 2
    while label in used:
        label, k = f"{base} {k}", k + 1
    used.add(label)
    return label


def build(c):
    G, mentions = build_graph(c)
    if G.number_of_nodes() < 4:
        return None
    comms, q, history = girvan_newman_best(G)
    for a, b, d in G.edges(data=True):
        d["dist"] = 1.0 / d["weight"]
    btw = nx.betweenness_centrality(G, weight="dist", normalized=True)
    pr = nx.pagerank(G, weight="weight")
    try:  # Kamada–Kawai spreads the brands out more evenly than a spring layout
        pos = nx.kamada_kawai_layout(G, weight=None)
    except Exception:
        pos = nx.spring_layout(G, weight="weight", seed=7, iterations=200)
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    nx_ = lambda v, lo, hi: round((v - lo) / ((hi - lo) or 1), 4)
    used, comm_out, comm_of = set(), [], {}
    comms = sorted(comms, key=len, reverse=True)
    for i, m in enumerate(comms):
        label = community_label(m, used)
        for b in m:
            comm_of[b] = i
        comm_out.append({"id": i, "label": label, "members": sorted(m, key=lambda b: -pr[b])})
    nodes = [{"id": n, "community": comm_of[n], "mentions": int(mentions.get(n, 0)), "degree": int(G.degree(n)),
              "betweenness": round(btw[n], 4), "pagerank": round(pr[n], 4), "tier": TIER_OF.get(n),
              "x": nx_(pos[n][0], min(xs), max(xs)), "y": nx_(pos[n][1], min(ys), max(ys))} for n in G]
    edges = [{"source": a, "target": b, "weight": d["weight"], "co": int(d["co"])} for a, b, d in G.edges(data=True)]
    bridges = sorted(nodes, key=lambda n: -n["betweenness"])[:5]
    return {"nodes": nodes, "edges": edges, "communities": comm_out, "modularity": round(q, 3),
            "history": history, "bridges": [b["id"] for b in bridges],
            "most_compared": [n["id"] for n in sorted(nodes, key=lambda n: -n["pagerank"])[:5]]}
