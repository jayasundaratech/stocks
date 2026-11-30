"""Offline tests: RAG retrieval remains safe when OpenAI embeddings are unavailable."""
import importlib.util
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

path = pathlib.Path(__file__).with_name("rag.py")
spec = importlib.util.spec_from_file_location("paper_rag", path)
rag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rag)


class RagTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = pathlib.Path(self.dir.name) / "memory.json"

    def test_deduplication_and_persistence_without_key(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            m = rag.Memory(self.file)
            added = m.add([{"kind": "news", "text": "gold inflation and Fed rates"}])
            self.assertEqual(added, 1)
            self.assertEqual(m.add([{"kind": "news", "text": "gold inflation and Fed rates"}]), 0)
            retrieved = m.retrieve("Analyst")
            self.assertEqual(len(retrieved), 1)
            self.assertNotIn("vector", retrieved[0])
            m.save()
            restored = rag.Memory(self.file)
            self.assertEqual(len(restored.data["documents"]), 1)

    def test_ingestion_chunk_and_count_caps(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            m = rag.Memory(self.file)
            count = m.add([{"kind": "event", "text": ("trade risk trend " + str(i)) * 50}
                           for i in range(10)])
            self.assertEqual(count, rag.MAX_NEW_DOCS_PER_CYCLE)
            self.assertTrue(all(len(doc["text"]) <= rag.MAX_DOC_LENGTH
                                for doc in m.data["documents"]))

    def test_embedding_cache_and_budget(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            m = rag.Memory(self.file)
            self.assertIsNone(m._embed(["hello"]))
            self.assertEqual(m.data["embed_batches_today"], 0)
            m.data["query_vectors"]["Analyst"] = [0.1] * rag.EMBEDDING_DIMS
            m.add([{"kind": "news", "text": "gold Fed inflation"}])
            m.retrieve("Analyst")
            self.assertEqual(m.data["query_vectors"]["Analyst"], [0.1] * rag.EMBEDDING_DIMS)

    def test_news_ttl_cache(self):
        m = rag.Memory(self.file)
        calls = []
        def loader():
            calls.append(1)
            return [{"title": "Gold update"}]
        first, status = m.cached_news(loader)
        second, status2 = m.cached_news(loader)
        self.assertEqual(len(calls), 1)
        self.assertEqual(status, "fresh")
        self.assertEqual(status2, "cached")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
