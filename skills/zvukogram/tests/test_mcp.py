"""Проверка протокола без обращений к сайту и воспроизведения звука."""

import sys
from unittest import IsolatedAsyncioTestCase

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPTests(IsolatedAsyncioTestCase):
    async def test_stdio_protocol_and_schemas(self):
        config = StdioServerParameters(command=sys.executable, args=["-m", "zvukogram_ai.server"])
        async with stdio_client(config) as (read, write):
            async with ClientSession(read, write) as session:
                hello = await session.initialize()
                self.assertEqual(hello.serverInfo.name, "zvukogram")
                tools = (await session.list_tools()).tools
                self.assertTrue(all(tool.outputSchema for tool in tools))
                available = {tool.name: tool.inputSchema for tool in tools}
                self.assertEqual(set(available), {"search_sounds", "preview_sound", "show_player", "download_sound"})
                player = next(tool for tool in tools if tool.name == "show_player")
                self.assertEqual(player.meta["ui"]["resourceUri"], "ui://zvukogram/player-v1.html")
                self.assertEqual(available["show_player"]["properties"]["sound_ids"]["maxItems"], 8)
                resources = (await session.list_resources()).resources
                self.assertIn("ui://zvukogram/player-v1.html", {str(item.uri) for item in resources})
                resource = (await session.read_resource("ui://zvukogram/player-v1.html")).contents[0]
                self.assertEqual(resource.mimeType, "text/html;profile=mcp-app")
                self.assertIn("ui/initialize", resource.text)
                self.assertEqual(resource.meta["ui"]["csp"]["resourceDomains"],
                                 ["https://zvukogram.com", "https://www.zvukogram.com"])
                self.assertEqual(available["search_sounds"]["properties"]["limit"]["maximum"], 20)
                self.assertEqual(available["download_sound"]["properties"]["format"]["enum"],
                                 ["original", "mp3", "wav", "ogg"])
                out = await session.call_tool("preview_sound", {"sound_id": "../../etc/passwd"})
                self.assertTrue(out.isError)
                for ids in ([], ["../../etc/passwd"], ["1"] * 9):
                    with self.subTest(ids=ids):
                        out = await session.call_tool("show_player", {"sound_ids": ids})
                        self.assertTrue(out.isError)
