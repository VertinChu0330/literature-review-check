from tempfile import TemporaryDirectory
import catalog
import feedback

d = "10.1234/abc"
raw = {"id": "W1", "doi": "https://doi.org/10.1234/ABC", "title": "Test",
       "abstract_inverted_index": {"two": [1], "one": [0]}, "publication_year": 2025}
items = catalog.query(dict(action="search", query="test"),
                      lambda url: {"meta": {"count": 1}, "results": [raw]})["items"]
assert items[0]["id"] == d and items[0]["abstract"] == "one two"
z = catalog.query(dict(action="zotero", collection="ABCDEFGH"), lambda url: {"items": items})
assert z[0]["id"] == d
assert not catalog.query(dict(action="verify", doi=d, title="Other"),
                         lambda url: {"message": {"DOI": d, "title": ["Test"]}})["title_match"]
with TemporaryDirectory() as root:
    def run(action, project="A", **kw):
        return feedback.run(dict(action=action, project=project, **kw), root)
    run("init")
    run("init", "B")
    run("save", papers=z)
    run("save", papers=z)
    out = run("export_csl")
    assert len(out) == 1 and out[0]["abstract"] == "one two"
    assert catalog.query(dict(action="import_csl", items=out))[0]["id"] == d
    assert run("export_csl", "B") == []
def crossref(url):
    assert "type%3Ajournal-article" in url and "offset=2" in url
    return {"message": {"total-results": 4, "items": [
        {"DOI": d, "title": ["Test"]}, {"DOI": d}]}}
page = catalog.query(dict(action="crossref_search", query="test", limit=2,
                          start=2, journals_only=True), crossref)
assert page["items"][0]["id"] == d and page["skipped"] == 1
print("PASS")
