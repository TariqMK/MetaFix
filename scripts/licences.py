"""Write the licence notices for everything a build bundles: MetaFix, Python, Qt and each installed package."""
from importlib import metadata
from pathlib import Path
import re
import sys

NOTICE = re.compile(r'(licen[cs]e|copying|notice)', re.I)
# Installed beside the app's packages, but never part of a build.
NOT_BUNDLED = {'pip', 'wheel'}
QT = re.compile(r'(pyside6|shiboken6)', re.I)
FILE_NAME = 'THIRD-PARTY-LICENSES.txt'
RULE = '=' * 78


def section(title, *texts):
    return f'{RULE}\n{title}\n{RULE}\n\n' + '\n\n'.join(text.strip() for text in texts if text.strip()) + '\n\n'


def python_licence():
    for folder in (Path(sys.base_prefix), Path(sys.base_prefix) / f'lib/python3.{sys.version_info.minor}'):
        for name in ('LICENSE.txt', 'LICENSE'):
            if (folder / name).is_file():
                return (folder / name).read_text(encoding='utf-8', errors='replace')
    raise SystemExit(f'Python licence file not found under {sys.base_prefix}')


def package_section(dist):
    info = dist.metadata
    name = info['Name']
    licence = (info.get('License-Expression') or info.get('License') or '').strip()
    licence = licence.splitlines()[0] if licence else ''
    if not licence:
        licence = '; '.join(c.split(' :: ')[-1] for c in info.get_all('Classifier') or [] if c.startswith('License'))
    source = info.get('Home-page') or next((u.split(',', 1)[1].strip() for u in info.get_all('Project-URL') or []), '')
    summary = '\n'.join(filter(None, [f'Licence: {licence or "see the project"}', f'Source: {source}' if source else '']))
    texts = [Path(dist.locate_file(f)).read_text(encoding='utf-8', errors='replace')
             for f in dist.files or [] if '.dist-info' in str(f) and NOTICE.search(f.name)]
    if not texts:
        if QT.match(name):
            texts = ['Part of Qt for Python. See "Qt and Qt for Python" above.']
        else:
            print(f'No licence text in the package {name}; listing its licence name and source only')
    return section(f'{name} {dist.version}', summary, *texts)


def notices(root):
    root = Path(root)
    found = {d.metadata['Name'].lower(): d for d in metadata.distributions() if d.metadata['Name']}
    qt = next((d.version for n, d in found.items() if n == 'pyside6'), '')
    return ''.join([
        'MetaFix bundles the software listed here. Each part keeps its own licence.\n\n',
        section('MetaFix', 'Source: https://github.com/TariqMK/MetaFix', (root / 'LICENSE').read_text(encoding='utf-8')),
        section('Python ' + sys.version.split()[0], python_licence()),
        section(f'Qt and Qt for Python {qt}'.strip(),
                'Used under the GNU Lesser General Public License v3. The GNU General Public License v3 it refers to '
                'is printed in full under "MetaFix" above.\n'
                'Source: https://download.qt.io/official_releases/QtForPython/\n'
                'Qt WebEngine contains Chromium. Qt lists its third-party notices at '
                'https://doc.qt.io/qt-6/qtwebengine-licensing.html\n'
                'Notices for the other parts of Qt: https://doc.qt.io/qt-6/licenses-used-in-qt.html',
                (root / 'packaging/licences/LGPL-3.0.txt').read_text(encoding='utf-8')),
        *(package_section(found[name]) for name in sorted(found) if name not in NOT_BUNDLED),
    ])


if __name__ == '__main__':
    target = Path(sys.argv[1])
    target.write_text(notices(Path(__file__).resolve().parent.parent), encoding='utf-8')
    print(f'Wrote {target}')
