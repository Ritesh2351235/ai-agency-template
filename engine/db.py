"""
Prisma client singleton for the application.
Usage:
    from engine.db import prisma, connect_db, disconnect_db
"""

from prisma import Prisma

prisma = Prisma()


async def connect_db():
    """Connect Prisma client. Call once at app startup."""
    if not prisma.is_connected():
        await prisma.connect()
    # Ensure stats singleton row exists
    existing = await prisma.stats.find_unique(where={"id": 1})
    if not existing:
        from datetime import datetime
        await prisma.stats.create(
            data={
                "id": 1,
                "totalMessages": 0,
                "totalTokensUsed": 0,
                "totalInputTokens": 0,
                "totalOutputTokens": 0,
                "elevenlabsCharsUsed": 0,
                "totalResponseTimeMs": 0,
                "sessionStarted": datetime.utcnow().isoformat(),
            }
        )


async def disconnect_db():
    """Disconnect Prisma client. Call once at app shutdown."""
    if prisma.is_connected():
        await prisma.disconnect()
