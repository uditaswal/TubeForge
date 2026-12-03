import importlib.util
from pathlib import Path
import tempfile
import tomllib
import unittest

spec = importlib.util.spec_from_file_location('configure', Path(__file__).resolve().parents[1] / 'tools/configure_mcp.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Config(unittest.TestCase):
    def test_preserves_existing_configuration_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'config.toml'
            path.write_text('# keep this comment\nmodel="operator-model"\n[mcp_servers.existing]\ncommand="existing-tool"\n')
            expected = {'earshot': {'command': '/tools/earshot', 'args': ['mcp'], 'env': {'EARSHOT_THREADS': '1'}}}
            module.add_codex(path, expected)
            first = path.read_text()
            module.add_codex(path, expected)
            self.assertEqual(first, path.read_text())
            self.assertIn('# keep this comment', first)
            data = tomllib.loads(first)
            self.assertEqual(data['model'], 'operator-model')
            self.assertEqual(data['mcp_servers']['existing']['command'], 'existing-tool')
            self.assertEqual(data['mcp_servers']['earshot'], expected['earshot'])

    def test_conflicting_server_is_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'config.toml'
            original = '[mcp_servers.earshot]\ncommand="operator-version"\n'
            path.write_text(original)
            with self.assertRaises(ValueError):
                module.add_codex(path, {'earshot': {'command': 'new', 'args': []}})
            self.assertEqual(path.read_text(), original)


if __name__ == '__main__':
    unittest.main()
