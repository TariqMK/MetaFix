"""Check native build commands without running or installing PyInstaller."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts import build


class BuildPathsTest(unittest.TestCase):
    def test_build_command_and_self_test(self):
        for system, arch in [('Windows', 'AMD64'), ('Darwin', 'arm64'), ('Linux', 'x86_64')]:
            with self.subTest(system=system), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()
                (root / 'scripts').mkdir()
                (root / 'metafix/templates').mkdir(parents=True)
                (root / 'metafix/static').mkdir()
                (root / 'docs/assets').mkdir(parents=True)
                (root / 'packaging/licences').mkdir(parents=True)
                (root / 'LICENSE').write_text('GPL fixture')
                (root / 'packaging/licences/LGPL-3.0.txt').write_text('LGPL fixture')
                (root / 'docs/assets/icon.png').write_bytes(b'icon fixture')
                (root / 'docs/assets/icon.ico').write_bytes(b'ico fixture')
                (root / 'docs/assets/icon.icns').write_bytes(b'icns fixture')
                original_cwd = Path.cwd()
                try:
                    with patch.object(build, '__file__', str(root / 'scripts/build.py')), \
                         patch.object(sys, 'argv', ['build.py', '--version', '1.2.3']), \
                         patch.object(build.platform, 'system', return_value=system), \
                         patch.object(build.platform, 'machine', return_value=arch), \
                         patch.object(build.subprocess, 'run') as run, \
                         patch('builtins.print'), \
                         patch.object(build.shutil, 'make_archive'):
                        run.return_value.returncode = 0
                        run.return_value.stdout = 'MetaFix v1.2.3\n'
                        run.return_value.stderr = ''
                        build.main()
                        calls = [c.args[0] for c in run.call_args_list]
                        command = calls[0]
                        self.assertNotIn('--specpath', command)
                        self_test = next(c for c in run.call_args_list if '--self-test' in c.args[0])
                        self.assertIn('--expect-version', self_test.args[0])
                        self.assertEqual(self_test.kwargs['timeout'], 120)
                        self.assertEqual(self_test.kwargs['env']['QT_QPA_PLATFORM'], 'offscreen')
                        stamped = [c for c in calls if c[0] == 'plutil']
                        if system == 'Darwin':
                            self.assertEqual([c[2:5] for c in stamped],
                                             [['CFBundleShortVersionString', '-string', '1.2.3'],
                                              ['CFBundleVersion', '-string', '1.2.3']])
                            self.assertIn(['codesign', '--force', '--sign', '-',
                                           str(root / 'dist/MetaFix.app')], calls)
                        else:
                            self.assertEqual(stamped, [])
                        sources = []
                        for i, value in enumerate(command):
                            if value == '--add-data':
                                source, destination = command[i + 1].rsplit(':', 1)
                                # Relative to the repo root, where PyInstaller runs.
                                self.assertFalse(Path(source).is_absolute())
                                self.assertTrue((root / source).exists())
                                sources.append(destination)
                        self.assertEqual(sources, ['metafix/templates', 'metafix/static', 'metafix', 'metafix', 'metafix/assets'])
                        if system in ('Windows', 'Darwin'):
                            extension = 'ico' if system == 'Windows' else 'icns'
                            self.assertEqual(command[command.index('--icon') + 1],
                                             f'docs/assets/icon.{extension}')
                        else:
                            self.assertNotIn('--icon', command)
                        self.assertEqual((root / 'metafix/_version.txt').read_text().strip(), '1.2.3')
                        text = (root / 'metafix/THIRD-PARTY-LICENSES.txt').read_text(encoding='utf-8')
                        for part in ('GPL fixture', 'LGPL fixture', 'truststore ', 'PYTHON SOFTWARE FOUNDATION'):
                            self.assertIn(part, text)
                        if system == 'Darwin':
                            self.assertEqual(command[command.index('--target-architecture') + 1], 'arm64')
                finally:
                    os.chdir(original_cwd)


if __name__ == '__main__':
    unittest.main()
