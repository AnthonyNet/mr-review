"""Draft ~/.claude/mr-reviews/misses.md entries: code a colleague criticised that our last review had already read.

Usage, inside the CyberScore repo: python3 -I misses.py [<iid> …]   (no iid = every merge request we reviewed)
`preflight.py --mr` runs it, so it prints only counts: a review must not learn the answers.
Reads GitLab, never writes there. A finding without `file:line` is not drafted.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess
import sys

REVIEWS = Path.home() / '.claude/mr-reviews'
MISSES = REVIEWS / 'misses.md'  # outside the skill: internal data must not reach a repository
MRS = 'projects/:id/merge_requests'
PLACE = re.compile(r'([\w./-]+\.(?:tsx?|php|css|mjs|md|ya?ml|json|neon|sql|sh)):(\d+)')
SEVERITY = re.compile(r'Kritick\w+|Critical|Důležit\w+|Important|Drobn\w+|Minor')
# Titles of sections that praise, sum up an older round or list what nobody verified.
SKIP = re.compile(r'\W*(Silné|Co (je|se)|Neověřeno|Vyřazeno|Neposouzeno|Vědomě|Verdikt|Doporučení|Ověřen(o|í|é opravy)|Mimo|'
                  r'Stav (nálezů|připomínek)|Body z|Další kroky|Závěr|Spuštěno|Nepokryto|Odmítnuto|'
                  r'Strengths|Recommendations|Assessment|Declined)')
# A finding starts with a number, bold text or a small heading; its own "Oprava:" line does not start another one.
START = re.compile(r' ?(?:[-*]\s+)?(?!\*\*(?:Oprava|Proč|Návrh|Dopad))(?:\*\*|\d+[.)]\s|#{4,6}\s)')


def api(path):
    run = subprocess.run(['glab', 'api', path], capture_output=True, text=True)
    if run.returncode:
        sys.exit(f'⚠️ Zmeškané chyby: GitLab neodpověděl na {path}, nic nezapsáno')
    return json.loads(run.stdout)


def notes(iid):
    found, page = [], 1
    while batch := api(f'{MRS}/{iid}/notes?per_page=100&page={page}'):
        found += batch
        page += 1
        if len(batch) < 100:
            break
    return sorted(found, key=lambda note: note['created_at'])


@lru_cache(None)
def git(*args):
    run = subprocess.run(['git', *args], capture_output=True, text=True, errors='replace')
    return run.stdout if run.returncode == 0 else None


def findings(body):
    """[severity, text] of every finding in a note."""
    found, on, severity, item, strong = [], True, '', None, False
    for line in body.split('\n'):
        bold = re.fullmatch(r' ?\*\*([^*]+)\*\*:?\s*', line)
        # "**Minor**" is a section, "**Minor 1: …**" a finding.
        title = re.match(r'#{1,3}\s+(.+)', line) or (
            bold if bold and (not re.search(r'\d', bold[1]) or SKIP.match(bold[1])) else None)
        if title:
            named = SEVERITY.search(title[1])
            severity = named[0] if named else severity if bold else ''
            on, item = not SKIP.match(title[1]), None
        elif on and line.strip():
            start = START.match(line)
            if start or item is None or not strong and re.match(r' ?[-*]\s', line):
                item, strong = [severity, line], bool(start)
                found.append(item)
            else:
                item[1] += '\n' + line
    return found


def seen_at(ours, head, path, line):
    """(file, line) of the cited code in the commit we reviewed; None when it was not there yet."""
    file = next((f for f in git('ls-tree', '-r', '--name-only', '--full-tree', head).split('\n')
                 if f == path or f.endswith('/' + path)), None)
    if not file:
        return None
    text = next((t.strip() for t in git('show', f'{head}:{file}').split('\n')[line - 1:] if len(t.strip()) > 3), None)
    at = [n for n, t in enumerate((git('show', f'{ours}:{file}') or '').split('\n'), 1) if t.strip() == text]
    return (file, min(at, key=lambda n: abs(n - line))) if at else None


def drafts(iid, ours_too, known):
    """Markdown sections for one merge request and the commits missing in the local repo."""
    mr, sections, missing = None, [], set()
    reports = sorted((p.stat().st_mtime, sha[0], p.read_text()) for p in (REVIEWS / iid).glob('*-report*.md')
                     if (sha := re.match(r'[0-9a-f]{7,40}', p.name)))
    for note in notes(iid):
        who, when = note['author']['username'], datetime.fromisoformat(note['created_at'])
        before = [r for r in reports if r[0] < when.timestamp()]
        if note['system'] or who in ours_too or not before or str(note['id']) in known:
            continue
        mr = mr or api(f'{MRS}/{iid}')
        if who == mr['author']['username']:
            continue
        ours, inline = before[-1][1], note.get('position') or {}
        if inline.get('new_line'):
            cited = [['', re.sub(r'(?m)^#.*\n+', '', note['body']), inline['new_path'], inline['new_line']]]
        else:
            cited = [[severity, text, place[1], int(place[2])] for severity, text in findings(note['body'])
                     if (place := PLACE.search(text))]
        if not cited:
            continue
        span = re.search(r'[0-9a-f]{7,40}\.\.\.?([0-9a-f]{7,40})', note['body'])
        head = inline.get('head_sha') or (span[1] if span else next(
            (v['head_commit_sha'] for v in api(f'{MRS}/{iid}/versions') if datetime.fromisoformat(v['created_at']) <= when), ''))
        if gone := [sha for sha in (ours, head) if git('cat-file', '-e', f'{sha}^{{commit}}') is None]:
            missing.update(gone)
            continue
        lines = []
        for severity, text, path, line in cited:
            if not (place := seen_at(ours, head, path, line)):
                continue
            # Our report may have had the same finding or another one next to it: whoever completes the draft decides.
            name = re.escape(place[0].split('/')[-1])
            near = {n for r in before for n in re.findall(rf'{name}(?::|#L)(\d+)', r[2]) if abs(int(n) - place[1]) <= 10}
            claim = re.sub(r'^ ?(?:[-*]\s+)?(?:#+\s+)?(?:\*\*)?(?:\d+[.)]\s+)?', '', text.strip().split('\n')[0]).replace('**', '')
            lines.append(f'- [ ] `{place[0]}:{place[1]}`{f" ({severity})" if severity else ""}: '
                         + (claim if len(claim) <= 200 else claim[:200].rsplit(' ', 1)[0] + ' …')
                         + (f' · naše review psalo k řádku {", ".join(sorted(near, key=int))}' if near else ''))
        if lines:
            sections.append(f'\n## NÁVRH !{iid} · naše `{ours}` · {who} {when:%Y-%m-%d} · {mr["web_url"]}#note_{note["id"]}\n\n' + '\n'.join(lines) + '\n')
    return sections, missing


def main(iids):
    iids = iids or sorted({p.parent.name for p in REVIEWS.glob('*/*-report*.md') if p.parent.name.isdigit()}, key=int)
    known = set(re.findall(r'#note_(\d+)', MISSES.read_text() if MISSES.exists() else ''))
    # glab may run as a bot, the person's own account name is the first part of the git e-mail.
    ours_too = {api('user')['username'], (git('config', 'user.email') or '').strip().split('@')[0]}
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda iid: drafts(iid, ours_too, known), iids))
    text = ''.join(section for sections, _ in results for section in sections)
    if text:
        MISSES.parent.mkdir(exist_ok=True)
        with MISSES.open('a') as file:
            file.write(text)
    where = ', '.join(f'!{iid}' for iid, (sections, _) in zip(iids, results) if sections)
    gone = ', '.join(sorted(set().union(*(missing for _, missing in results))))
    print('ℹ️ Zmeškané chyby: ' + (f'nových návrhů {text.count("- [ ] ")} ({where}), dokončí je „projdi misses“' if text else 'nic nového')
          + (f'; neověřeno, v lokálním gitu chybí {gone}' if gone else ''))


if __name__ == '__main__':
    main(sys.argv[1:])
