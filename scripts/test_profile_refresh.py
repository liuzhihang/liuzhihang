"""Offline regression checks for the core/arcade publication boundary."""
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CORE = ['README.md'] + [
    f'assets/profile-{kind}-{theme}.svg'
    for kind in ('metrics', 'skyline') for theme in ('light', 'dark')
]
ARCADE = [
    f'assets/profile-arcade{kind}-{theme}.svg'
    for kind in ('', '-still') for theme in ('light', 'dark')
]


class ProfileRefreshTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.repo = self.tmp / 'profile'
        self.repo.mkdir()
        (self.repo / 'assets').mkdir()
        (self.repo / 'scripts').mkdir()
        for name in CORE + ARCADE + [
            'scripts/refresh_profile.py', 'scripts/publish_profile.sh', 'scripts/refresh_arcade.sh'
        ]:
            shutil.copyfile(ROOT / name, self.repo / name)
        self.before = {name: (self.repo / name).read_bytes() for name in ARCADE}
        self.fixtures = self.tmp / 'upstream'
        self.fixtures.mkdir()
        for theme in ('light', 'dark'):
            raw = (self.repo / f'assets/profile-arcade-{theme}.svg').read_text()
            (self.fixtures / f'{theme}.svg').write_text(
                raw.replace('</svg>', f'<!-- new {theme} map --></svg>')
            )
        fakebin = self.tmp / 'bin'
        fakebin.mkdir()
        npm = fakebin / 'npm'
        npm.write_text('#!/bin/bash\n[[ "${FAIL_NPM:-}" != yes ]]\n')
        npm.chmod(0o755)
        cli = self.repo / 'scripts/node_modules/.bin/pacman-contribution-graph'
        cli.parent.mkdir(parents=True)
        cli.write_text('''#!/bin/bash
set -e
while [[ $# -gt 0 ]]; do
  case "$1" in
    --gameTheme) theme=$2; shift 2 ;;
    --output) out=$2; shift 2 ;;
    *) shift ;;
  esac
done
if [[ "$theme" == github-dark ]]; then
  [[ "${FAIL_DARK:-}" != yes ]] || exit 1
  cp "$ARCADE_FIXTURES/dark.svg" "$out"
else
  cp "$ARCADE_FIXTURES/light.svg" "$out"
fi
''')
        cli.chmod(0o755)
        self.env = {
            **os.environ, 'PATH': f'{fakebin}:{os.environ["PATH"]}',
            'ARCADE_FIXTURES': str(self.fixtures), 'GH_TOKEN': 'fake-test-token',
            'GITHUB_REF': 'refs/heads/master',
        }

    def run_cmd(self, *args, check=True, env=None):
        return subprocess.run(args, cwd=self.repo, env={**self.env, **(env or {})},
                              check=check, capture_output=True, text=True)

    def git(self, *args):
        return self.run_cmd('git', *args).stdout

    def init_remote(self):
        self.git('init', '-b', 'master')
        self.git('config', 'user.name', 'Profile Test')
        self.git('config', 'user.email', 'profile@example.invalid')
        self.git('add', '--', *CORE, *ARCADE)
        self.git('commit', '-m', 'Baseline')
        remote = self.tmp / 'remote.git'
        self.git('init', '--bare', str(remote))
        self.git('remote', 'add', 'origin', str(remote))
        self.git('push', 'origin', 'HEAD:refs/heads/master')

    def refresh_core(self):
        feed = self.tmp / 'feed.xml'
        feed.write_text('''<rss><channel>
<item><title>Video</title><link>https://liuzhihang.com/videos/agent-notes/</link><pubDate>Sun, 27 Dec 2026 12:52:00 GMT</pubDate></item>
<item><title>Agent Notes：把 IDEA 批注贴给 AI</title><link>https://liuzhihang.com/posts/agent-notes-photos/</link><pubDate>Sun, 27 Dec 2026 03:00:00 GMT</pubDate></item>
<item><title>Agent Notes：送给每个还在用 IDEA 的同学</title><link>https://liuzhihang.com/posts/agent-notes/</link><pubDate>Sat, 26 Dec 2026 16:00:00 GMT</pubDate></item>
<item><title>Older article</title><link>https://liuzhihang.com/posts/codex-provider-switch/</link><pubDate>Wed, 16 Dec 2026 00:00:00 GMT</pubDate></item>
</channel></rss>''')
        calendar = self.tmp / 'calendar.html'
        calendar.write_text(''.join(
            f'<td class="ContributionCalendar-day" data-date="{date(2025,12,29)+timedelta(days=i)}" data-level="{i%5}"></td>'
            for i in range(365)
        ))
        user, repos, jb = (self.tmp / name for name in ('user.json', 'repos.json', 'jb.json'))
        user.write_text('{"followers": 5, "public_repos": 2}')
        repos.write_text('[{"name":"sample","stargazers_count":3}]')
        jb.write_text('{"downloads":100}')
        self.run_cmd('python3', 'scripts/refresh_profile.py', '--feed', str(feed), '--calendar', str(calendar),
                     '--user', str(user), '--repos', str(repos), '--jb-docview', str(jb), '--jb-toolkit', str(jb))

    def assert_arcade_unchanged(self):
        self.assertEqual({name: (self.repo / name).read_bytes() for name in ARCADE}, self.before)

    def test_core_published_even_when_dark_conversion_fails(self):
        self.init_remote()
        self.refresh_core()
        self.run_cmd('bash', 'scripts/publish_profile.sh', 'Refresh public profile data', *CORE)
        dark = self.fixtures / 'dark.svg'
        dark.write_text(re.sub(r'<symbol id="ghost-blinky-(?:up|down|left|right)"[^>]*>.*?</symbol>',
                               '', dark.read_text(), flags=re.S))
        result = self.run_cmd('bash', 'scripts/refresh_arcade.sh', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Expected four arcade directions for blinky; got 0', result.stderr)
        self.assert_arcade_unchanged()
        readme = self.git('show', 'origin/master:README.md')
        lines = readme.split('<!-- BLOG-POST-LIST:START -->')[1].strip().splitlines()
        self.assertIn('`2026-12-27`', lines[0])
        self.assertIn('/posts/agent-notes-photos/', lines[0])
        self.assertIn('`2026-12-27`', lines[1])
        self.assertIn('/posts/agent-notes/', lines[1])
        self.assertNotIn('/videos/agent-notes/', '\n'.join(lines))
        for name in ARCADE:
            self.assertEqual(self.git('show', f'origin/master:{name}').encode(), self.before[name])
        for name in CORE[1:]:
            ET.fromstring(self.git('show', f'origin/master:{name}'))
            self.assertIn('2026-12-28', self.git('show', f'origin/master:{name}'))

    def test_generator_failure_leaves_all_images_unchanged(self):
        result = self.run_cmd('bash', 'scripts/refresh_arcade.sh', check=False, env={'FAIL_DARK': 'yes'})
        self.assertNotEqual(result.returncode, 0)
        self.assert_arcade_unchanged()

    def test_dependency_failure_leaves_all_images_unchanged(self):
        result = self.run_cmd('bash', 'scripts/refresh_arcade.sh', check=False, env={'FAIL_NPM': 'yes'})
        self.assertNotEqual(result.returncode, 0)
        self.assert_arcade_unchanged()

    def test_success_publishes_complete_quartet_only(self):
        self.init_remote()
        self.run_cmd('bash', 'scripts/refresh_arcade.sh')
        self.run_cmd('bash', 'scripts/publish_profile.sh', 'Refresh arcade visuals', *ARCADE)
        self.assertEqual(set(self.git('diff-tree', '--no-commit-id', '--name-only', '-r', 'origin/master').splitlines()), set(ARCADE))
        for name in ARCADE:
            current = (self.repo / name).read_bytes()
            self.assertNotEqual(current, self.before[name])
            ET.fromstring(current)
            self.assertIn(b'<!-- new ', current)
            self.assertEqual(self.git('show', f'origin/master:{name}').encode(), current)


if __name__ == '__main__':
    unittest.main()
