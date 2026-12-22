"""The only link with Claude Code: a small MCP server that Claude Code starts itself.

To connect another assistant, replace this file. It only needs the /bridge/* addresses.
"""
import asyncio
import contextlib
import json
import uuid

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver import Context

from .config import LONG_POLL_S, RUNTIME, read_json

BRIDGE = uuid.uuid4().hex
HEARTBEAT_S = 2


async def call(client, path, **data):
    """Send to the running Studio. The address is read each time: the Studio may have restarted."""
    runtime = read_json(RUNTIME)
    if not runtime:
        raise ConnectionError("Studio is not running")
    response = await client.post(f"http://127.0.0.1:{runtime['port']}/bridge/{path}",
                                 json={"bridge": BRIDGE, **data},
                                 headers={"X-Studio-Token": runtime["token"]}, timeout=LONG_POLL_S + 10)
    if response.status_code == 403:
        raise ConnectionError("Studio restarted")
    response.raise_for_status()
    return response.json()


async def heartbeat(client):
    path = "heartbeat?take=1"       # the newest Claude takes the place of an older one
    while True:
        try:
            await call(client, path)
            path = "heartbeat"
        except (ConnectionError, httpx2.HTTPError):
            pass
        await asyncio.sleep(HEARTBEAT_S)


@contextlib.asynccontextmanager
async def lifespan(server):
    async with httpx2.AsyncClient(trust_env=False) as client:
        task = asyncio.create_task(heartbeat(client))
        server.http = client
        try:
            yield {}
        finally:
            task.cancel()


mcp = MCPServer("studio", lifespan=lifespan, log_level="WARNING")


async def wait(ctx):
    turns = 0
    while True:
        turns += 1
        await ctx.report_progress(turns)     # tells Claude Code that the call is alive
        try:
            result = await call(mcp.http, "next")
        except (ConnectionError, httpx2.HTTPError):
            await asyncio.sleep(1)           # Studio closed or restarting: keep trying
            continue
        if result["action"] == "request":
            return json.dumps(result["request"], ensure_ascii=False)
        if result["action"] == "stop":
            return json.dumps({"action": "stop", "reason": "Another Claude session is now connected."})


@mcp.tool()
async def wait_for_request(ctx: Context) -> str:
    """Wait for the next request typed by the user in the Studio. Blocks until there is one."""
    return await wait(ctx)


@mcp.tool()
async def reply_and_wait(request_id: int, text: str, ctx: Context) -> str:
    """Show an answer to the user in the Studio, then wait for the next request."""
    while True:
        try:
            await call(mcp.http, "answer", id=request_id, text=text)
            break
        except (ConnectionError, httpx2.HTTPError):
            await asyncio.sleep(1)
    return await wait(ctx)


if __name__ == "__main__":
    mcp.run()
