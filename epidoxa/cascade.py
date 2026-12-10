"""Echo-Cascade Graph Collapse using 5-shingle Jaccard, 64-bit BLAKE2b SimHash, and NetworkX."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime

import networkx as nx

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_TS_FMT = "%Y-%m-%dT%H:%M:%S"


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall((text or "").lower())


def shingles(text: str, k: int = 5) -> set[tuple[str, ...]]:
    toks = _tokens(text)
    if len(toks) < k:
        return {tuple(toks)} if toks else set()
    return {tuple(toks[i : i + k]) for i in range(len(toks) - k + 1)}


def simhash(text: str, bits: int = 64) -> int:
    toks = _tokens(text)
    if not toks:
        return 0
    k = 5
    grams = [tuple(toks[i : i + k]) for i in range(max(1, len(toks) - k + 1))]
    vec = [0] * bits
    for gram in grams:
        h = int(hashlib.blake2b(" ".join(gram).encode("utf-8"), digest_size=8).hexdigest(), 16)
        for bit in range(bits):
            vec[bit] += 1 if (h >> bit) & 1 else -1
    out = 0
    for bit in range(bits):
        if vec[bit] > 0:
            out |= 1 << bit
    return out


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _parse_ts(ts: str) -> datetime:
    try:
        return datetime.strptime(ts[:19], _TS_FMT)
    except ValueError:
        return datetime.min


@dataclass
class Cluster:
    members: list = field(default_factory=list)
    origin: object = None
    burst_hours: float = 0.0
    domains: int = 0

    @property
    def size(self) -> int:
        return len(self.members)


@dataclass
class Cascade:
    raw_sources: int
    n_eff: int
    echo_ratio: float
    burst_hours: float
    domains: int
    clusters: list[Cluster]
    graph_edges: list[dict] = field(default_factory=list)

    def verdict(self, min_independent: int = 2) -> str:
        if self.n_eff >= min_independent:
            return "CORROBORATED"
        if self.echo_ratio >= 3.0:
            return "QUARANTINED_ECHO_CASCADE"
        return "SINGLE_SOURCE"


def collapse(docs: list, jac_threshold: float = 0.45, ham_threshold: int = 10) -> Cascade:
    """Cluster paraphrased/cloned items into temporal origin trees and compute N_eff."""
    n = len(docs)
    if n == 0:
        return Cascade(0, 0, 0.0, 0.0, 0, [], [])

    sh = [shingles(d.text) for d in docs]
    hs = [simhash(d.text) for d in docs]
    times = [_parse_ts(d.ts) for d in docs]

    graph = nx.Graph()
    for i, d in enumerate(docs):
        graph.add_node(i, doc_id=d.id)

    edges: list[dict] = []
    for i in range(n):
        for j in range(i + 1, n):
            jac = jaccard(sh[i], sh[j])
            ham = hamming(hs[i], hs[j])
            if jac >= jac_threshold or ham <= ham_threshold:
                graph.add_edge(i, j)
                src_idx, dst_idx = (i, j) if (times[i], docs[i].id) <= (times[j], docs[j].id) else (j, i)
                edges.append(
                    {
                        "source": docs[src_idx].id,
                        "target": docs[dst_idx].id,
                        "jaccard": round(jac, 3),
                        "hamming": ham,
                    }
                )

    clusters: list[Cluster] = []
    for comp in nx.connected_components(graph):
        ordered = sorted(comp, key=lambda idx: (times[idx], docs[idx].id))
        comp_times = [times[idx] for idx in ordered]
        burst = (max(comp_times) - min(comp_times)).total_seconds() / 3600.0 if len(comp_times) > 1 else 0.0
        clusters.append(
            Cluster(
                members=[docs[idx] for idx in ordered],
                origin=docs[ordered[0]],
                burst_hours=round(burst, 2),
                domains=len({docs[idx].domain for idx in ordered}),
            )
        )

    clusters.sort(key=lambda c: (-c.size, str(c.origin.id)))
    n_eff = len(clusters)
    return Cascade(
        raw_sources=n,
        n_eff=n_eff,
        echo_ratio=round(n / n_eff, 2) if n_eff else 0.0,
        burst_hours=round(max(c.burst_hours for c in clusters), 2),
        domains=len({d.domain for c in clusters for d in c.members}),
        clusters=clusters,
        graph_edges=edges,
    )
