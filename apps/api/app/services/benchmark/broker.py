import asyncio
from typing import Dict, List

class BenchmarkBroker:
    def __init__(self):
        self.queues: Dict[str, List[asyncio.Queue]] = {}

    def register(self, run_id: str) -> asyncio.Queue:
        q = asyncio.Queue()
        self.queues.setdefault(run_id, []).append(q)
        return q

    def unregister(self, run_id: str, queue: asyncio.Queue):
        if run_id in self.queues:
            self.queues[run_id] = [q for q in self.queues[run_id] if q is not queue]
            if not self.queues[run_id]:
                self.queues.pop(run_id, None)

    async def publish(self, run_id: str, data: dict):
        if run_id in self.queues:
            for q in self.queues[run_id]:
                await q.put(data)

benchmark_broker = BenchmarkBroker()
