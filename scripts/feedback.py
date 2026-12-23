"""Local project feedback. Python 3.10+, standard library only."""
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
            if action == "init":
                db.executescript("""
                    CREATE TABLE papers(id TEXT PRIMARY KEY, title TEXT NOT NULL);
                    CREATE TABLE events(seq INTEGER PRIMARY KEY, paper TEXT, feature TEXT,
                        vote INTEGER, undone INTEGER DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP);
                """)
                return {"initialized": True}
            if action == "save":
                for p in req["papers"]:
                    db.execute("INSERT INTO papers VALUES(?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title",
                               (key(p["id"]), key(p["title"])))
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
            for row in db.execute("""SELECT feature,vote FROM events WHERE seq IN
                    (SELECT max(seq) FROM events WHERE undone=0 GROUP BY paper,feature) AND vote IS NOT NULL"""):
                counts[row["feature"]][row["vote"]] += 1
            result = []
            for item in req["candidates"]:
                key(item["id"])
                if type(item["tier"]) is not int:
                    raise ValueError("Integer tier required")
                feature = item.get("feature")
                reject, accept = counts[feature] if feature is not None else (0, 0)
                result.append(dict(item, accept=accept, reject=reject,
                                   preference=(1 + accept) / (2 + accept + reject)))
            return sorted(result, key=lambda x: (x["tier"], -x["preference"]))
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(run(json.loads(sys.stdin.buffer.read().decode("utf-8-sig")))))
