"""Regression tests for menu hints, paired PHP/TS limits and whole runs on a two-commit repo."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'preflight.py'
functions = runpy.run_path(str(SCRIPT))
suggestions = functions['suggestions']
mirror_checks = functions['mirror_checks']


class SuggestionsTest(unittest.TestCase):
    def test_scoped_signals(self):
        for path, expected in {
            'Dockerfile_postgres': {'ops'},
            '.gitlab/ci/security.gitlab-ci.yml': {'ops'},
            'src/src/Tenant/Api/OrderProvider.php': {'tenant', 'contract', 'errors', 'dbperf'},
            'src/src/Tenant/RiskCalculation/ScoreResolver.php': {'business', 'coverage'},
            'src/migrations/Version20261215120204.php': {'migration'},
            'frontend/src/api/generated/endpoints/assessment/assessment.ts': {'contract'},
            'frontend/src/hooks/useSomething.test.ts': {'coverage'},
            'frontend/src/hooks/useSomething.ts': {'state', 'impact'},
            'docs/architecture.md': {'comments'},
        }.items():
            with self.subTest(path=path):
                self.assertEqual(suggestions([path]), dict.fromkeys(expected, path))

    def test_local_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=tmp, text=True).strip()

            def menu(*extra):
                out = subprocess.check_output([sys.executable, '-I', str(SCRIPT), '--suggest',
                                               'HEAD~2', 'HEAD', *extra], cwd=tmp, text=True)
                return json.loads(out)

            git('init', '-q')
            for path in ('README.md', 'Makefile', 'src/migrations/Version1.php'):
                file = Path(tmp, path)
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text('fixture\n')
                git('add', path)
                git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                    '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', path)
            self.assertEqual(menu()['areas'], dict(fe=0, be=1, infra=1, other=0))
            self.assertEqual(set(menu('--since', 'HEAD~1')['suggestions']), {'migration'})
            self.assertEqual(menu('--since', 'HEAD')['suggestions'], {})
            self.assertEqual(menu('--since', 'missing'), menu())
            unrelated = git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                            '-c', 'commit.gpgsign=false', 'commit-tree', 'HEAD^{tree}', '-m', 'unrelated')
            self.assertEqual(menu('--since', unrelated), menu())


class MirrorTest(unittest.TestCase):
    def check_limits(self, before, after):
        files = {'base': before, 'head': after}

        def show(rev, path):
            php, ts = files[rev]
            if path.endswith('.php'):
                return f'    public const int NAME = {php};'
            return f'export const NAME_MAX = {ts};' if ts else ''

        output = io.StringIO()
        with patch.dict(mirror_checks.__globals__, show=show), contextlib.redirect_stdout(output):
            mirror_checks('base', 'head', {'frontend/src/lib/textLimits.ts'})
        return output.getvalue()

    def test_changed_mirrors(self):
        equal = ('3000', '3_000')
        unequal = ('4000', '3_000')
        self.assertIn('NAME_MAX = 3000', self.check_limits(equal, unequal))
        self.assertIn('nezjištěno', self.check_limits(equal, ('3000', None)))
        self.assertEqual(self.check_limits(unequal, unequal), '')
        self.assertEqual(self.check_limits(unequal, equal), '')
        self.assertEqual(self.check_limits(equal, ('4000', '4_000')), '')


class RangeTest(unittest.TestCase):
    """The whole script on a throwaway repo with two commits; a range without --mr never calls GitLab."""

    PAGE = 'frontend/src/pages/Page.tsx'
    TOKENS = {
        'frontend/src/styles/tokens.cyberscore.css': """
            :root { --card: #ffffff; --background: #f8fafc; --popover: #ffffff; --muted: #f8fafc; --primary: #084298;
                    --link: var(--primary); --ring: #7aa7d9; --muted-foreground: #64748b; --primary-foreground: #ffffff;
                    --color-note: #0f172a; --odd: oklch(80% 0.09 259.8); --loop: var(--loop); --color-white: #ffffff; }
            html[data-theme="dark"] { --card: #152033; --background: #0c1523; --popover: #1e2c42; --muted: #1e2b41;
                    --primary: #2b5fb0; --link: #60a5fa; --muted-foreground: #94a3b8;
                    --color-note: color-mix(in srgb, var(--primary) 50%,
                                            var(--card)); }""",
        'frontend/src/styles/skin-navy2.css': """
            /* html[data-theme='dark'][data-skin='navy2'] { --primary: #ffffff; } */
            html[data-theme='dark'][data-skin='navy2'] { --card: #131e32; --background: #090f1b; --popover: #1c2b43;
                    --muted: #1c2a41; }
            html[data-theme='dark'][data-skin='navy2'] .nav { --primary: #ffffff; }""",
    }

    def preflight(self, before, after):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*args):
                subprocess.run(['git', *args], cwd=tmp, check=True, capture_output=True)

            git('init', '-q')
            for name, files in (('before', before), ('after', after)):
                for path, text in files.items():
                    file = Path(tmp, path)
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(text)
                git('add', '-A')
                git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false',
                    '-c', 'core.hooksPath=/dev/null', 'commit', '--allow-empty', '-qm', name)
            return subprocess.check_output([sys.executable, '-I', str(SCRIPT), 'HEAD~1', 'HEAD'], cwd=tmp, text=True)

    def lines(self, label, before, after):
        return [x for x in self.preflight(before, after).splitlines() if label in x]

    @staticmethod
    def locales(values):
        """{key: text of every locale, or {locale: text}} as one common.json per locale."""
        return {f'frontend/public/locales/{lc}/common.json': json.dumps(
            {k: v.get(lc, v['en']) if isinstance(v, dict) else v for k, v in values.items()})
            for lc in ('cs', 'en', 'de', 'it', 'pl')}

    def contrast(self, code, before='', path=PAGE):
        return self.lines('Kontrast', {**self.TOKENS, path: before}, {path: code})

    def test_leftover_line_number(self):
        self.assertEqual(
            self.lines('console', {'frontend/src/lib/a.ts': '-- a/one\ntwo\nthree\n'},
                       {'frontend/src/lib/a.ts': 'two\nconsole.log(1)\nthree\n'}),
            ['⚠️ console/debugger v přidaných řádcích (1): frontend/src/lib/a.ts:2'])

    def test_value_left_in_english(self):
        old = {'older': 'Left in English before'}
        new = {'save': {'en': 'Save all changes', 'cs': 'Uložit všechny změny', 'it': 'Salva tutte le modifiche',
                        'pl': 'Zapisz wszystkie zmiany'},
               'status': 'Status', 'sizes': '<line>{{small}}</line><line>{{medium}}</line>'}
        source = {f'src/translations/common.{lc}.yaml': f'save: {text}\n' for lc, text in (new['save'] | {'de': 'Save all changes'}).items()}
        if not importlib.util.find_spec('yaml'):  # the CI image has no PyYAML; preflight refuses to compare YAML without it
            source = {}
        self.assertEqual(self.lines('angličtin', self.locales(old), self.locales(old | new) | source),
                         ['⚠️ Překlad shodný s angličtinou (1): common:save (de)'])

    def test_keys_the_change_stopped_using(self):
        keys = ('gone', 'items_one', 'items_other', 'moved', 'tested', 'backend', 'kind.a', 'sum.a', 'one', 'foreign')
        before = {**self.locales({f'detail.{k}': k for k in keys}), self.PAGE: (
            "t('detail.gone'); t('common:detail.items'); t('detail.moved'); t('detail.tested')\n"
            "t('detail.backend'); t('detail.kind.a'); t('detail.sum.a'); t('detail.one')\n"
            "load('not.a.key'); t('other:detail.foreign')\n")}
        after = {self.PAGE: "t(`detail.kind.${kind}`); t('detail.one_more'); say('See the detail.')\n", 'frontend/src/lib/label.ts': "t('detail.moved')\n",
                 'frontend/src/pages/Page.test.tsx': "t('detail.tested')\n",
                 'src/src/Mail.php': "trans('detail.backend'); trans('detail.sum.' . $kind)\n"}
        self.assertEqual(self.lines('nikdo nepoužívá', before, after), [
            '⚠️ Překlady, které po této změně nikdo nepoužívá (4): common:detail.gone, common:detail.items, '
            'common:detail.one, common:detail.tested (smazat ve zdroji: src/translations nebo frontend/scripts/i18n-additions)'])

    def test_text_colour_too_weak_on_every_surface(self):
        self.assertEqual(self.contrast('<a className="hover:text-primary" />\n<b className="text-primary" />\n'), [
            '⚠️ Kontrast text-primary pod 4,5:1 (ikoně stačí 3:1) na každém běžném podkladu (nejvýš dark 2,93 · navy2 3,07): '
            f'{self.PAGE}:1, {self.PAGE}:2 → token link'])

    def test_new_variant_counts_even_when_other_uses_went_away(self):
        gone = '<a className="text-primary" />\n<b className="text-primary" />\n'
        found = self.contrast('<a className="group-hover:text-primary focus:text-primary" />\n', before=gone)
        self.assertEqual([x.split('): ')[1] for x in found], [f'{self.PAGE}:1 → token link'])

    def test_focus_ring_needs_three_to_one(self):
        self.assertEqual(self.contrast('<a className="ring-primary focus-visible:outline-primary" />\n'), [
            '⚠️ Kontrast outline-primary pod 3:1 na každém běžném podkladu (nejvýš dark 2,93): '
            f'{self.PAGE}:1 → token link'])

    def test_opacity_and_mixed_colour(self):
        found = self.contrast('<a className="text-muted-foreground/50" /><b className="text-note" />\n')
        self.assertEqual([x.split(' pod ')[0] for x in found],
                         ['⚠️ Kontrast text-muted-foreground/50', '⚠️ Kontrast text-note'])
        self.assertIn('light ', found[0])
        self.assertNotIn('light ', found[1])

    def test_classes_that_are_fine(self):
        for code in ('text-link', 'text-primary dark:text-link', 'bg-primary text-primary-foreground',
                     'disabled:text-primary', 'placeholder:text-primary', 'focus-visible:ring-ring', 'ring-1 ring-primary',
                     'border-primary', 'text-sm', 'text-odd', 'text-loop', 'my-text-primary', 'bg-primary text-white', 'text-primary/25'):
            with self.subTest(code=code):
                self.assertEqual(self.contrast(f'<a className="{code}" />\n'), [])
        moved = '<a className="text-primary" />\n'
        self.assertEqual(self.lines('Kontrast', {**self.TOKENS, self.PAGE: moved},
                                    {self.PAGE: '', 'frontend/src/pages/Other.tsx': moved}), [])
        self.assertEqual(self.contrast(moved, path='frontend/src/pages/Page.test.tsx'), [])
        self.assertEqual(self.contrast('// text-primary\n * text-primary\n'), [])

    def test_contrast_says_when_tokens_are_missing(self):
        self.assertEqual(self.lines('Kontrast', {}, {self.PAGE: '<a className="text-primary" />\n'}),
                         ['ℹ️ Kontrast nespočítán: v frontend/src/styles/tokens.cyberscore.css nejsou čitelné barvy podkladů.'])
        self.assertEqual(self.lines('Kontrast', {}, {'src/src/A.php': 'text-primary\n'}), [])

    def test_contrast_says_when_dark_surfaces_cannot_be_read(self):
        dark = 'html[data-theme="dark"] { --card: oklch(1 0 0); --background: oklch(1 0 0); --popover: oklch(1 0 0); ' \
               '--muted: oklch(1 0 0); }'
        tokens = {'frontend/src/styles/tokens.cyberscore.css': ':root { --card: #ffffff; --primary: #084298; } ' + dark}
        self.assertEqual(len(self.lines('nespočítán', tokens, {self.PAGE: '<a className="text-primary" />\n'})), 1)


