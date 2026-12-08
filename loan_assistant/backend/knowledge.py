"""Policy retrieval: a tiny TF-IDF search over the sample policy sheet.

This is the *retrieval* component. Passages live in ``data/knowledge_base.json``;
each answer is returned verbatim together with its passage ID, so the
assistant can cite the source instead of generating policy text.

Method: lower-case word tokens -> stop-word removal -> light stemming (strip a
plural ``s`` and truncate to five letters) -> synonym expansion -> TF-IDF
scoring with field weights (keywords x3, title x2, text x1). A match must reach
``MIN_SCORE`` to count; below that the caller is told there is no match.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

from .rulebook import DATA_DIR, RuleBook

STOPWORDS = frozenset(
    "a an the is are was were be been am of to for in on at by and or but with without it its this that these those "
    "what whats which who whom whose why when where how do does did can could should would will shall may might "
    "i me my mine we our you your he she they them there here any some please tell about explain need want like "
    "get give know much many also just so if then than as from into over under again ok okay".split()
)
SYNONYMS = {
    "roi": ["interest", "rate"],
    "salary": ["income"],
    "earnings": ["income"],
    "emis": ["emi"],
    "instalment": ["emi", "installment"],
    "installment": ["emi"],
    "longest": ["maximum", "tenure"],
    "shortest": ["minimum", "tenure"],
    "max": ["maximum"],
    "min": ["minimum"],
    "biggest": ["maximum"],
    "highest": ["maximum"],
    "smallest": ["minimum"],
    "lowest": ["minimum"],
    "apply": ["submit", "application"],
    "qualify": ["eligible"],
    "eligibility": ["eligible"],
    "paperwork": ["documents"],
    "document": ["documents"],
    "cibil": ["credit", "score"],
    "repayment": ["tenure"],
}
FIELD_WEIGHTS = {"keywords": 3.0, "title": 2.0, "text": 1.0}
MIN_SCORE = 2.5


def tokenize(text: str) -> List[str]:
    out: List[str] = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in STOPWORDS:
            continue
        out.append(word)
        out.extend(SYNONYMS.get(word, []))
    return out


def stem(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return word[:5]


def _stems(text: str) -> List[str]:
    return [stem(w) for w in tokenize(text)]


class PolicyKnowledgeBase:
    def __init__(self, passages: List[Dict[str, Any]]) -> None:
        self.passages = passages
        self._fields = []  # per passage: {field: Counter(stem -> count)}
        for p in passages:
            self._fields.append({
                "keywords": Counter(_stems(" ".join(p.get("keywords", [])))),
                "title": Counter(_stems(p["title"])),
                "text": Counter(_stems(p["text"])),
            })
        n = len(passages)
        df: Counter = Counter()
        for fields in self._fields:
            seen = set()
            for counter in fields.values():
                seen.update(counter.keys())
            df.update(seen)
        self._idf = {term: math.log(1 + n / count) for term, count in df.items()}

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, rulebook: RuleBook, path: Optional[Path] = None) -> "PolicyKnowledgeBase":
        path = Path(path) if path else DATA_DIR / "knowledge_base.json"
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)["passages"]
        values = rulebook.placeholders()
        passages = []
        for p in raw:
            q = dict(p)
            q["text"] = p["text"].format(**values)
            passages.append(q)
        return cls(passages)

    # ------------------------------------------------------------------ search
    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """Return up to ``top_k`` passages whose score reaches ``MIN_SCORE``, best first."""
        q_terms = Counter(_stems(query))
        scored = []
        for passage, fields in zip(self.passages, self._fields):
            score = 0.0
            for term, q_count in q_terms.items():
                idf = self._idf.get(term, 0.0)
                if idf == 0.0:
                    continue
                weighted_tf = sum(FIELD_WEIGHTS[name] * (1 if counter.get(term) else 0) for name, counter in fields.items())
                score += idf * weighted_tf * (1 + math.log(q_count))
            if score >= MIN_SCORE:
                scored.append({"id": passage["id"], "title": passage["title"], "text": passage["text"], "score": round(score, 3)})
        scored.sort(key=lambda m: (-m["score"], m["id"]))
        return scored[:top_k]
