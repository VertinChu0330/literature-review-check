"""Offline reranking of reviewed records. No persistent index or network."""
import json
import math
import re
import sys
import unicodedata
from collections import Counter
from html import unescape


def tokens(text):
    text = unicodedata.normalize("NFKC", unescape(re.sub("<[^>]*>", " ", text))).casefold()
    for word in re.findall(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", text):
        if "\u3400" <= word[0] <= "\u9fff" and len(word) > 1:
            yield from (word[i:i+2] for i in range(len(word)-1))
        else:
            yield word


def terms_for(text):
    words = list(tokens(text))
    return Counter([w for w in words if w not in {"a", "an", "the", "for", "in", "on", "of", "and", "to"}]
                   + [a + " " + b for a, b in zip(words, words[1:])])


def unit(row):
    if not row or any(type(x) not in (int, float) or not math.isfinite(x) for x in row):
        raise ValueError("Invalid vector")
    norm = math.hypot(*row)
    if not norm or not math.isfinite(norm):
        raise ValueError("Invalid norm")
    return [x/norm for x in row]


def dot(a, b):
    return max(-1., min(1., sum(x*y for x, y in zip(a, b))))


def dense(req, texts, ids):
    mode = req.get("mode", "lexical")
    if mode == "lexical":
        return None, None
    if mode == "vectors":
        data = req["vectors"]
        if set(data["papers"]) != set(ids) or not data.get("model"):
            raise ValueError("Provide one named embedding model and exact eligible IDs")
        rows = [data["query"]] + [data["papers"][i] for i in ids]
        if len({len(x) for x in rows}) != 1:
            raise ValueError("Vector dimensions differ")
        return list(map(unit, rows)), None
    if mode not in ("lsa", "local"):
        raise ValueError("Unknown mode")
    try:
        if mode == "local":
            import os
            from sentence_transformers import SentenceTransformer
            path = os.getenv("LRC_MODEL_DIR")
            if not path or not os.path.isdir(path):
                return None, "Local model directory unavailable"
            model = SentenceTransformer(path, local_files_only=True, trust_remote_code=False,
                                        model_kwargs={"use_safetensors": True})
            rows = model.encode(texts, show_progress_bar=False)
        else:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from sklearn.decomposition import TruncatedSVD
            if len(ids) < 4:
                return None, "Too few records for LSA"
            tf = TfidfVectorizer(analyzer=tokens, sublinear_tf=True)
            matrix = tf.fit_transform(texts[1:])
            svd = TruncatedSVD(n_components=min(64, len(ids)//2, matrix.shape[1]), random_state=0)
            svd.fit(matrix)
            rows = svd.transform(tf.transform(texts))
        return list(map(unit, rows.tolist())), None
    except (ImportError, OSError, ValueError, RuntimeError, TypeError) as exc:
        return None, "Vector channel unavailable: " + type(exc).__name__


def run(req, root=None):
    query = req["query"].strip()
    translations = req.get("translations", [])
    if not isinstance(translations, list) or any(not isinstance(t, str) or not t.strip() for t in translations):
        raise ValueError("Invalid translations")
    required = req.get("required", [])
    if not isinstance(required, list) or any(k not in ("objective", "setting", "method", "data", "outcome") for k in required):
        raise ValueError("Invalid required dimensions")
    decisions = {}
    terms = set(terms_for(query))
    for variant in translations:
        terms.update(terms_for(variant))
    weight = req.get("lambda", 0.95)
    if not terms or not 0 <= weight <= 1:
        raise ValueError("Check query and lambda")
    groups = req.get("concepts", [])
    if not isinstance(groups, list) or any(not isinstance(g, list) or not g or
            any(not isinstance(t, str) or not t.strip() for t in g) for g in groups):
        raise ValueError("Invalid concept groups")
    papers, held, check = {}, [], {}
    seen = set()
    for item in req["candidates"]:
        i = item["id"].strip()
        if not i or i in seen:
            raise ValueError("Missing or duplicate ID")
        seen.add(i)
        if item.get("eligible") is not True or item.get("openalex_retracted") is True:
            decisions[i] = {"status": "retracted" if item.get("openalex_retracted") is True else "ineligible"}
            held.append(i)
            continue
        failed, unknown = [], []
        for k in required:
            verdict = item.get("evidence", {}).get(k, {})
            state = verdict.get("status", "unknown")
            if state not in ("yes", "no", "unknown"):
                raise ValueError("Invalid evidence status")
            if state == "unknown" or not all(isinstance(verdict.get(x), str) and verdict[x].strip()
                                             for x in ("location", "reason")):
                unknown.append(k)
            elif state == "no":
                failed.append(k)
        if failed or unknown:
            held.append(i)
            decisions[i] = dict(status="excluded" if failed else "pending", failed=failed, unknown=unknown)
            continue
        if type(item["tier"]) is not int or not item["title"].strip():
            raise ValueError("Missing review tier or title")
        text = " ".join(tokens(item["title"] + " " + (item.get("abstract") or "")))
        missing = [n for n, group in enumerate(groups, 1)
                   if not any((" " + " ".join(tokens(term)) + " ") in (" " + text + " ") for term in group)]
        if missing:
            check[i] = missing
        papers[i] = dict(item, id=i)
    if not papers:
        return dict(items=[], held=held, decisions=decisions, channels=[], warning=None)
    ids = list(papers)
    texts = [query] + [p["title"] + " " + (p.get("abstract") or "") for p in papers.values()]
    docs = {i: terms_for(t) for i, t in zip(ids, texts[1:])}
    avg = sum(sum(d.values()) for d in docs.values()) / len(ids) or 1
    df = Counter(t for d in docs.values() for t in d)
    bm = {}
    for i, d in docs.items():
        length = sum(d.values()) / avg
        bm[i] = sum(math.log1p((len(ids)-df[t]+.5)/(df[t]+.5))*d[t]*2.2 /
                    (d[t]+1.2*(.25+.75*length)) for t in sorted(terms.intersection(d)))
    vectors, warning = dense(req, texts, ids)
    sim = {}
    if vectors:
        vec = dict(zip(ids, vectors[1:]))
        sim = {i: dot(vectors[0], vec[i]) for i in ids}
    prefs = {}
    if req.get("learn") is True:
        import feedback
        prefs = {p["id"]: p for p in feedback.run(dict(action="rank", project=req["project"],
                                                       candidates=list(papers.values())), root)}
    out = []
    for tier, review in sorted({(p["tier"], i in check) for i, p in papers.items()}):
        pool = [i for i in ids if papers[i]["tier"] == tier and (i in check) == review]
        scores = dict.fromkeys(pool, 0.)
        for channel in (bm, sim):
            if not channel:
                continue
            values = sorted((channel[i] for i in pool if channel[i] > 0), reverse=True)
            for i in pool:
                if channel[i] > 0:
                    scores[i] += 61/(61+values.index(channel[i])) / (2 if sim else 1)
        overlap = dict.fromkeys(pool, 0.)
        while pool:
            def merit(i):
                return weight*scores[i] - (1-weight)*overlap[i]
            matched = [i for i in pool if scores[i] > 0]
            best = max(matched, key=lambda i: (merit(i), prefs.get(i, {}).get("preference", .5))) if matched else pool[0]
            row = dict(id=best, matched=bool(matched), missing_concepts=check.get(best, []), tier=tier, bm25=bm[best], cosine=sim.get(best),
                       rrf=scores[best], redundancy=overlap[best], mmr=merit(best))
            if prefs:
                row.update({k: prefs[best][k] for k in ("accept", "reject", "preference")})
            out.append(row)
            pool.remove(best)
            for i in pool:
                if vectors:
                    similarity = dot(vec[i], vec[best])
                else:
                    similarity = len(docs[i].keys() & docs[best].keys()) / max(1, len(docs[i].keys() | docs[best].keys()))
                overlap[i] = max(overlap[i], similarity)
    if not any(x["matched"] for x in out):
        out.sort(key=lambda row: (row["tier"], ids.index(row["id"])))
        warning = "; ".join(filter(None, [warning, "No positive match. Check language and query terms before using this order."]))
    return dict(items=out, held=held, decisions=decisions, channels=["bm25"] + ([req["mode"]] if vectors else []),
                warning=warning)


if __name__ == "__main__":
    print(json.dumps(run(json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))), allow_nan=False))
