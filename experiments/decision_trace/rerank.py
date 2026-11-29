"""
Cross-encoder reranking and an evidence gate for query-time tracing.

Reciprocal rank fusion keeps only ranks, so it cannot say "nothing here is relevant". A
cross-encoder reads the question and a passage together and returns an absolute relevance score,
which the literature reports separates relevant from irrelevant evidence far better than embedding
similarity (see LITERATURE.md, recommendation 1).

This module scores the fused candidates for every question and stores the scores, so the gate
threshold can be chosen on dev without rerunning the language model.

Usage:
    venv/bin/python experiments/decision_trace/rerank.py --split dev
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import query  # noqa: E402
from traces_gold import TRACES  # noqa: E402

MODEL = "BAAI/bge-reranker-v2-m3"
CANDIDATES = 40   # fused windows per meeting sent to the reranker


class Reranker:
    def __init__(self, device="cuda"):
        self.device = device if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(MODEL)
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.model = AutoModelForSequenceClassification.from_pretrained(MODEL, dtype=dtype).to(self.device).eval()

    @torch.no_grad()
    def score(self, question, texts, batch=16):
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok([question] * len(texts[i:i + batch]), texts[i:i + batch], padding=True,
                           truncation=True, max_length=512, return_tensors="pt").to(self.device)
            # Raw logits: a sigmoid squashes most conversational passages to ~0 and loses resolution.
            out += self.model(**enc).logits.view(-1).float().tolist()
        return out


def fused_candidates(index, question, per_meeting=CANDIDATES):
    dense = index.vectors @ query.embed([question], "query")[0]
    sparse = index.bm25(question)
    fused = np.zeros(len(index.windows))
    for scores in (dense, sparse):
        for rank, i in enumerate(np.argsort(-scores)):
            fused[i] += 1.0 / (60 + rank)
    picked = {}
    for i in np.argsort(-fused):
        m = index.windows[i]["meeting"]
        if len(picked.setdefault(m, [])) < per_meeting:
            picked[m].append(int(i))
    return picked


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    args = ap.parse_args()
    out_path = HERE / "results" / "query" / args.split / "rerank_scores.json"
    cache_dir = HERE / "results" / "query" / "index"
    rr = Reranker()
    indexes, results = {}, {}
    t0 = time.time()
    for tid, series, kind, question, _ in TRACES[args.split]:
        if series not in indexes:
            indexes[series] = query.SeriesIndex(series, cache_dir)
        index = indexes[series]
        cands = fused_candidates(index, question)
        per_meeting = {}
        for m, ids in cands.items():
            scores = rr.score(question, [index.windows[i]["text"] for i in ids])
            per_meeting[m] = sorted(zip(ids, [round(s, 5) for s in scores]), key=lambda x: -x[1])
        results[tid] = {"kind": kind, "series": series,
                        "max": max(s for v in per_meeting.values() for _, s in v),
                        "per_meeting": per_meeting}
    out_path.write_text(json.dumps(results))
    print(f"scored {len(results)} questions in {time.time() - t0:.0f}s -> {out_path}")


if __name__ == "__main__":
    main()
