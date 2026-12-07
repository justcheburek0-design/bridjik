"""Offline paired retrieval check using a consistent archive backup; no API calls."""
import asyncio
import importlib.util
import json
import shutil
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from infrastructure.search_archive import SearchArchive


async def main():
    backup = ROOT / 'backups/search-ram-20261201'
    target = backup / 'benchmark.sqlite3'
    shutil.copyfile(backup / 'search.sqlite3', target)
    spec = importlib.util.spec_from_file_location('old_archive', backup / 'search_archive.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    history = SimpleNamespace(config=SimpleNamespace(DATA_DIR=ROOT / 'data'))
    old = module.SearchArchive(target, history, None)
    await old.initialize()
    new = SearchArchive(target, history, None)
    queries = ['платёж за хостинг', 'перенос сервера', 'ECONNRESET', 'maxspeedvpn.site']
    chat = old.db.execute('SELECT chat FROM messages GROUP BY chat ORDER BY count(*) DESC LIMIT 1').fetchone()[0]
    results = []
    try:
        for query in queries:
            item = {'query': query}
            for name, archive in [('old', old), ('new', new)]:
                start = time.monotonic()
                r = await archive.search(chat, query)
                item[name] = {'seconds': round(time.monotonic()-start, 3), 'ids': [v['message_id'] for v in r['results']]}
                assert all(archive.db.execute('SELECT 1 FROM messages WHERE chat=? AND id=?', (chat, v['message_id'])).fetchone() for v in r['results'])
            results.append(item)
        print(json.dumps(results, ensure_ascii=False, indent=2))
        print('quick_check', new.db.execute('pragma quick_check').fetchone())
    finally:
        await new.close()
        new.db.close()
        old.db.close()


if __name__ == '__main__':
    asyncio.run(main())
