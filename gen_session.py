import asyncio
from pyrogram import Client

async def gen():
    app = Client("gate_gen", api_id=36737289, api_hash="f77e795f2b689096597a6d7c58ba28c4", in_memory=True)
    await app.start()
    print("SESSION_STRING=" + await app.export_session_string())
    await app.stop()

asyncio.run(gen())
