"""Fix stuck threads — one-time script"""
import asyncio
import aiosqlite

async def fix():
    db = await aiosqlite.connect("agent_company.db")
    cursor = await db.execute(
        "UPDATE threads SET status='closed' WHERE status='discussing'"
    )
    await db.commit()
    print(f"Fixed {cursor.rowcount} stuck threads")
    await db.close()

asyncio.run(fix())
