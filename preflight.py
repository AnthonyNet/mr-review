"""Deterministic pre-review checks for a CyberScore MR or branch: zero LLM tokens.

Usage, from anywhere inside the repo:
  python3 -I ~/.claude/skills/mr-review/preflight.py --mr <iid> [--since <head SHA of the previous round>]
  python3 -I ~/.claude/skills/mr-review/preflight.py <base> <head> [--pipeline <id>]

  python3 -I ~/.claude/skills/mr-review/preflight.py --suggest <base> <head> [--since <sha>]

Prints facts for the review packet. Markers: ❌ defect of this change, ⚠️ candidate
the reviewer must judge, ℹ️ info. Reads git and GitLab only; changes nothing but
remote-tracking refs (a fetch when a SHA is missing) and, with --mr, the private notes in ~/.claude/mr-reviews/misses.md. Exit 2 on bad input, 1 when git/glab fails.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse

PROJECT = ':id'  # glab fills in the project of the current repository
LOCALES = ('cs', 'en', 'de', 'it', 'pl')
HARD_LOCALES = ('cs', 'en')  # CLAUDE.md: new keys in at least cs + en
# Mirrors ROLE_SUFFIX in scripts/affected-php-tests.sh (rule 4 stems); longer suffixes first.
ROLE_SUFFIX = re.compile(r'(PostProcessor|PutProcessor|PatchProcessor|DeleteProcessor|Processor|Provider'
                         r'|Remove|Save|Repository|Mapper|Request|Response|Guard|Resolver|Service)$')
FE_TEST = re.compile(r'\.test\.tsx?$')
LEFTOVERS = [  # (path predicate, pattern, label) checked on added lines only
    (lambda p: p.startswith('frontend/src/') and not FE_TEST.search(p),
     re.compile(r'console\.(log|debug|info)\(|\bdebugger;'), 'console/debugger'),
    (lambda p: p.startswith('frontend/src/'), re.compile(r'@ts-ignore|@ts-expect-error|eslint-disable'),
     'potlačení TS/eslint'),
    (lambda p: FE_TEST.search(p) or p.startswith('src/tests/'), re.compile(r'\b(it|test|describe)\.only\(|->only\('),
     '.only v testu'),
    (lambda p: p.startswith('src/src/'), re.compile(r'\b(dump|dd|var_dump|print_r)\('), 'dump/dd'),
    # !492 miss: a legacy localStorage entry was migrated on every read, never written back
    (lambda p: p.startswith('frontend/src/') and not FE_TEST.search(p)
     and not re.search(r'TestUtils\.tsx?$|^frontend/src/test/', p),
     re.compile(r'\b(localStorage|sessionStorage)\.(getItem|setItem|removeItem)\b'),
     'uložený stav (změní se formát? převedený záznam se zapíše hned, ne až při další akci uživatele?)'),
    (lambda p: not FE_TEST.search(p) and not p.startswith('src/tests/'),
     re.compile(r'shortcut:.*\b(once|until|gone|drop|remove)\b', re.I),
     'shortcut s podmínkou odstranění (nastane ta podmínka někdy?)'),
]
SIBLING_MIN = 5  # changed files of one kind before untouched siblings of that kind are listed
MAX_LIST = 6
INCOMPLETE = []  # checks that could not be finished; printed last, so that a gap never looks like a clean result


def run(*cmd, check=True):
    """stdout of a command; stderr dropped (glab prints an SSH banner there)."""
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f'preflight: `{" ".join(cmd[:4])}` failed: {r.stderr.strip()[:200]}')
    return r.stdout


def glab(path):
    return json.loads(run('glab', 'api', path))


def glab_all(path):
    """Every page of a GitLab list."""
    found, page = [], 1
    while True:
        batch = glab(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        found += batch
        if len(batch) < 100:
            return found
        page += 1


def show(rev, path):
    """File content at a revision, '' when it does not exist there."""
    return run('git', 'show', f'{rev}:{path}', check=False)


def has_commit(sha):
    return subprocess.run(['git', 'cat-file', '-e', f'{sha}^{{commit}}'], capture_output=True).returncode == 0


def is_ancestor(a, b):
    return subprocess.run(['git', 'merge-base', '--is-ancestor', a, b], capture_output=True).returncode == 0


def short_list(items):
    items = list(items)
    more = f' … +{len(items) - MAX_LIST}' if len(items) > MAX_LIST else ''
    return ', '.join(items[:MAX_LIST]) + more


def diff_lines(base, head, *paths):
    """(sign, path, line number at head, text) of each added or removed line."""
    path, line_no, header = None, 0, True
    for line in run('git', 'diff', '-U0', base, head, '--', *paths).split('\n'):
        if line.startswith('diff --git '):
            path, header = None, True
        elif header and line.startswith(('--- a/', '+++ b/')):
            path = line[6:]  # the new name wins, a deleted file keeps its old one
        elif line.startswith('@@'):
            header, line_no = False, int(re.search(r'\+(\d+)', line).group(1))
        elif path and not header and line[:1] in ('+', '-'):
            yield line[0], path, line_no, line[1:]
            line_no += line[0] == '+'


def flatten(tree, prefix=''):
    if not isinstance(tree, dict):
        return {prefix: tree}
    values = {}
    for k, v in tree.items():
        values |= flatten(v, f'{prefix}.{k}' if prefix else str(k))
    return values


PLURAL = re.compile(r'_(zero|one|two|few|many|other)$')  # i18next plural forms differ per locale


def parse_values(text, is_json, where):
    """{full key: text} of one locale file; `where` names it when it cannot be read."""
    if not text.strip():
        return {}
    try:
        if is_json:
            return flatten(json.loads(text))
        try:
            import yaml  # imported lazily so JSON-only runs don't need it
        except ImportError:
            sys.exit('preflight: PyYAML is missing, translations cannot be checked (python3-yaml)')
        return flatten(yaml.safe_load(text) or {})
    except Exception as error:  # any parser error: the keys of this file are unknown, not missing
        INCOMPLETE.append(f"překlady, nejde přečíst {where} ({type(error).__name__})")
        return {}


def stems(values):
    return {PLURAL.sub('', k) for k in values}


def is_phrase(text):
    """Two or more real words; a single one (Status, Online) is often the same in every language."""
    return isinstance(text, str) and len(re.findall(r'[^\W\d_]{3,}', re.sub(r'<[^>]*>|\{\{.*?\}\}', '', text))) > 1


# 'ns:some.key' or 'some.key' in quotes; a key without a dot or namespace is too ambiguous to trace
KEY = re.compile(r"""['"`]((?:[A-Za-z]\w*:\w+|[A-Za-z]\w*\.\w+)(?:\.\w+)*)['"`]""")


