import unittest

from core.notebook import Model, blank


class CellIDs(unittest.TestCase):
    def test_legacy_with_ids(self):
        first = dict(blank("markdown"), id="2eaedf39", metadata={"_cell_guid": "abc"})
        model = Model(dict(nbformat=4, nbformat_minor=1, cells=[first, blank(), blank("raw")]))
        book = model.export()
        self.assertEqual(book["nbformat_minor"], 5)
        self.assertEqual(book["cells"][0]["id"], "2eaedf39")
        self.assertEqual(book["cells"][0]["metadata"], {"_cell_guid": "abc"})
        ids = [cell["id"] for cell in book["cells"]]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(ids, [cell["id"] for cell in model.export()["cells"]])

    def test_legacy_without_ids(self):
        book = Model(dict(nbformat=4, nbformat_minor=1, cells=[blank()])).export()
        self.assertEqual(book["nbformat_minor"], 1)
        self.assertNotIn("id", book["cells"][0])

    def test_modern(self):
        book = Model(dict(nbformat=4, nbformat_minor=5, cells=[blank()])).export()
        self.assertTrue(book["cells"][0]["id"])
