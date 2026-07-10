import time
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

async def measure():
    # Simple query check on legacy orchestrator
    from app.agents.orchestrator import AgentOrchestrator
    orchestrator = AgentOrchestrator()
    queries = [
        "Chiến dịch Hồ Chí Minh diễn ra năm nào?",
        "So sánh chiến thuật của nhà Trần và nhà Huệ trong chống giặc ngoại xâm?"
    ]
    engine = create_async_engine("postgresql+asyncpg://postgres:postgres@localhost/historiai")
    Session = async_sessionmaker(engine, expire_on_commit=False)
    
    async with Session() as session:
        for q in queries:
            start = time.perf_counter()
            try:
                res = await orchestrator.answer(q, session)
                dur = time.perf_counter() - start
                print(f"Query: {q} | Time: {dur:.2f}s | Mode: {getattr(res, 'mode', 'N/A')}")
            except Exception as e:
                print(f"Error on {q}: {e}")

if __name__ == "__main__":
    asyncio.run(measure())