def orphaned_keys(base, head):
    """!560, !585 miss: keys whose last use this change removed, still in the en locale.

    A reader is the whole key or a prefix joined with a variable (`a.b.${x}`, PHP 'a.b.' . $x, Twig 'a.b.' ~ x).
    Tests don't count.
    """
    dropped = {key for sign, path, _, text in diff_lines(base, head, 'frontend/src')
               if sign == '-' and not FE_TEST.search(path) for key in KEY.findall(text)}
    if not dropped:
        return []
    owners = {}
    for path in run('git', 'ls-tree', '-r', '--name-only', head, '--', 'frontend/public/locales/en/').split():
        for key in stems(parse_values(show(head, path), True, path)):
            owners.setdefault(key, set()).add(path.rsplit('/', 1)[1].removesuffix('.json'))
    unread = {(ns, key) for wanted, _, key in (name.rpartition(':') for name in dropped)
              for ns in owners.get(key, ()) if wanted in ('', ns)}
    if not unread:
        return []
    code = run('git', 'grep', '-hE', """['"`]""", head, '--', 'frontend/src', 'src/src', 'src/templates',
               ':!*.test.ts', ':!*.test.tsx', check=False)
    used = set(re.findall(r'[\w.]+', code))  # one read of the code, a grep per key took 17 s on !585
    joined = tuple(set(re.findall(r"""([\w.]+\.)(?:\$\{|['"] ?[.~+])""", code)))
    return sorted(f'{ns}:{key}' for ns, key in unread if key not in used and not key.startswith(joined))


TOKENS = 'frontend/src/styles/tokens.cyberscore.css'
SURFACES = ('card', 'background', 'popover', 'muted')
# Not judged: surfaces, colours made for their own filled background, the sidebar palette. --ring is 2.5:1 in
# light mode everywhere, so it needs one token fix, not a finding in every MR.
OWN_BACKGROUND = re.compile(r'white|black|card|background|popover|ring|(primary|accent|destructive)-foreground'
                            r'|layout-.+|.+-(on|label)')
COLOUR_CLASS = re.compile(r'(.*:)?!?(text|outline|ring)-([a-z][a-z0-9-]*)(?:/(\d+))?!?')


def themes(rev):
    """{theme: {token: value}} for light, dark and every dark skin; `--color-x` and `--x` are one token."""
    def block(path, selector):
        css = re.sub(r'\s+', ' ', re.sub(r'/\*.*?\*/', '', show(rev, path), flags=re.S)).replace("'", '"')
        bodies = re.findall(r'(?<![^\s}])' + re.escape(selector) + r' ?\{([^{}]*)\}', css)
        return dict(re.findall(r'--(?:color-)?([\w-]+) ?: ?([^;]+)', ';'.join(bodies)))

    light = block(TOKENS, ':root')
    dark = light | block(TOKENS, 'html[data-theme="dark"]')
    found = {'light': light, 'dark': dark}
    for path in run('git', 'ls-tree', '--name-only', rev, '--', TOKENS.rsplit('/', 1)[0] + '/').split():
        if (m := re.search(r'/skin-(\w+)\.css$', path)):
            found[m[1]] = dark | block(path, f'html[data-theme="dark"][data-skin="{m[1]}"]')
    return found


def blend(top, under, share):
    return [a * share + b * (1 - share) for a, b in zip(top, under)]


def colour(theme, token):
    """RGB of a token. shortcut: None for oklch, rgba and oklab mixes, add them when a finding needs one."""
    value = theme.get(token, '').strip()
    for _ in range(4):  # var() chains are two deep at most, a cycle just stays unresolved
        value = re.sub(r'var\(--(?:color-)?([\w-]+)\)', lambda m: theme.get(m[1], '').strip(), value)
    m = re.fullmatch(r'(?:color-mix\(in srgb, )?(#[0-9a-fA-F]{6})(?: (\d+)%, (#[0-9a-fA-F]{6})\))?',
                     value.replace('white', '#ffffff'))
    if not m:
        return None
    first, second = ([int(h[i:i + 2], 16) for i in (1, 3, 5)] for h in (m[1], m[3] or m[1]))
    return blend(first, second, int(m[2] or 100) / 100)


