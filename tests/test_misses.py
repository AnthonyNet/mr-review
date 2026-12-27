"""Tests for misses.py on a two-commit repo with canned GitLab answers."""
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'misses.py'
main = runpy.run_path(str(SCRIPT))['main']
REVIEWED, NOTED = 1_760_000_000, '2026-12-16T14:06:00.000Z'  # our report is older than the note


class MissesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.repo, self.reviews = Path(tmp.name, 'repo'), Path(tmp.name, 'reviews')
        self.misses = Path(tmp.name, 'misses.md')
        self.misses.write_text('# Zmeškané chyby\n')
        self.repo.mkdir()
        os.chdir(self.repo)
        self.git('init', '-q')
        self.git('config', 'user.email', 'reviewer@example.invalid')
        old = [f'const old{n} = {n};' for n in range(1, 41)]
        old[23] = old[35] = 'return null;'
        self.ours = self.commit({'frontend/src/Page.tsx': old, 'docs/rules.md': ['the rule about old pages']})
        # The colleague's head has five more lines on top, so every old line moved down by five.
        self.head = self.commit({'frontend/src/Page.tsx': [f'const added{n} = {n};' for n in range(1, 6)] + old})
        report = self.reviews / '7' / f'{self.ours}-report.md'
        report.parent.mkdir(parents=True)
        report.write_text('### 🟠1 chyba\n[`📍 Page.tsx:30`](https://example.invalid/Page.tsx#L30)\n')
        os.utime(report, (REVIEWED, REVIEWED))

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                                        '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', *args],
                                       text=True).strip()

    def commit(self, files):
        for path, lines in files.items():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text('\n'.join(lines) + '\n')
        self.git('add', '-A')
        self.git('commit', '-qm', 'x')
        return self.git('rev-parse', '--short=9', 'HEAD')

    def note(self, body, author='colleague', created=NOTED, id=101, **extra):
        return {'id': id, 'system': False, 'author': {'username': author}, 'created_at': created,
                'body': f'## Code review (`{self.ours}..{self.head}`)\n\n{body}', **extra}

    def run_on(self, *notes):
        def api(path):
            if path == 'user':
                return {'username': 'project_bot'}
            if path.endswith('merge_requests/7'):
                return {'author': {'username': 'author'}, 'web_url': 'https://example.invalid/mr/7'}
            if path.endswith('/versions'):
                return [{'created_at': '2026-12-17T00:00:00.000Z', 'head_commit_sha': 'feedfacec'},
                        {'created_at': '2026-12-16T00:00:00.000Z', 'head_commit_sha': self.head},
                        {'created_at': '2026-12-15T00:00:00.000Z', 'head_commit_sha': self.ours}]
            page = int(path.rsplit('=', 1)[1])
            return list(notes[(page - 1) * 100:page * 100])

        out = io.StringIO()
        with patch.dict(main.__globals__, api=api, REVIEWS=self.reviews, MISSES=self.misses), \
                contextlib.redirect_stdout(out):
            main(['7'])
        return out.getvalue(), self.misses.read_text().removeprefix('# Zmeškané chyby\n')

    def test_drafts_a_line_our_review_had_seen(self):
        said, text = self.run_on(self.note(
            '### Důležité\n\n1. **Součet je špatně** v `frontend/src/Page.tsx:15`, viz `Page.tsx:16`.\n   - Oprava: x\n\n'
            '### Minor\n\n**M1. Zastaralá věta**\n- `docs/rules.md:1`: už neplatí\n- **Oprava:** jako `Page.tsx:16`\n\n'
            '### K rozhodnutí\n- Nechat `Page.tsx:41`?'))
        self.assertIn(f'!7 · naše `{self.ours}` · colleague 2026-12-16 · https://example.invalid/mr/7#note_101', text)
        self.assertIn('`frontend/src/Page.tsx:10` (Důležité): Součet je špatně v `frontend/src/Page.tsx:15`', text)
        self.assertIn('`docs/rules.md:1` (Minor): M1. Zastaralá věta', text)
        self.assertIn('`frontend/src/Page.tsx:36`: Nechat', text, 'no severity, and the nearer of two equal lines')
        self.assertEqual(text.count('- [ ] '), 3, 'one draft per finding, not per cited line')
        self.assertIn('3', said)
        self.assertNotIn('Součet', said, 'a review prints this line and must not learn the answers')
        self.assertNotIn('misses.md', said)
        self.assertEqual(self.run_on()[0], 'ℹ️ Zmeškané chyby: nic nového\n')

    def test_ignores_what_our_review_could_not_have_missed(self):
        for name, note in {
            'line added after our review': self.note('### Minor\n1. Nové `frontend/src/Page.tsx:3`'),
            'note older than our review': self.note('### Minor\n1. Staré `Page.tsx:15`', created='2025-01-01T00:00:00.000Z'),
            'our own note': self.note('### Minor\n1. Naše `Page.tsx:15`', author='reviewer'),
            'note of our bot': self.note('### Minor\n1. Naše `Page.tsx:15`', author='project_bot'),
            'reply of the author': self.note('1. Opraveno v `Page.tsx:15`', author='author'),
            'praise': self.note('### Silné stránky\n- Pěkné `Page.tsx:15`\n\n### Neověřeno\n- Možná `Page.tsx:16`'),
            'status of an older round': self.note('### Stav nálezů z 1. kola\n1. Opraveno `Page.tsx:15`'),
            'system note': self.note('1. `Page.tsx:15`', system=True),
        }.items():
            with self.subTest(name):
                self.misses.write_text('')
                self.assertEqual(self.run_on(note)[1], '')

    def test_marks_a_place_our_report_named(self):
        text = self.run_on(self.note('### Minor\n1. Blízko `Page.tsx:37`\n2. Daleko `Page.tsx:15`'))[1]
        self.assertIn('`frontend/src/Page.tsx:32` (Minor): Blízko `Page.tsx:37` · naše review psalo k řádku 30', text)
        self.assertEqual(text.count('naše review psalo'), 1)

    def test_note_without_a_commit_range(self):
        note = self.note('')
        note['body'] = 'V `Page.tsx:15` je chyba.'
        self.assertIn('`frontend/src/Page.tsx:10`: V `Page.tsx:15` je chyba.', self.run_on(note)[1])

    def test_second_run_adds_nothing(self):
        note = self.note('### Minor\n- První `Page.tsx:15`\n- Druhý `Page.tsx:18`')
        first = self.run_on(note)[1]
        self.assertEqual(first.count('- [ ] '), 2)
        self.assertEqual(self.run_on(note)[1], first)

    def test_a_known_note_does_not_hide_a_shorter_number(self):
        self.misses.write_text('https://example.invalid/mr/7#note_1011\n')
        self.assertIn('#note_101\n', self.run_on(self.note('1. Chyba `Page.tsx:15`'))[1])

    def test_inline_thread(self):
        note = self.note('Tohle nesedí.', position={'new_path': 'frontend/src/Page.tsx', 'new_line': 15,
                                                    'head_sha': self.git('rev-parse', self.head)})
        self.assertIn('`frontend/src/Page.tsx:10`: Tohle nesedí.', self.run_on(note)[1])

    def test_reads_every_page_of_notes(self):
        pushes = [self.note('', id=n, system=True) for n in range(100)]
        self.assertIn('Page.tsx:10', self.run_on(*pushes, self.note('1. Chyba `Page.tsx:15`', id=500))[1])

    def test_reports_what_it_could_not_check(self):
        note = self.note('### Minor\n1. Chyba `Page.tsx:15`')
        note['body'] = note['body'].replace(self.head, 'feedfacec')
        said, text = self.run_on(note)
        self.assertEqual(text, '')
        self.assertIn('feedfacec', said)


if __name__ == '__main__':
    unittest.main()
