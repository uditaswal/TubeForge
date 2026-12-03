"""The bundled skills must not carry redistribution-forbidding terms, and the generated notices must be current."""
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('kit_licences', Path(__file__).resolve().parents[1] / 'tools/licences.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Licences(unittest.TestCase):
    def test_no_bundled_skill_forbids_redistribution(self):
        _, data = module.render()
        self.assertEqual([name for name, _, status, _ in data if status == 'RESTRICTED'], [])

    def test_anthropic_restricted_skills_are_not_tracked(self):
        for name in ('computer-use', 'chrome-browser', 'built-in-browser'):
            self.assertFalse((module.KIT / 'skills' / name).exists(), name)

    def test_no_unverified_or_declared_only_skill_is_tracked(self):
        _, data = module.render()
        self.assertEqual([n for n, _, status, _ in data if status in ('UNVERIFIED', 'declared')], [])

    def test_notices_are_current(self):
        text, _ = module.render()
        self.assertEqual(module.OUTPUT.read_text(), text)

    def test_restriction_pattern_matches_the_anthropic_text(self):
        sample = 'LICENSE: Use of these materials ...\n\nADDITIONAL RESTRICTIONS: Notwithstanding ...\n- Distribute, sublicense'
        self.assertTrue(module.RESTRICTED.search(sample))


if __name__ == '__main__':
    unittest.main()
