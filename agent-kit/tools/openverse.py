#!/usr/bin/env python3
"""Read-only Openverse search, shared by the CLI and MCP adapter."""
import argparse
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def search(kind: str, query: str, limit: int = 5, license_type: str = '') -> dict:
    if kind not in {'images', 'audio'} or not query.strip() or not 1 <= limit <= 20:
        raise ValueError('Choose images/audio, a nonempty query and 1–20 results')
    params = {'q': query, 'page_size': limit}
    if license_type:
        params['license_type'] = license_type
    request = Request('https://api.openverse.org/v1/' + kind + '/?' + urlencode(params),
                      headers={'User-Agent': 'TubeForge-shared-agent-kit/1.0', 'Accept': 'application/json'})
    with urlopen(request, timeout=30) as response:
        data = json.load(response)
    keys = ('id', 'title', 'url', 'thumbnail', 'foreign_landing_url', 'creator', 'creator_url',
            'license', 'license_version', 'license_url', 'attribution', 'source', 'duration', 'width', 'height')
    return {'query': query, 'media_type': kind, 'results': [{key: item.get(key) for key in keys if key in item}
                                                        for item in data.get('results', [])],
            'note': 'Candidate metadata only; inspect source and licence before reuse. No publication approval.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    cli = commands.add_parser('search')
    cli.add_argument('kind', choices=('images', 'audio'))
    cli.add_argument('query')
    cli.add_argument('--limit', type=int, default=5)
    cli.add_argument('--license-type', default='')
    commands.add_parser('mcp')
    args = parser.parse_args()
    if args.command == 'search':
        print(json.dumps(search(args.kind, args.query, args.limit, args.license_type), ensure_ascii=False, indent=2))
        return
    from mcp.server.mcpserver import MCPServer
    server = MCPServer('Openverse media search')

    @server.tool()
    def search_images(query: str, limit: int = 5, license_type: str = '') -> dict:
        """Find image candidates with source, creator, licence and attribution."""
        return search('images', query, limit, license_type)

    @server.tool()
    def search_audio(query: str, limit: int = 5, license_type: str = '') -> dict:
        """Find audio candidates with source, creator, licence and attribution."""
        return search('audio', query, limit, license_type)

    server.run(transport='stdio')


if __name__ == '__main__':
    main()