class MergeRequestTest(unittest.TestCase):
    """`--mr` against a stand-in for glab; HOME is empty, so no real review and no real draft is touched."""

    GLAB = """#!/usr/bin/env python3
import json, sys, urllib.parse
path, _, query = sys.argv[2].partition('?')
answers = json.load(open(__file__ + '.json'))
page = int(dict(urllib.parse.parse_qsl(query)).get('page', 1))
answer = answers.get(path.replace('projects/:id/', ''), [])
if isinstance(answer, int):
    print(json.dumps({'message': f'{answer} error', 'request': '1404'})); sys.exit(1)
print(json.dumps(answer[(page - 1) * 100:page * 100] if isinstance(answer, list) else answer))
"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.git('init', '-q')
        self.shas = [self.commit(name) for name in ('base', 'parent', 'own')]

    def git(self, *args):
        return subprocess.check_output(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.invalid',
                                        '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=/dev/null', *args],
                                       cwd=self.tmp, text=True).strip()

    def commit(self, name, text='x\n', path=None):
        file = self.tmp / (path or f'{name}.md')
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        self.git('add', str(file))
        self.git('commit', '-qm', name)
        return self.git('rev-parse', 'HEAD')

    def preflight(self, description='', **answers):
        stub = self.tmp / 'bin' / 'glab'
        stub.parent.mkdir(exist_ok=True)
        stub.write_text(self.GLAB)
        stub.chmod(0o755)
        Path(f'{stub}.json').write_text(json.dumps({
            'user': {'username': 'bot'},
            'merge_requests/7': {
                'title': 'T', 'author': {'username': 'a'}, 'source_branch': 'x', 'target_branch': 'master',
                'description': description, 'head_pipeline': {'id': 5} if 'pipelines/5' in answers else None,
                'diff_refs': {'base_sha': self.shas[0], 'head_sha': self.shas[-1]}}, **answers}))
        run = subprocess.run([sys.executable, '-I', str(SCRIPT), '--mr', '7'], cwd=self.tmp, capture_output=True, text=True,
                             env={**os.environ, 'HOME': str(self.tmp), 'PATH': f'{stub.parent}:{os.environ["PATH"]}'})
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def test_prints_the_missed_findings_line(self):
        said = self.preflight()
        self.assertIn('MR !7 „T“', said)
        self.assertIn('ℹ️ Zmeškané chyby: nic nového\n', said)
        self.assertNotIn('neúplný', said)

    def test_narrows_only_to_a_parent_that_is_contained_whole(self):
        said = self.preflight(merge_requests=[{'iid': 6, 'sha': self.shas[1]}])
        self.assertIn('Stacked na !6', said)
        self.assertIn('1 file changed', said)
        self.git('checkout', '-q', self.shas[1])
        sibling = self.commit('sibling')
        said = self.preflight(merge_requests=[{'iid': 6, 'sha': sibling}])
        self.assertIn('Společné commity s !6', said)
        self.assertIn('2 files changed', said)

    def test_failed_jobs_are_linked_without_their_log(self):
        job = {'id': 9, 'name': 'phpunit', 'status': 'failed', 'web_url': 'https://example.invalid/jobs/9'}
        said = self.preflight(**{'pipelines/5': {'status': 'failed', 'sha': self.shas[-1]}, 'pipelines/5/jobs': [job],
                                 'jobs/9/trace': {'token': 'leaked'}})
        self.assertIn('❌ phpunit #9: https://example.invalid/jobs/9', said)
        self.assertNotIn('leaked', said)

    def test_reads_every_page_of_comments(self):
        notes = [{'id': n, 'system': False, 'author': {'username': 'a'}, 'created_at': '2026-01-01T00:00:00Z', 'body': 'x'}
                 for n in range(100)]
        said = self.preflight(**{'merge_requests/7/notes': [*notes, {**notes[0], 'body': 'viz !55'}]})
        self.assertIn('MR !55', said)

    def test_an_unread_issue_is_a_gap_and_a_missing_one_is_not(self):
        self.assertIn('neúplný, patří do Nepokryto: issue #12', self.preflight('viz #12', **{'issues/12': 500}))
        self.assertNotIn('neúplný', self.preflight('viz #12', **{'issues/12': 404}))

    def test_a_broken_translation_is_a_gap(self):
        self.shas.append(self.commit('broken', '{"a": ', 'frontend/public/locales/de/common.json'))
        said = self.preflight()
        self.assertIn('neúplný, patří do Nepokryto: překlady, nejde přečíst frontend/public/locales/de/common.json', said)
        self.assertNotIn('kompletní', said)

    def test_a_crash_of_the_child_script_is_a_gap(self):
        self.assertIn('misses.py skončil kódem 1', self.preflight(user=500))


if __name__ == '__main__':
    unittest.main()