def contrast(a, b):
    """WCAG 2 contrast ratio."""
    def luminance(rgb):
        r, g, b = (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in (x / 255 for x in rgb))
        return .2126 * r + .7152 * g + .0722 * b
    low, high = sorted((luminance(a), luminance(b)))
    return (high + .05) / (low + .05)


def weak_colours(base, head):
    """!560, !579: new text (4.5:1) and focus outlines (3:1) below the WCAG limit on every content surface."""
    uses = {'+': {}, '-': {}}
    for sign, path, line_no, text in diff_lines(base, head, 'frontend/src'):
        if FE_TEST.search(path) or not re.search(r'\.(tsx?|css)$', path) or re.match(r'\s*(//|\{?/?\*)', text):
            continue
        classes = [m.groups(default='') for m in map(COLOUR_CLASS.fullmatch, re.split(r"""[\s"'`;,]+""", text)) if m]
        dark_only = {(variant.replace('dark:', ''), kind) for variant, kind, *_ in classes if 'dark:' in variant}
        for variant, kind, token, alpha in classes:
            if re.search('disabled|placeholder', variant) or (kind != 'text' and 'focus' not in variant):
                continue
            if int(alpha or 100) < 50:  # watermarks and illustrations, not text to read
                continue
            scope = 'dark' if 'dark:' in variant else 'light' if (variant, kind) in dark_only else ''
            if not OWN_BACKGROUND.fullmatch(token):
                uses[sign].setdefault((kind, token, alpha, scope, variant), []).append(f'{path}:{line_no}')
    new = {}
    for (*key, variant), where in uses['+'].items():
        if len(where) > len(uses['-'].get((*key, variant), ())):  # otherwise the class only moved
            new.setdefault(tuple(key), {}).update(dict.fromkeys(where))
    if not new:
        return
    palette = themes(head)
    surfaces = {name: [c for s in SURFACES if (c := colour(theme, s))] for name, theme in palette.items()}
    if not all(surfaces.values()):
        print(f'ℹ️ Kontrast nespočítán: v {TOKENS} nejsou čitelné barvy podkladů.')
        return
    for (kind, token, alpha, scope), where in sorted(new.items()):
        limit, need, weak = (4.5, '4,5:1 (ikoně stačí 3:1)', []) if kind == 'text' else (3, '3:1', [])
        for name, theme in palette.items():
            ink = colour(theme, token)
            if not ink or (scope and (scope == 'light') != (name == 'light')):
                continue
            best = max(contrast(blend(ink, s, int(alpha or 100) / 100), s) for s in surfaces[name])
            if best < limit:
                weak.append(f'{name} {best:.2f}'.replace('.', ','))
        if weak:
            print(f"⚠️ Kontrast {kind}-{token}{'/' + alpha if alpha else ''} pod {need} na každém běžném podkladu "
                  f"(nejvýš {' · '.join(weak)}): {short_list(where)}"
                  f"{' → token link' if token.startswith('primary') else ''}")


# `#n` / `!n` / GitLab URLs; CI ids ("**pipeline** #10354", "job #5") are cut out first
REF = re.compile(r'(?<![\w/&])([#!])(\d+)\b|/-/(work_items|issues|merge_requests)/(\d+)')
CI_REF = re.compile(r'\b(pipeline|job)\W{0,4}#\d+', re.I)


def refs(*texts):
    issues, mrs = set(), set()
    for text in texts:
        for m in REF.finditer(CI_REF.sub('', text or '')):
            if m.group(1):
                (issues if m.group(1) == '#' else mrs).add(int(m.group(2)))
            else:
                (mrs if m.group(3) == 'merge_requests' else issues).add(int(m.group(4)))
    return issues, mrs


def notes_text(kind, n):
    return [x['body'] for x in glab_all(f'projects/{PROJECT}/{kind}/{n}/notes') if not x.get('system')]


def references(iid, mr):
    """Depth 1: issues/MRs named in the MR or in its main issues; the ledger must read them all."""
    main, mrs = refs(mr.get('description'), *notes_text('merge_requests', iid))
    if not main:  # no issue in the description or comments: the branch name (fix/1105-…)
        m = re.match(r'[\w-]+/(\d+)-', mr['source_branch'])
        main = {int(m.group(1))} if m else set()
    second, stray = set(), set()
    for n in sorted(main):
        raw = run('glab', 'api', f'projects/{PROJECT}/issues/{n}', check=False)
        try:
            issue = json.loads(raw)
        except ValueError:
            issue = {}
        issue = issue if isinstance(issue, dict) else {}
        if 'iid' not in issue:
            if str(issue.get('message')).startswith('404'):  # not an issue (a stray number): skip
                stray.add(n)
            else:
                INCOMPLETE.append(f'issue #{n} se nepodařilo načíst')
            continue
        texts = [issue.get('description'), *notes_text('issues', n)]
        i, m = refs(*texts)
        second |= i
        mrs |= m
    main -= stray  # e.g. "**pipeline** success #10479" in a pasted review header
    second -= main
    mrs.discard(int(iid))
    fmt = lambda p, xs: ' '.join(f'{p}{x}' for x in sorted(xs)) or '—'
    print(f"Odkazy: issue {fmt('#', main)} · odkazovaná issues {fmt('#', second)} · MR {fmt('!', mrs)}"
          ' — ledger čte všechny (nadpis, popis, rozhodnutí), bez zkracování')


