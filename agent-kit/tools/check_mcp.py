#!/usr/bin/env python3
"""Read-only protocol smoke check; run with Earshot's isolated MCP Python."""
import asyncio
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from configure_mcp import servers


async def check(name, spec):
    params = StdioServerParameters(command=spec['command'], args=spec['args'], env={**os.environ, **spec.get('env', {})})
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            listing = await session.list_tools()
            names = [tool.name for tool in listing.tools]
            if name == 'earshot':
                assert 'sounds' in names and 'doctor' in names
                response = await session.call_tool('sounds', {'search': 'whoosh'})
            else:
                assert set(names) == {'search_images', 'search_audio'}
                response = await session.call_tool('search_images', {'query': 'Himalayan mountain', 'limit': 1})
            wire = response.model_dump(by_alias=True)
            assert not wire.get('isError', wire.get('is_error', False)), wire
            text = '\n'.join(part.text for part in response.content if hasattr(part, 'text'))
            assert text.strip()
            if name == 'openverse':
                data = json.loads(text)
                assert data['results'] and data['results'][0]['foreign_landing_url'] and data['results'][0]['license_url']
            print(json.dumps({'server': name, 'tools': names, 'read_only_call_passed': True}), flush=True)


async def main():
    home = Path.home()
    for name, spec in servers(home, home / '.local/bin/earshot').items():
        await asyncio.wait_for(check(name, spec), timeout=90)


if __name__ == '__main__':
    asyncio.run(main())
