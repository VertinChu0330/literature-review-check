import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
import rerank
import feedback


class Ranking(unittest.TestCase):
    def setUp(self):
        self.docs = [dict(id=i, tier=1, eligible=True, title=t) for i, t in
                     zip("abc", ["source review", "source review", "source audit"])]

    def rank(self, **opts):
        return rerank.run(dict(query="source", candidates=self.docs, **opts))

    def test_eligibility(self):
        self.docs[1].pop("eligible")
        self.docs[2]["openalex_retracted"] = True
        self.assertEqual(self.rank()["held"], ["b", "c"])

    def test_tier(self):
        self.docs[2]["tier"] = 0
        self.assertEqual(self.rank()["items"][0]["id"], "c")

    def test_diversity(self):
        self.assertEqual(self.rank()["items"][1]["id"], "c")
        self.assertEqual(self.rank(**{"lambda": 1})["items"][1]["id"], "b")

    def test_vectors(self):
        v = dict(model="test", query=[1, 0], papers=dict(a=[0, 1], b=[0, 1], c=[1, 0]))
        self.assertEqual(self.rank(mode="vectors", vectors=v)["items"][0]["id"], "c")
        v["papers"]["a"] = [1]
        with self.assertRaises(ValueError):
            self.rank(mode="vectors", vectors=v)

    def test_chinese(self):
        self.docs[2]["title"] = "文献筛选"
        self.assertEqual(self.rank(concepts=[["文献筛选"]])["items"][0]["id"], "c")
        self.assertGreater(rerank.run(dict(query="文献筛选", candidates=self.docs))["items"][0]["bm25"], 0)

    def test_degraded(self):
        self.assertTrue(self.rank(mode="lsa")["warning"])
        with patch.dict("sys.modules", {"sentence_transformers": None}):
            self.assertEqual(self.rank(mode="local")["channels"], ["bm25"])

    def test_project(self):
        with TemporaryDirectory() as root:
            for project in ("A", "B"):
                feedback.run(dict(action="init", project=project), root)
            feedback.run(dict(action="save", project="A", papers=[dict(id="d", title="other")]), root)
            feedback.run(dict(action="feedback", project="A", id="d", feature="review", decision="accept"), root)
            self.docs[1]["feature"] = "review"
            for project, first in [("A", "b"), ("B", "a")]:
                result = rerank.run(dict(query="source", candidates=self.docs, learn=True, project=project), root)
                self.assertEqual(result["items"][0]["id"], first)

    def test_language_mismatch(self):
        result = rerank.run(dict(query="无匹配", candidates=self.docs))
        self.assertTrue(result["warning"])
        self.assertFalse(any(x["matched"] for x in result["items"]))
        self.assertEqual([x["id"] for x in result["items"]], list("abc"))

    def test_required(self):
        self.docs[0]["evidence"] = {"objective": {"status": "yes"}}
        self.docs[1]["evidence"] = {"objective": dict(status="no", location="abstract", reason="different endpoint")}
        self.docs[2]["evidence"] = {"objective": dict(status="yes", location="methods", reason="direct measure")}
        r = self.rank(required=["objective"])
        self.assertEqual(r["decisions"]["a"]["status"], "pending")
        self.assertEqual(r["decisions"]["b"]["status"], "excluded")
        self.assertEqual([x["id"] for x in r["items"]], ["c"])
        self.assertFalse(self.rank(required=["data"])["items"])

    def test_bilingual(self):
        r = rerank.run(dict(query="审计", translations=["audit"], candidates=self.docs))
        self.assertEqual(r["items"][0]["id"], "c")
        self.assertTrue(self.rank(concepts=[["view"]])["items"][0]["missing_concepts"])

    def test_duplicates(self):
        self.docs.append(self.docs[0])
        with self.assertRaises(ValueError):
            self.rank()


if __name__ == "__main__":
    unittest.main()