def mr_context(iid):
    mr = glab(f'projects/{PROJECT}/merge_requests/{iid}')
    base, head = mr['diff_refs']['base_sha'], mr['diff_refs']['head_sha']
    pipeline = (mr.get('head_pipeline') or {}).get('id')
    print(f"MR !{iid} „{mr['title']}“ · {mr['author']['username']} · {mr['source_branch']} → "
          f"{mr['target_branch']} · {base[:9]}..{head[:9]}")
    references(iid, mr)
    # Stacked MR: contains the whole of another open MR into the same target. Its commits are reviewed there. Two MRs
    # that only share some commits prove nothing: leaving those out could mean that nobody reviews them.
    others = glab_all(f"projects/{PROJECT}/merge_requests?state=opened"
                      f"&target_branch={urllib.parse.quote(mr['target_branch'], safe='')}")
    parents, shared, built_on_us = [], [], []
    for other in others:
        if other['iid'] == int(iid) or not other.get('sha') or not has_commit(other['sha']):
            continue
        point = run('git', 'merge-base', other['sha'], head).strip()
        if not point or point == base or not is_ancestor(base, point):
            continue
        if point == head:  # the other MR contains all of this one: it is stacked on us
            built_on_us.append(f"!{other['iid']}")
        else:
            (parents if point == other['sha'] else shared).append((other['iid'], point))
    if built_on_us:
        print(f"ℹ️ Na tomto MR staví {', '.join(built_on_us)}: změny se propíšou i tam.")
    for other_iid, point in shared:
        print(f'⚠️ Společné commity s !{other_iid} až po {point[:9]}, ale není v tomto MR celý: review běží na celém '
              f'diffu. Vlastní část jen na pokyn uživatele: preflight.py {point[:9]} {head[:9]}.')
    if parents:
        # The latest parent is the one no other shared point descends from.
        iid_top, point = next((i, p) for i, p in parents
                              if not any(q != p and is_ancestor(p, q) for _, q in parents))
        own = run('git', 'rev-list', '--count', f'{point}..{head}').strip()
        inherited = run('git', 'rev-list', '--count', f'{base}..{point}').strip()
        print(f'⚠️ Stacked na !{iid_top}: diff proti cíli obsahuje i jeho {inherited} commitů. '
              f'Vlastní delta {point[:9]}..{head[:9]} ({own} commitů); kontroly níže běží na ní, '
              f'review taky (base = {point[:9]}).')
        base = point
    return base, head, pipeline


def pipeline_report(pipeline, head, be_touched, fe_touched):
    manual = {}
    if not pipeline:
        print('❌ Pipeline: žádná, takže lint, typecheck ani testy nikdo neověřil.')
    else:
        p = glab(f'projects/{PROJECT}/pipelines/{pipeline}')
        jobs = glab_all(f'projects/{PROJECT}/pipelines/{pipeline}/jobs')
        on_head = p['sha'] == head
        mark = '✅' if p['status'] == 'success' and on_head else '❌' if p['status'] == 'failed' else '⚠️'
        print(f"{mark} Pipeline #{pipeline} {p['status']} @ {p['sha'][:9]} "
              f"({'na HEAD' if on_head else 'NE na HEAD, takže výsledek neplatí pro reviewovaný kód'})")
        by_status = {}
        for j in jobs:
            by_status.setdefault(j['status'], []).append(j)
            if j['name'] in ('php-tests-full', 'frontend-checks-full'):
                manual[j['name']] = j['status']
        icons = {'success': '✅', 'failed': '❌', 'manual': '⏸️', 'skipped': '⏭️', 'canceled': '🚫',
                 'running': '▶️', 'pending': '⏳', 'created': '⏳'}
        print('   ' + ' · '.join(f"{icons.get(s, s)} {', '.join(sorted(j['name'] for j in js))}"
                                  for s, js in sorted(by_status.items())))
        for j in by_status.get('failed', []):  # never the log: it can hold tokens and personal data
            print(f"   ❌ {j['name']} #{j['id']}: {j.get('web_url', 'bez odkazu')}")
    gaps = []
    if be_touched:
        gaps.append(f"integrační testy (`php-tests-full`: {manual.get('php-tests-full', 'není')})")
    if fe_touched:
        gaps.append(f"plnou Vitest suite (`frontend-checks-full`: {manual.get('frontend-checks-full', 'není')})")
    gaps.append('SAST, licence gate a audit (jen master/tag)')
    print('ℹ️ MR CI nespouští: ' + '; '.join(gaps))


def is_infra(path):
    return (path in ('.gitlab-ci.yml', 'Makefile', '.dockerignore', '.env.example')
            or path.startswith(('.gitlab/ci/', 'conf/', 'deploy/', 'make/', 'scripts/',
                                'Dockerfile', 'docker-compose', 'docker/')))


