"""Log file and help action tests. They use temporary files and never open a browser or file manager."""
import logging
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from metafix import app_log, create_app, support

ROOT = Path(__file__).resolve().parent.parent


def session(path, body='', close=True):
    """Run a real logging session in its own process, because the hooks are global."""
    code = f'''
import sys, threading, logging
sys.path.insert(0, {str(ROOT)!r})
from metafix import app_log
app_log.start('1.2.3', {str(path)!r})
{textwrap.dedent(body)}
{'app_log.end()' if close else 'import os; app_log.flush(); os._exit(1)'}
'''
    subprocess.run([sys.executable, '-c', code], capture_output=True, timeout=60)
    return Path(path).read_text(encoding='utf-8')


class LogFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'data' / 'MetaFix.log'

    def test_header_and_clean_end(self):
        text = session(self.path)
        self.assertIn('MetaFix v1.2.3 (release build, run from source)', text)
        self.assertIn(app_log.os_name(), text)
        self.assertRegex(text.splitlines()[0], r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} [+-]\d\d:\d\d INFO    \[app\] ')
        self.assertTrue(text.rstrip().endswith('Session ended'))
        self.assertNotIn('did not close normally', session(self.path))

    def test_unclosed_session_is_reported(self):
        session(self.path, close=False)
        self.assertIn('did not close normally', session(self.path))

    def test_errors_on_main_and_background_threads_are_logged(self):
        text = session(self.path, '''
            def fail(): raise RuntimeError('background failure')
            t = threading.Thread(target=fail); t.start(); t.join()
            raise RuntimeError('main failure')
        ''')
        self.assertEqual(text.count('Traceback (most recent call last)'), 2)
        self.assertIn('RuntimeError: background failure', text)
        self.assertIn('RuntimeError: main failure', text)

    def test_home_folder_is_hidden_in_messages_and_tracebacks(self):
        home = str(Path.home())
        text = session(self.path, f'''
            logging.info('Loaded %s', {home + '/photos/a.jpg'!r})
            raise RuntimeError({home!r})
        ''')
        self.assertIn('Loaded ~/photos/a.jpg', text)
        self.assertNotIn(home, text)

    def test_windows_home_matches_any_slash_and_case(self):
        pattern = app_log.home_pattern(r'C:\Users\Sam', windows=True)
        for path in (r'C:\Users\Sam\a.jpg', 'c:/users/sam/a.jpg', r'C:\\Users\\Sam\\a.jpg'):
            self.assertTrue(pattern.sub('~', path).startswith('~'), path)
        self.assertEqual(pattern.sub('~', r'C:\Users\Samantha\a.jpg'), r'C:\Users\Samantha\a.jpg')

    def test_trim_keeps_the_newest_whole_lines_and_keeps_working(self):
        self.path.parent.mkdir()
        handler = app_log.TrimmedFileHandler(self.path, max_bytes=2000, keep_bytes=1000)
        self.addCleanup(handler.close)
        for number in range(500):
            handler.emit(logging.LogRecord('t', 20, '', 0, 'line %03d', (number,), None))
        lines = self.path.read_text(encoding='utf-8').splitlines()
        self.assertEqual(lines[0], '--- older entries removed ---')
        self.assertTrue(all(len(line) == 8 for line in lines[1:]))
        self.assertEqual(lines[-1], 'line 499')
        self.assertLessEqual(self.path.stat().st_size, 2000)

    def test_unwritable_location_does_not_stop_the_app(self):
        self.path.parent.write_text('a file where the folder should be')
        self.assertFalse(app_log.start('1.2.3', self.path))


class HelpTests(unittest.TestCase):
    def test_show_command_per_platform(self):
        self.assertEqual(support.show_command('/a/M.log', 'darwin'), ['open', '-R', '/a/M.log'])
        self.assertEqual(support.show_command(r'C:\a b\M.log', 'win32'), r'explorer /select,"C:\a b\M.log"')
        self.assertEqual(support.show_command('/a/M.log', 'linux'), ['xdg-open', str(Path('/a'))])

    def test_view_logs_reports_failure_with_the_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'MetaFix.log'
            self.assertFalse(support.show_log(path)['ok'])
            path.write_text('x')
            with patch.object(support.subprocess, 'Popen', side_effect=FileNotFoundError):
                result = support.show_log(path)
        self.assertFalse(result['ok'])
        self.assertEqual(result['path'], str(path))

    def test_report_url_encodes_only_version_and_system(self):
        url = support.report_url('0.0.0+dev', 'macOS 26.1')
        self.assertNotIn(' ', url)
        self.assertEqual(parse_qs(urlparse(url).query),
                         {'template': ['bug.yml'], 'version': ['0.0.0+dev'], 'os': ['macOS 26.1']})

    def test_help_routes_do_not_wait_for_file_work(self):
        from metafix.session import session_lock
        client = create_app().test_client()
        with session_lock, patch.object(support.webbrowser, 'open', return_value=True) as opened:
            self.assertTrue(client.post('/api/help/report', json={}).get_json()['ok'])
            self.assertTrue(client.get('/api/help/licences').get_json()['text'])
        opened.assert_called_once()

    def test_refused_requests_are_logged(self):
        with self.assertLogs('metafix.routes', 'WARNING') as logs:
            create_app().test_client().post('/api/preview', json={'mode': 'nonsense'})
        self.assertIn('Unknown edit mode', logs.output[0])


if __name__ == '__main__':
    unittest.main()
