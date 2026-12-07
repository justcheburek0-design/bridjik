"""Local embedding process. No inference libraries are imported by the bot."""
import asyncio
import base64
import json
import os
import select
import sys

MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
BATCH_SIZE = 8
IDLE_SECONDS = 45


class EmbeddingWorker:
    def __init__(self, cache_dir, idle_seconds=IDLE_SECONDS):
        self.cache_dir = cache_dir
        self.idle_seconds = idle_seconds
        self.process = None
        self.lock = asyncio.Lock()

    async def _stop(self):
        process, self.process = self.process, None
        if process is not None:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.wait()

    async def close(self):
        async with self.lock:
            await self._stop()

    async def embed(self, texts):
        if not 0 < len(texts) <= BATCH_SIZE:
            raise ValueError('invalid embedding batch size')
        async with self.lock:
            # The worker may exit just as a new request arrives after idle.
            for attempt in range(2):
                if self.process is None or self.process.returncode is not None:
                    self.process = await asyncio.create_subprocess_exec(
                        sys.executable, '-u', __file__, str(self.cache_dir), str(self.idle_seconds),
                        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                        env={**os.environ, 'HF_HUB_OFFLINE': '1', 'TOKENIZERS_PARALLELISM': 'false'},
                    )
                process = self.process

                async def exchange():
                    process.stdin.write(json.dumps(texts, ensure_ascii=False).encode() + b'\n')
                    await process.stdin.drain()
                    reply = await process.stdout.readline()
                    if not reply:
                        raise EOFError('embedding worker exited')
                    return reply

                try:
                    reply = json.loads(await asyncio.wait_for(exchange(), 45))
                    if 'error' in reply:
                        raise RuntimeError(f"embedding failed: {reply['error']}")
                    vectors = [base64.b64decode(v, validate=True) for v in reply['vectors']]
                    if len(vectors) != len(texts) or any(len(v) != 384 * 4 for v in vectors):
                        raise ValueError('invalid embedding response')
                    return vectors
                except (BrokenPipeError, ConnectionResetError, EOFError):
                    await self._stop()
                    if attempt:
                        raise
                except (Exception, asyncio.CancelledError):
                    await self._stop()
                    raise


def serve(cache_dir, idle_seconds):
    import numpy as np
    from fastembed import TextEmbedding

    model = TextEmbedding(model_name=MODEL, cache_dir=cache_dir, threads=2, local_files_only=True)
    requests = 0
    while requests < 16 and select.select([sys.stdin], [], [], idle_seconds)[0]:
        raw = sys.stdin.buffer.readline()
        if not raw:
            return
        try:
            texts = json.loads(raw)
            if not isinstance(texts, list) or not 0 < len(texts) <= BATCH_SIZE:
                raise ValueError('invalid embedding batch')
            vectors = [base64.b64encode(np.asarray(v, dtype='<f4').tobytes()).decode('ascii')
                       for v in model.embed(texts, batch_size=BATCH_SIZE)]
            print(json.dumps({'vectors': vectors}))
            requests += 1
        except Exception as exc:
            print(json.dumps({'error': type(exc).__name__}))


if __name__ == '__main__':
    serve(sys.argv[1], float(sys.argv[2]))
