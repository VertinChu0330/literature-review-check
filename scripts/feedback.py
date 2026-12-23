"""Local project feedback. Python 3.10+, standard library only."""
import catalog
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

FEATURES = {"replication", "field_data", "open_data", "external_validation", "review"}


def key(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Nonempty string required")
    return value.strip()


def run(req, root=None):
    action = req["action"]
    if action == "blank":
        return req["candidates"]
    project = key(req["project"])
    folder = Path(root) if root else Path.home() / ".literature-review-check"
    path = folder / (hashlib.sha256(project.encode()).hexdigest() + ".sqlite3")
    if action == "init":
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=False)
    if not path.is_file():
        raise ValueError("Unknown project. Initialize explicitly.")
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        with db:
            if action in ("save", "feedback", "undo"):
                db.execute("BEGIN IMMEDIATE")
            if action == "init":
                db.executescript("""
                    CREATE TABLE papers(id TEXT PRIMARY KEY, title TEXT NOT NULL);
                    CREATE TABLE events(seq INTEGER PRIMARY KEY, paper TEXT, feature TEXT,
                        vote INTEGER, undone INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
                """)
                return {"initialized": True}
            if action in ("save", "export_csl"):
                db.execute("CREATE TABLE IF NOT EXISTS catalog(id TEXT PRIMARY KEY, metadata TEXT NOT NULL)")
            if action == "export_csl":
                return catalog.export(db.execute("SELECT papers.*, metadata FROM papers LEFT JOIN catalog USING(id) ORDER BY papers.id"))
            if action == "save":
                for p in req["papers"]:
                    paper, title = key(p["id"]), key(p["title"])
                    old = db.execute("SELECT title FROM papers WHERE id=?", (paper,)).fetchone()
                    if old and old[0] != title:
                        raise ValueError("ID already belongs to a different title")
                    db.execute("INSERT OR IGNORE INTO papers VALUES(?,?)", (paper, title))
                    if set(p) - {"id", "title"}:
                        meta = catalog.paper(p, paper)
                        if meta["id"] != paper:
                            raise ValueError("Use normalized DOI as ID")
                        if "openalex_retracted" in p:
                            meta["openalex_retracted"] = p["openalex_retracted"]
                        row = db.execute("SELECT metadata FROM catalog WHERE id=?", (paper,)).fetchone()
                        merged = json.loads(row[0]) if row else {}
                        for field, value in meta.items():
                            if value is None or (isinstance(value, str) and not value.strip()):
                                continue
                            if merged.get(field) and merged[field] != value:
                                if field in ("author", "issued", "DOI"):
                                    raise ValueError(f"Review conflicting {field} for {paper}")
                                continue
                            merged[field] = value
                        db.execute("INSERT OR REPLACE INTO catalog VALUES(?,?)", (paper, json.dumps(merged)))
                return {"saved": len(req["papers"])}
            if action in ("feedback", "undo"):
                paper, feature = key(req["id"]), key(req["feature"])
                if feature not in FEATURES or not db.execute(
                        "SELECT 1 FROM papers WHERE id=?", (paper,)).fetchone():
                    raise ValueError("Unknown paper or feature")
                if action == "undo":
                    old = db.execute("SELECT seq FROM events WHERE paper=? AND feature=? AND undone=0 ORDER BY seq DESC LIMIT 1",
                                     (paper, feature)).fetchone()
                    if not old:
                        raise ValueError("No feedback")
                    db.execute("UPDATE events SET undone=1 WHERE seq=?", (old[0],))
                    return {"undone": old[0]}
                else:
                    vote = {"accept": 1, "reject": 0, "clear": None}[req["decision"]]
                prev = db.execute("SELECT seq,vote FROM events WHERE paper=? AND feature=? AND undone=0 ORDER BY seq DESC LIMIT 1",
                                  (paper, feature)).fetchone()
                if (prev[1] if prev else None) == vote:
                    return {"event": prev[0] if prev else None, "active_vote": vote, "unchanged": True}
                seq = db.execute("INSERT INTO events(paper,feature,vote) VALUES(?,?,?)",
                                 (paper, feature, vote)).lastrowid
                return {"event": seq, "active_vote": vote}
            if action == "library":
                return [dict(row) for row in db.execute("SELECT * FROM papers ORDER BY id")]
            if action == "history":
                return [dict(row) for row in db.execute("SELECT * FROM events ORDER BY seq")]
            if action != "rank":
                raise ValueError("Unknown action")
            counts = {f: [0, 0] for f in FEATURES}
            votes = {}
            for row in db.execute("""SELECT paper,feature,vote FROM events WHERE seq IN
                    (SELECT max(seq) FROM events WHERE undone=0 GROUP BY paper,feature) AND vote IS NOT NULL"""):
                votes[row["paper"], row["feature"]] = row["vote"]
                counts[row["feature"]][row["vote"]] += 1
            seen = set()
            result = []
            for item in req["candidates"]:
                paper = key(item["id"])
                if paper in seen:
                    raise ValueError("Duplicate candidate ID: deduplicate before ranking")
                seen.add(paper)
                if type(item["tier"]) is not int:
                    raise ValueError("Integer tier required")
                feature = item.get("feature")
                if feature is not None and feature not in FEATURES:
                    raise ValueError("Unknown feature")
                reject, accept = counts.get(feature, (0, 0))
                # Leave this paper out of its own preference estimate.
                own = votes.get((paper, feature))
                accept -= int(own == 1)
                reject -= int(own == 0)
                result.append(dict(item, accept=accept, reject=reject,
                                   preference=(1 + accept) / (2 + accept + reject)))
            return sorted(result, key=lambda x: (x["tier"], -x["preference"]))
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(run(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))))