def area(path):
    if is_infra(path):
        return 'infra'
    if path.startswith('frontend/'):
        return 'fe'
    if path.startswith('src/'):
        return 'be'
    return 'other'


def suggestions(paths):
    """First matching path for each optional check, ordered by relevance to a menu."""
    rules = {
        'tenant': r'^src/.*(Repository|Provider|Processor|Voter|Permission|Grant|Guard|security\.yaml)|^frontend/.*(usePermission|RouteGuard)',
        'migration': r'^src/(migrations/|src/.*/Entity/)',
        'contract': r'^src/src/.*(/(Dto|Enum|Validator)/|Provider\.php|Processor\.php)|^frontend/src/(api/generated/|lib/(humanName|textLimits|phoneNumber)\.ts|.*[Ss]chemas?\.ts)',
        'business': r'^(?:src/src/|frontend/src/).*?/(risk[-_]?calculation|assessment[^/]*|kkd[^/]*|licen[cs]e[^/]*|workflow[^/]*)/',
        'ops': None,
        'impact': r'^src/src/(Shared/|.*/(Abstract[^/]+|\w+(Trait|Interface))\.php)|^frontend/src/(components|lib|hooks|shell)/',
        'errors': r'(Provider|Processor|Handler|Exception|Subscriber)\.php|^frontend/src/(api/[^/]+/use|.*[Ee]rror)',
        'coverage': r'^src/(tests/|src/.*(Service|Voter|Guard|Processor|Resolver)\.php)|^frontend/.*\.test\.tsx?$',
        'state': r'^frontend/src/(api/[^/]+/use|hooks/|.*(Storage|[Cc]ache|[Pp]icker|[Ss]tate)\.)',
        'dbperf': r'^src/src/.*(Repository|Provider|Mapper|Reader)\.php',
        'worker': r'^src/src/.*(Cache|Subscriber|Listener|Service)\.php|frankenphp',
        'types': r'/(Dto|Enum|types)/|\.d\.ts$',
        'i18n': r'^src/translations/|^frontend/(public/locales/|scripts/i18n-additions/|src/i18n/)',
        'comments': r'^docs/|\.md$',
    }
    hits = {}
    for flag, pattern in rules.items():
        matches = re.compile(pattern, re.I).search if pattern else is_infra
        for path in paths:
            # Generated endpoints mention unrelated domains. Tests supply coverage hints only.
            if path.startswith('frontend/src/api/generated/') and flag != 'contract':
                continue
            if (path.startswith('src/tests/') or FE_TEST.search(path)) and flag != 'coverage':
                continue
            if matches(path):
                hits[flag] = path
                break
    return hits


def suggest_menu(base, head):
    # Include the source of a move across scopes. Keep the output bounded on generated diffs.
    paths = run('git', 'diff', '--name-only', '--no-renames', '-z', base, head, '--').split('\0')[:-1]
    areas = {key: sum(area(p) == key for p in paths) for key in ('fe', 'be', 'infra', 'other')}
    print(json.dumps({'areas': areas, 'suggestions': suggestions(paths)}, ensure_ascii=False))


# Hand-maintained constants only. Neither Orval drift nor a changed filename proves parity.
MIRRORS = (
    ('HumanName', 'humanName', {'MAX': 'HUMAN_NAME_MAX'}),
    ('TextLimit', 'textLimits', {'LONG_TEXT': 'LONG_TEXT_MAX', 'NAME': 'NAME_MAX',
                                 'DESCRIPTION': 'DESCRIPTION_MAX'}),
)


