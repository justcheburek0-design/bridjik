import asyncio
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from infrastructure.search_archive import SearchArchive
from infrastructure.search_embeddings import EmbeddingWorker
from infrastructure.search_ranking import rank


class SearchMemoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_lexical_fallback_exact_scope_updates_and_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'archive.sqlite3'
            archive = SearchArchive(path, SimpleNamespace(config=SimpleNamespace(DATA_DIR=Path(directory))), None)
            archive.ingest(7, [(1, 'A', False, 'Ошибка host.example.org:443 ECONNRESET'),
                               (2, 'B', False, 'другой текст')])
            archive.ingest(8, [(3, 'secret', False, 'host.example.org:443')])
            archive.model = SimpleNamespace(embed=AsyncMock(side_effect=RuntimeError('offline')))
            result = await archive.search(7, 'example.org:443')
            self.assertEqual([r['message_id'] for r in result['results']], [1])
            self.assertFalse(result['relevance_verified'])
            archive.ingest(7, [(1, 'A', False, 'новый текст')])
            self.assertEqual(rank(path, 7, 'ECONNRESET', None), [])
            self.assertEqual(rank(path, 7, 'новый', None)[0][1], 1)
            archive.db.execute('DELETE FROM messages WHERE chat=7 AND id=1')
            archive.db.commit()
            self.assertEqual(rank(path, 7, 'новый', None), [])
            for query in ('" OR *', "'", '   ', '): NOT', 'секрет'):
                self.assertEqual(rank(path, 7, query, None), [])
            archive.db.close()

    async def test_embedding_edit_race_and_small_batches(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'archive.sqlite3'
            archive = SearchArchive(path, SimpleNamespace(), None)
            archive.ingest(7, [(i, 'A', False, 'old') for i in range(1, 21)])

            async def embed(texts):
                self.assertLessEqual(len(texts), 8)
                archive.ingest(7, [(1, 'A', False, 'edited')])
                return [b'x' * 1536 for _ in texts]

            archive.model = SimpleNamespace(embed=embed)
            await archive.embed_pending()
            self.assertIsNone(archive.db.execute('SELECT vector FROM messages WHERE id=1').fetchone()[0])
            self.assertEqual(archive.db.execute('SELECT count(vector) FROM messages').fetchone()[0], 7)
            archive.db.close()

    async def test_real_worker_idle_restart_and_concurrency(self):
        worker = EmbeddingWorker(Path('/srv/services/bridjik/data/embedding-models'), idle_seconds=1)
        try:
            a, b = await asyncio.gather(worker.embed(['оплата сервера']), worker.embed(['платёж за хостинг']))
            self.assertEqual(len(a[0]), 1536)
            self.assertEqual(len(b[0]), 1536)
            process = worker.process
            await asyncio.wait_for(process.wait(), 10)
            self.assertEqual(process.returncode, 0)
            await worker.embed(['повторный запрос'])
            self.assertNotEqual(worker.process.pid, process.pid)
        finally:
            await worker.close()
        self.assertIsNone(worker.process)

    async def test_worker_timeout_kills_process(self):
        worker = EmbeddingWorker(Path('/srv/services/bridjik/data/embedding-models'))
        task = asyncio.create_task(worker.embed(['привет']))
        await asyncio.sleep(.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertIsNone(worker.process)

    async def test_fts_migration_preserves_existing_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'old.sqlite3'
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE messages(chat INTEGER,id INTEGER,author TEXT,text TEXT,vector BLOB,PRIMARY KEY(chat,id))')
            db.execute('INSERT INTO messages VALUES (7,1,?,?,?)', ('A', 'migrationmarker', b'preserved'))
            db.commit()
            db.close()
            archive = SearchArchive(path, SimpleNamespace(), None)
            self.assertEqual(rank(path, 7, 'migrationmarker', None)[0][1], 1)
            self.assertEqual(archive.db.execute('SELECT vector FROM messages').fetchone()[0], b'preserved')
            archive.db.execute("INSERT INTO message_fts(message_fts,rank) VALUES('integrity-check',1)")
            archive.db.close()
