"""Project-local literature adapters. No credentials in requests from the model."""
import json
import os
import re
import sys
from urllib.parse import quote, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url):
    handlers = [NoRedirect()]
    if url.startswith("http://localhost:"):
        handlers.append(ProxyHandler({}))
    try:
        with build_opener(*handlers).open(Request(url, headers={"Accept": "application/json"}),
                                          timeout=18) as response:
            return json.load(response)
    except (OSError, ValueError) as exc:
        raise RuntimeError("Source unavailable: " + str(getattr(exc, "code", "network/JSON"))) from None


def doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", (value or "").strip(), flags=re.I).lower()
    if value and not re.fullmatch(r"10\.\d{4,9}/\S+", value):
        raise ValueError("Invalid DOI")
    return value


def paper(data, fallback=None):
    if not isinstance(data, dict) or not isinstance(data.get("title"), str) or not data["title"].strip():
        raise ValueError("title must be a nonempty string")
    title = data["title"].strip()
    ident = doi(data.get("DOI"))
    if not title or not (ident or fallback):
        raise ValueError("Missing title or stable identifier")
    return {"id": ident or fallback, "title": title, "DOI": ident,
            **{k: data[k] for k in ("type", "author", "issued", "container-title",
                "abstract", "URL", "volume", "issue", "page") if data.get(k)}}


def crossref_record(m):
    return paper({**m, "title": m["title"][0],
                  "container-title": (m.get("container-title") or [""])[0]})


def query(req, fetch=get):
    action = req["action"]
    if action == "verify":
        d = doi(req["doi"])
        if not d:
            raise ValueError("DOI required")
        m = fetch("https://api.crossref.org/works/" + quote(d, safe="/"))["message"]
        if doi(m["DOI"]) != d:
            raise ValueError("DOI mismatch")
        record = crossref_record(m)
        norm = lambda x: " ".join(x.casefold().split())
        return {"record": record, "title_match": norm(req["title"]) == norm(record["title"])
                if req.get("title") else None}
    if action == "import_csl":
        result = []
        for n, item in enumerate(req["items"], 1):
            ident = item.get("id") if isinstance(item, dict) else None
            try:
                result.append(paper(item, str(ident) if ident is not None else None))
            except ValueError as exc:
                raise ValueError(f"CSL item {n} (id={ident}): {exc}") from None
        return result
    start, limit = req.get("start", 0), req.get("limit", 25)
    if type(start) != int or start < 0 or type(limit) != int or not 1 <= limit <= 100:
        raise ValueError("Invalid pagination")
    if action == "crossref_search":
        params = {"query.bibliographic": req["query"].strip(), "rows": limit, "offset": start}
        if not params["query.bibliographic"]:
            raise ValueError("Empty query")
        if req.get("journals_only"):
            params["filter"] = "type:journal-article"
        data = fetch("https://api.crossref.org/works?" + urlencode(params))["message"]
        records = [crossref_record(m) for m in data["items"]
                   if m.get("title") and m["title"][0].strip() and m.get("DOI")]
        return {"source": "Crossref", "total": data["total-results"], "items": records,
                "skipped": len(data["items"]) - len(records)}
    if action == "zotero":
        collection = req["collection"]
        if not re.fullmatch("[A-Z0-9]{8}", collection):
            raise ValueError("Specify one Zotero collection key")
        url = "http://localhost:23119/api/users/0/collections/" + collection + "/items/top?"
        rows = fetch(url + urlencode(dict(start=start, limit=limit, format="csljson")))
        if isinstance(rows, dict):
            rows = rows["items"]
        return [paper(p, str(p["id"])) for p in rows if p.get("title")]
    if action != "search" or not req["query"].strip() or start % limit:
        raise ValueError("Search requires query and page-aligned start")
    params = dict(search=req["query"], per_page=limit, page=start // limit + 1)
    if os.getenv("OPENALEX_API_KEY"):
        params["api_key"] = os.environ["OPENALEX_API_KEY"]
    result = fetch("https://api.openalex.org/works?" + urlencode(params))
    out = []
    for w in result["results"]:
        if not w.get("title"):
            continue
        words = sorted((n, word) for word, positions in (w.get("abstract_inverted_index") or {}).items()
                       for n in positions)
        src = (w.get("primary_location") or {}).get("source") or {}
        item = paper({"title": w["title"], "DOI": w.get("doi"), "URL": w["id"],
                      "container-title": src.get("display_name"),
                      "author": [{"literal": a["author"]["display_name"]} for a in w.get("authorships", [])],
                      "abstract": " ".join(word for _, word in words),
                      "issued": {"date-parts": [[w["publication_year"]]]} if w.get("publication_year") else None,
                      "type": "article-journal" if src.get("type") == "journal" and w.get("type") == "article"
                      else "article"}, w["id"])
        item["openalex_retracted"] = w.get("is_retracted")
        out.append(item)
    return {"total": result["meta"]["count"], "items": out}


def export(rows):
    records = []
    for row in rows:
        p = json.loads(row["metadata"]) if row["metadata"] else {}
        p.pop("openalex_retracted", None)
        p.update(id=row["id"], title=row["title"])
        p.setdefault("type", "article")
        p["type"] = {"journal-article": "article-journal", "proceedings-article": "paper-conference",
                     "book-chapter": "chapter"}.get(p["type"], p["type"])
        records.append(p)
    return records


if __name__ == "__main__":
    print(json.dumps(query(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))))