def mirror_checks(base, head, changed):
    def values(rev, php, ts):
        def constants(path, prefix):
            return {key: int(value) for key, value in re.findall(
                rf'(?m)^\s*{prefix}\s+(\w+)\s*=\s*([0-9](?:_?[0-9])*)\s*;', show(rev, path))}
        return constants(php, r'public\s+const(?:\s+int)?'), constants(ts, r'export\s+const')

    for php_name, ts_name, keys in MIRRORS:
        php = f'src/src/Shared/Validator/{php_name}.php'
        ts = f'frontend/src/lib/{ts_name}.ts'
        if changed.isdisjoint((php, ts)):
            continue
        left, right = values(head, php, ts)
        old_left, old_right = values(base, php, ts)
        for key, mirror in keys.items():
            pair = left.get(key), right.get(mirror)
            if pair[0] == pair[1] or pair == (old_left.get(key), old_right.get(mirror)):
                continue
            print(f'⚠️ Ověřit shodu limitů {php}:{key} = {left.get(key, "nezjištěno")} a '
                  f'{ts}:{mirror} = {right.get(mirror, "nezjištěno")} (contract).')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('base', nargs='?')
    ap.add_argument('head', nargs='?')
    ap.add_argument('--mr', type=int)
    ap.add_argument('--pipeline', type=int)
    ap.add_argument('--since', help='head SHA of the previous review round: check only the commits after it')
    ap.add_argument('--suggest', action='store_true', help='print JSON menu hints only, using local commits')
    args = ap.parse_args()
    if args.suggest and (args.mr or args.pipeline or not (args.base and args.head)):
        ap.error('--suggest requires local base and head only')
    os.chdir(run('git', 'rev-parse', '--show-toplevel').strip())
    if args.mr:
        run('git', 'fetch', '-q', 'origin', check=False)
        misses = subprocess.Popen([sys.executable, '-I', os.path.join(os.path.dirname(__file__), 'misses.py')], text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        base, head, pipeline = mr_context(args.mr)
        print(misses.communicate()[0].strip())
        if misses.returncode:
            INCOMPLETE.append(f'zmeškané chyby (misses.py skončil kódem {misses.returncode})')
    elif args.base and args.head:
        base, head, pipeline = args.base, args.head, args.pipeline
    else:
        ap.print_usage(sys.stderr)
        sys.exit(2)
    for sha in (base, head):
        if not has_commit(sha):
            if args.suggest:
                ap.error(f'unknown local commit {sha}')
            run('git', 'fetch', '-q', 'origin', check=False)
            if not has_commit(sha):
                print(f'preflight: unknown commit {sha}', file=sys.stderr)
                sys.exit(2)
    base = run('git', 'rev-parse', base).strip()
    head = run('git', 'rev-parse', head).strip()
    if args.since:
        since = run('git', 'rev-parse', '--verify', '-q', f'{args.since}^{{commit}}', check=False).strip()
        if args.suggest:
            if since and is_ancestor(since, head) and is_ancestor(base, since):
                base = since
        elif not since:
            print(f'ℹ️ Kolo 2+: commit {args.since[:9]} z minulého review neznám → review celé větve.')
        elif since == head:
            print(f'ℹ️ Kolo 2+: od {since[:9]} žádné nové commity.')
            return
        elif is_ancestor(since, head) and is_ancestor(base, since):
            n = run('git', 'rev-list', '--count', f'{since}..{head}').strip()
            print(f'ℹ️ Kolo 2+: jen nové commity {since[:9]}..{head[:9]} ({n}); kontroly i review běží na nich.')
            base = since
        else:
            why = ('rebase / force-push' if not is_ancestor(since, head)
                   else 'merge cíle nebo rodičovského MR')  # the review base moved past the old head
            print(f'ℹ️ Kolo 2+: od {since[:9]} {why} → review celé větve {base[:9]}..{head[:9]}.')

    if args.suggest:
        suggest_menu(base, head)
        return

    renamed_from = set()
    changes = []  # (status letter, path at head)
    for line in run('git', 'diff', '--name-status', '-M', base, head).splitlines():
        parts = line.split('\t')
        if parts[0].startswith('R'):
            renamed_from.add(parts[1])
        changes.append((parts[0][0], parts[-1]))
    paths = [p for s, p in changes if s != 'D']

    # Areas
    def count(pred):
        return sum(1 for _, p in changes if pred(p))
    areas = [
        ('BE kód', count(lambda p: p.startswith('src/src/'))),
        ('BE testy', count(lambda p: p.startswith('src/tests/'))),
        ('migrace', count(lambda p: p.startswith('src/migrations/'))),
        ('překlady BE', count(lambda p: p.startswith('src/translations/'))),
        ('FE kód', count(lambda p: p.startswith('frontend/src/') and not FE_TEST.search(p)
                         and not p.startswith('frontend/src/api/generated/'))),
        ('FE testy', count(lambda p: p.startswith('frontend/') and FE_TEST.search(p))),
        ('generovaný klient', count(lambda p: p.startswith('frontend/src/api/generated/'))),
        ('locales', count(lambda p: p.startswith('frontend/public/locales/'))),
        ('i18n-additions', count(lambda p: p.startswith('frontend/scripts/i18n-additions/'))),
        ('závislosti', count(lambda p: p in ('src/composer.json', 'src/composer.lock',
                                             'frontend/package.json', 'frontend/package-lock.json'))),
        ('CI', count(lambda p: p == '.gitlab-ci.yml' or p.startswith('.gitlab/ci/'))),
        ('docs', count(lambda p: p.startswith('docs/') or p.endswith('README.md'))),
        ('infra', count(lambda p: is_infra(p) and not p.startswith('.gitlab'))),
    ]
    stat = run('git', 'diff', '--shortstat', base, head).strip()
    stat_w = run('git', 'diff', '-w', '--shortstat', base, head).strip()
    print(f"Oblasti: {' · '.join(f'{n} {c}' for n, c in areas if c)} — {stat}")
    if stat_w != stat:
        print(f'ℹ️ Bez změn whitespace: {stat_w}. Pro YAML a Makefile čti plný diff.')
    be_touched = any(c for n, c in areas[:3] if c)
    fe_touched = any(c for n, c in areas[4:6] if c)

    # BE classes vs tests by name (rules 2 + 4 of scripts/affected-php-tests.sh)
    tests_head = run('git', 'ls-tree', '-r', '--name-only', head, '--', 'src/tests/').split()
    changed = set(paths)
    mirror_checks(base, head, {p for _, p in changes} | renamed_from)
    no_test, stale_test = [], []
    for p in paths:
        if not (p.startswith('src/src/') and p.endswith('.php')) or re.search(r'/(Dto|Exception|Enum)/|Interface\.php$|/Kernel\.php$', p):
            continue
        rel = p[len('src/src/'):-len('.php')]
        d, c = rel.rsplit('/', 1) if '/' in rel else ('', rel)
        module = rel.split('/', 1)[0]
        stem = ROLE_SUFFIX.sub('', c) or c
        hits = [t for t in tests_head
                if (t.rsplit('/', 1)[0] == f'src/tests/{d}' and t.rsplit('/', 1)[1].startswith(c))
                or (t.startswith(f'src/tests/Integration/{module}/') and t.rsplit('/', 1)[1].startswith(stem))]
        hits = [t for t in hits if t.endswith('Test.php')]
        if not hits:
            no_test.append(rel)
        elif not changed.intersection(hits):
            stale_test.append(rel)
    if no_test:
        print(f'⚠️ BE třídy bez testu podle jména ({len(no_test)}): {short_list(no_test)}')
    if stale_test:
        print(f'ℹ️ BE třídy, jejichž test se v MR nezměnil ({len(stale_test)}): {short_list(stale_test)}')

    # FE modules vs colocated tests
    fe_files_head = run('git', 'ls-tree', '-r', '--name-only', head, '--', 'frontend/src/').split()
    fe_no_test, fe_stale = [], []
    for p in paths:
        if not re.search(r'\.tsx?$', p) or FE_TEST.search(p) or p.endswith('.d.ts') \
                or not p.startswith('frontend/src/') or p.startswith(('frontend/src/api/generated/', 'frontend/src/test/')):
            continue
        prefix = p.rsplit('.', 1)[0] + '.'
        hits = [t for t in fe_files_head if t.startswith(prefix) and FE_TEST.search(t)]
        name = p[len('frontend/src/'):]
        if not hits:
            fe_no_test.append(name)
        elif not changed.intersection(hits):
            fe_stale.append(name)
    # react-frontend-developer: unit-test hooks, Zod schemas, mappers; components are tested via their page
    fe_logic = [n for n in fe_no_test if re.search(r'^(api|lib)/|/use[A-Z]\w*\.tsx?$|Schemas?\.ts$|[Mm]apper\.ts$', n)]
    fe_ui = [n for n in fe_no_test if n not in fe_logic]
    if fe_logic:
        print(f'⚠️ FE logika bez unit testu ({len(fe_logic)}): {short_list(fe_logic)}')
    if fe_ui:
        print(f'ℹ️ FE komponenty bez colocated testu, test může být na stránce ({len(fe_ui)}): {short_list(fe_ui)}')
    if fe_stale:
        print(f'ℹ️ FE moduly, jejichž colocated test se nezměnil ({len(fe_stale)}): {short_list(fe_stale)}')

    # PHPStan baseline: sum of `count:` over all ignored errors
    if 'src/phpstan-baseline.neon' in changed:
        def baseline_total(rev):
            return sum(int(n) for n in re.findall(r'count:\s*(\d+)', show(rev, 'src/phpstan-baseline.neon')))
        grow = baseline_total(head) - baseline_total(base)
        if grow > 0:
            print(f'❌ phpstan-baseline narostl o {grow} chyb (CLAUDE.md: baseline nikdy potichu nezvětšovat)')
        else:
            print(f'ℹ️ phpstan-baseline změněn ({grow:+d} chyb)')
    if 'CHANGELOG.md' in changed:
        print('❌ CHANGELOG.md ručně upraven (jen `make changelog` při release)')

    # Translation key parity: keys added by this change, per locale
    groups = {}
    for p in paths:
        m = re.match(r'(src/translations/.+)\.(cs|en|de|it|pl)\.ya?ml$', p) \
            or re.match(r'frontend/public/locales/(cs|en|de|it|pl)/(.+\.json)$', p)
        if not m:
            continue
        if p.startswith('src/'):
            ext = p.rsplit('.', 1)[1]
            groups[(m.group(1), ext)] = [f'{m.group(1)}.{lc}.{ext}' for lc in LOCALES]
        else:
            groups[(m.group(2), 'json')] = [f'frontend/public/locales/{lc}/{m.group(2)}' for lc in LOCALES]
    missing_hard, missing_soft, english, new_total = [], [], {}, 0
    gaps_before = len(INCOMPLETE)
    for (name, ext), files in sorted(groups.items()):
        at_head, at_base = ({lc: parse_values(show(rev, f), ext == 'json', f'{f} @ {rev[:9]}') for lc, f in zip(LOCALES, files)}
                            for rev in (head, base))
        head_keys = {lc: stems(values) for lc, values in at_head.items()}
        base_keys = set().union(*map(stems, at_base.values()))
        new = set().union(*head_keys.values()) - base_keys
        new_total += len(new)
        short = name.rsplit('/', 1)[-1].replace('.json', '')
        for key in sorted(new):
            hard = [lc for lc in HARD_LOCALES if key not in head_keys[lc]]
            soft = [lc for lc in LOCALES if lc not in HARD_LOCALES and key not in head_keys[lc]]
            if hard:
                missing_hard.append(f"{short}:{key} ({'/'.join(hard)})")
            if soft:
                missing_soft.append(f"{short}:{key} ({'/'.join(soft)})")
        for key, text in at_head['en'].items():  # !554 miss: three keys left in English in de/it/pl
            same = [lc for lc in LOCALES if lc != 'en' and at_head[lc].get(key) == text != at_base[lc].get(key)]
            if same and is_phrase(text):
                english[f'{short}:{key}'] = f"{short}:{key} ({'/'.join(same)})"  # YAML and its generated JSON: once
    if groups:
        unread = len(INCOMPLETE) > gaps_before
        mark = '❌' if missing_hard else '⚠️' if unread else '✅'
        print(f'{mark} Překlady: {new_total} nových klíčů v {len(groups)} souborech'
              + (f'; chybí cs/en: {short_list(missing_hard)}' if missing_hard else '; neúplné, viz konec' if unread else '; cs + en kompletní'))
        if missing_soft:
            print(f'ℹ️ Chybí de/it/pl ({len(missing_soft)}): {short_list(missing_soft)}')
    if english:
        print(f'⚠️ Překlad shodný s angličtinou ({len(english)}): {short_list(english.values())}')
    if (orphans := orphaned_keys(base, head)):
        print(f'⚠️ Překlady, které po této změně nikdo nepoužívá ({len(orphans)}): {short_list(orphans)} '
              f'(smazat ve zdroji: src/translations nebo frontend/scripts/i18n-additions)')

    # Migrations: down() keeps its rollback SQL, minus the stray CREATE SCHEMA public line
    for s, p in changes:
        if s == 'A' and re.match(r'src/migrations/Version\d+\.php$', p):
            body = show(head, p)
            down = body.split('function down(', 1)[1] if 'function down(' in body else ''
            down = down.split('public function', 1)[0]
            name = p.rsplit('/', 1)[1]
            if not down:
                print(f'⚠️ {name}: chybí down()')
            elif 'CREATE SCHEMA public' in down:
                print(f'❌ {name}: down() obsahuje `CREATE SCHEMA public` (smazat jen tento řádek)')
            elif 'addSql(' not in down and 'throw' not in down:
                print(f'⚠️ {name}: down() bez rollback SQL')

    # New dependencies (the licence gate runs only on master/tags)
    for path, prod, dev in (('src/composer.json', 'require', 'require-dev'),
                            ('frontend/package.json', 'dependencies', 'devDependencies')):
        if path not in changed:
            continue
        def section(rev, key):
            try:
                return set((json.loads(show(rev, path) or '{}').get(key) or {}).keys())
            except ValueError:
                return set()
        added_prod = sorted(section(head, prod) - section(base, prod))
        added_dev = sorted(section(head, dev) - section(base, dev))
        if added_prod:
            print(f'⚠️ Nová distribuovaná závislost ({path}): {short_list(added_prod)}. Licence gate běží až '
                  f'na masteru, ověř `conf/licenses/allowlist.json`.')
        if added_dev:
            print(f'ℹ️ Nová dev závislost ({path}): {short_list(added_dev)}')

    # Leftovers on added lines
    hits = {}
    for sign, path, line_no, text in diff_lines(base, head, 'frontend/src', 'src/src', 'src/tests'):
        for pred, pattern, label in LEFTOVERS:
            if sign == '+' and pred(path) and pattern.search(text):
                hits.setdefault(label, []).append(f'{path}:{line_no}')
    for label, where in hits.items():
        print(f'⚠️ {label} v přidaných řádcích ({len(where)}): {short_list(where)}')
    weak_colours(base, head)

    # !492 miss: "every detail page" requirement, the one page the MR never touched went unreviewed.
    # A change that touches many files of one kind (…DetailPage.tsx, …Provider.php) lists the
    # siblings it left untouched: the reviewer checks each against the requirement.
    def kind(path):
        name = path.rsplit('/', 1)[-1]
        m = re.match(r'(?:[A-Z][a-z0-9]*)+?((?:[A-Z][a-z0-9]+){1,2})\.(tsx|php)$', name)
        if not m or FE_TEST.search(path) or not path.startswith(('frontend/src/pages/', 'src/src/')):
            return None
        word = m.group(1) if m.group(2) == 'tsx' else re.findall(r'[A-Z][a-z0-9]+', m.group(1))[-1]
        return (path.split('/', 1)[0], word, m.group(2))
    groups = {}
    for p in paths:
        if (k := kind(p)):
            groups.setdefault(k, set()).add(p)
    all_head = run('git', 'ls-tree', '-r', '--name-only', head, '--', 'frontend/src/pages/', 'src/src/').split()
    for k, touched in sorted(groups.items()):
        siblings = {f for f in all_head if kind(f) == k} - touched
        if len(touched) >= SIBLING_MIN and siblings and len(siblings) <= len(touched):
            names = sorted(f.rsplit('/', 1)[-1] for f in siblings)
            print(f'⚠️ Změněno {len(touched)} souborů *{k[1]}.{k[2]}, beze změny zůstalo {len(siblings)}: '
                  f'{", ".join(names) if len(names) <= 15 else short_list(names)} — týká se jich požadavek „všude“? (zobrazení jen za podmínkou se nepočítá)')

    gen = [p for _, p in changes if p.startswith('frontend/src/api/generated/')]
    if gen and not any(p.startswith('src/src/') for _, p in changes):
        print(f'⚠️ Generovaný klient změněn ({len(gen)} souborů) bez změny BE: přegenerováno proti jiné '
              f'spec, nebo ruční úprava? (CI `drift:orval`)')

    pipeline_report(pipeline, head, be_touched, fe_touched)


if __name__ == '__main__':
    main()
    if INCOMPLETE:
        print('⚠️ Preflight neúplný, patří do Nepokryto: ' + '; '.join(dict.fromkeys(INCOMPLETE)))
