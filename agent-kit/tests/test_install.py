"""Exercise portable installation invariants with tiny isolated skill trees."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('kit_install', Path(__file__).resolve().parents[1] / 'tools/install.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Installation(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'repo'
        self.home = Path(self.temporary.name) / 'home'
        kit = self.root / 'agent-kit'
        (kit / 'manifests').mkdir(parents=True)
        entries = []
        for name, kind in (('cast', 'skill'), ('_jutsu', 'resource')):
            folder = kit / 'skills' / name
            folder.mkdir(parents=True)
            filename = 'SKILL.md' if kind == 'skill' else 'shared.md'
            (folder / filename).write_text('portable source')
            info = {'path': f'agent-kit/skills/{name}', 'files': [{'path': filename, 'sha256': module.sha(folder / filename)}]}
            manifest = kit / 'manifests' / (name + '.json')
            manifest.write_text(json.dumps(info))
            entries.append({'name': name, 'kind': kind, 'scope': 'shared', 'manifest': f'manifests/{name}.json', 'manifest_sha256': module.sha(manifest)})
        (kit / 'catalog.json').write_text(json.dumps({'entries': entries}))

    def test_claude_codex_and_future_agent_share_one_snapshot_with_sibling_resources(self):
        future = self.home / '.future-agent/skills'
        module.install(self.root, self.home, ['codex', 'claude'], [future])
        roots = [self.home / '.codex/skills', self.home / '.claude/skills', future]
        targets = [(root / 'cast').resolve() for root in roots]
        self.assertEqual(len(set(targets)), 1)
        for root in roots:
            self.assertEqual((root / '_jutsu/shared.md').read_text(), 'portable source')
        before = [(root / 'cast').lstat().st_mtime_ns for root in roots]
        module.install(self.root, self.home, ['codex', 'claude'], [future])
        self.assertEqual(before, [(root / 'cast').lstat().st_mtime_ns for root in roots])

    def test_preserves_user_skill_and_deduplicates_existing_claude_root_symlink(self):
        target = self.home / '.codex/skills/cast'
        target.mkdir(parents=True)
        (target / 'SKILL.md').write_text('operator version')
        (self.home / '.claude').mkdir()
        (self.home / '.claude/skills').symlink_to(target.parent)
        result = module.install(self.root, self.home, ['claude', 'codex'])
        self.assertEqual((target / 'SKILL.md').read_text(), 'operator version')
        self.assertEqual(sum(row['skill'] == 'cast' for row in result), 1)

    def test_rejects_changed_source_before_installing_any_skill(self):
        (self.root / 'agent-kit/skills/cast/SKILL.md').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'resource changed'):
            module.install(self.root, self.home, ['codex'])
        self.assertFalse((self.home / '.codex').exists())

    def test_upgrades_only_its_own_link_and_retains_the_previous_snapshot(self):
        module.install(self.root, self.home, ['codex'])
        link = self.home / '.codex/skills/cast'
        old = link.resolve()
        source = self.root / 'agent-kit/skills/cast/SKILL.md'
        source.write_text('new reviewed source')
        manifest = self.root / 'agent-kit/manifests/cast.json'
        data = json.loads(manifest.read_text())
        data['files'][0]['sha256'] = module.sha(source)
        manifest.write_text(json.dumps(data))
        catalog = self.root / 'agent-kit/catalog.json'
        data = json.loads(catalog.read_text())
        data['entries'][0]['manifest_sha256'] = module.sha(manifest)
        catalog.write_text(json.dumps(data))
        module.install(self.root, self.home, ['codex'])
        self.assertNotEqual(link.resolve(), old)
        self.assertEqual((old / 'SKILL.md').read_text(), 'portable source')
        self.assertEqual((link / 'SKILL.md').read_text(), 'new reviewed source')

    def test_rejects_changed_installed_snapshot(self):
        module.install(self.root, self.home, ['codex'])
        (self.home / '.codex/skills/cast/SKILL.md').write_text('changed cache')
        with self.assertRaisesRegex(ValueError, 'snapshot changed'):
            module.install(self.root, self.home, ['codex'])

    def test_rejects_manifest_path_escape(self):
        with self.assertRaises(ValueError):
            module.inside(self.root, '../outside')


if __name__ == '__main__':
    unittest.main()
