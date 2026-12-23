from tempfile import TemporaryDirectory
from feedback import run

with TemporaryDirectory() as root:
    def call(action, project="A", **kw):
        return run(dict(action=action, project=project, **kw), root)

    c = [dict(id="x", tier=1), dict(id="y", tier=1, feature="field_data"),
         dict(id="z", tier=2, feature="field_data")]
    for project in ("A", "B"):
        call("init", project)
    call("save", papers=[dict(id="p", title="private")])
    assert call("library", "B") == []
    args = dict(id="p", feature="field_data")
    before = call("rank", candidates=c)
    for _ in range(2):
        call("feedback", decision="accept", **args)
    after = call("rank", candidates=c)
    assert [p["id"] for p in after] == ["y", "x", "z"]
    assert after[0]["preference"] == 2/3
    assert call("rank", "B", candidates=c) == before
    assert call("history", "B") == []
    assert call("blank", candidates=c) == c
    call("feedback", decision="reject", **args)
    assert call("rank", candidates=c)[1]["preference"] == 1/3
    call("undo", **args)
    assert call("rank", candidates=c) == after
    call("feedback", decision="clear", **args)
    assert call("rank", candidates=c) == before
    for _ in range(3):
        call("undo", **args)
    assert call("rank", candidates=c) == before
    print("PASS")
