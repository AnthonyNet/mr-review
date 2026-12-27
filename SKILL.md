---
name: mr-review
description: Review a CyberScore GitLab merge request or branch, its requirements and earlier comments, using configurable depth and frontend, backend or infrastructure scope. Offers targeted checks for tenant access, API contracts, regressions, tests and failure handling. Supports automated browser verification, UX, accessibility, design, CSS and React performance checks, a manual test guide and browser handoff. Use for MR analysis, code review or comparison of reviews. Not for React code outside a CyberScore merge request (react-code-review).
---

# mr-review

Read MR + comments + issue → run the level's reviewers in parallel → print one copyable Czech markdown report. The level drives the whole run: reviewers, ledger, verification, output length.

## Arguments

| Arg | Meaning |
|---|---|
| `<MR>` | `…/merge_requests/<iid>`, `!<iid>`, `<iid>`, or a branch (no MR → skip the MR/comment steps) |
| level | `low` / `medium` / `high` / `xhigh` / `max`, default `high` — the profile below |
| `cr` / `sp` / `both` | override the profile's reviewers: `code-review` / domain reviewer(s) / both; the rest stays per level |
| `fe` / `be` / `infra` | Restrict review to `frontend/`, `src/` or infra paths (see `is_infra` in preflight.py). Default is the entire range. Name excluded areas in Nepokryto. |
| `tenant` `contract` `impact` `business` `migration` `dbperf` `worker` `state` `consistency` `i18n` `ops` | Optional CyberScore checks in the existing reviewer. `ops` deepens infra checks, `infra` restricts scope. [Methods](specialists.md) |
| `errors` `coverage` `types` `comments` `simplify` `quality` | Optional [specialist methods](specialists.md), local with optional PR Review Toolkit guidance. `coverage` evaluates assertions, `test` writes manual steps. |
| `test` | append `## 🧪 Jak ručně otestovat` (numbered browser steps, URL, data to prepare). Every URL is a full SPA URL with the locale prefix (`https://react.php.local/cs/<segment>/<uuid>` — without `/cs/` the SPA bounces to the welcome page, which looks like a logout); records are real uuids from the local DB; a page with no local data says what to seed instead of a placeholder URL |
| `mbt` | implies `test`; after the report, invoke Skill `manual-browser-test` with that section as the scenario (prepares the browser and hands over one checkpoint) |
| `ux` / `a11y` / `design` / `react` | deeper FE checks in the existing reviewer. `design` includes `css`, `react` includes `composition`. Both narrower flags remain available. See [Optional FE checks](optional-fe-checks.md). |
| `browser` | separate automated FE verification agent before report, see [browser.md](browser.md). Independent of `test` and `mbt`. |
| `pt` | add a `ponytail-review` reviewer (partial file `-pt.md`): `general-purpose` Agent in the background, prompt = "Invoke Skill `ponytail:ponytail-review` on `<base>..<head>`, write in Czech, tag [test]/[kód]/[?], cite lines at HEAD" + the brief |

Only `<MR>` given → follow [menu.md](menu.md) before step 1. One Czech dialog, up to four questions. A branch runs the step-1 epic check first. With any other arg skip the dialog. Optional checks require explicit selection or arguments at every level. Normalize duplicates. Ignore incompatible flags with a reason in the header, never expand scope. Without FE ignore `ux a11y design css react composition browser test mbt`. Preserve `pt`.

## Examples for the user

Explain the result in Czech when helping with invocation:

- `/mr-review 537 high` — běžné důkladné review, bez nových doplňků.
- `/mr-review 537 high fe ux css` — jen frontend, navíc podrobnější UX a kontrola Tailwind/CSS v kódu.
- `/mr-review 537 medium fe a11y test` — kontrola přístupnosti a vypsaný návod, prohlížeč se nepřipravuje.
- `/mr-review 537 high fe ux a11y mbt` — po review připraví i konkrétní ruční test a počká na tvoje hodnocení.
- `/mr-review 537 high fe composition` — navíc posoudí návrh React komponent, bez automatického refaktoru.
- `/mr-review 537 high fe ux a11y design react browser` — kompletní FE kontroly včetně automatického ověření.

- `/mr-review 537 high be tenant contract coverage errors` — backend, oprávnění, shoda API, testy a zpracování chyb.
- `/mr-review 537 xhigh migration dbperf impact` — migrace, výkon dotazů a dopad na ostatní moduly.
- `/mr-review 537 high fe state impact a11y` — cache, dopady změn a přístupnost.
- `/mr-review 537 medium infra ops` — jen infrastruktura, navíc dopady na nasazení.
- `/mr-review 537 high simplify pt` — návrhy zjednodušení a nezávislé Ponytail review.

## Profiles

| Level | Reviewers | Ledger | Verification | Output |
|---|---|---|---|---|
| `low` | `code-review low` (1 pass, ≤4) | light | none: reviewer findings print as `[?]` | compact |
| `medium` | `code-review medium` (= high recipe) | full | spot-check 🔴/🟠 | full report |
| `high` | `code-review high` + one domain reviewer, checklists of all touched areas | full | spot-check 🔴/🟠 | Srovnání |
| `xhigh` | `code-review xhigh` + one domain reviewer per in-scope area (FE, BE, infra) | full | spot-check + failing tests for 🔴/🟠 where feasible | Srovnání |
| `max` | as `xhigh` with `code-review max` + one refuter per 🔴 | full | as `xhigh` + refuters | Srovnání + offer the manual full-suite jobs |

`xhigh`/`max`: read `xhigh-max.md` (this directory) before step 2. `sp`/`both` at `low`/`medium` = one domain reviewer. One reviewer → print its report; more → partial reports go to files and only the merged Srovnání is printed. Formats: `review-format.md` (`low` → § Kompaktní, merged → § Srovnání).

## Steps

1. **Context.** Append `2>/dev/null` to every `glab` / `git fetch` (SSH banner on stderr). Shell vars don't survive between Bash calls — compute SHAs in the call that uses them.
   - **Branch argument → open MRs into it first:** `glab mr list --target-branch <branch> 2>/dev/null`. Any listed (an epic branch) → stop before any other step, list them (`!iid title ← source`) and ask which one to review; review the branch itself only when the user says so (its MR into master does not exist yet). A branch that is itself the source of an open MR → use that MR's iid instead.
   - **Round 2+ first:** `cat ~/.claude/mr-reviews/<iid or branch>.md 2>/dev/null` (branch: `/` → `-`, e.g. `feat-627-table-text-level.md`). A state file → read `rounds.md` (this directory) now, before the preflight, and follow it; an earlier review found later in the comments or the MR description → read it then.
   - **Round number** `<n>`, fixed here and used by every report title (`# <n>. kolo Code review …`, review-format.md) and the state file: the state's round + 1; no state → 1 + the earlier review rounds in the comments and the description (none → 1).
   - **Preflight:** Run `python3 -I ~/.claude/skills/mr-review/preflight.py --mr <iid>` or, for a branch without MR, `python3 -I ~/.claude/skills/mr-review/preflight.py $(git merge-base origin/master origin/<branch>) origin/<branch>`. Append `--since <previous head SHA>` only for eligible `low`/`medium` deltas per `rounds.md`. Its base..head is the review range (it narrows the range only when the whole of another open MR is contained, say so in the header) and both ends are fixed commits: use these SHAs everywhere below, never `origin/<branch>`, which moves with the next fetch. Its last line „Preflight neúplný“ → each item goes to Nepokryto; its lines are facts reviewers don't re-derive.
   - `glab mr view <iid> -F json 2>/dev/null | jq -c '{state, labels, milestone: .milestone.title, reviewers: [.reviewers[]?.username]}'` (never the full JSON); `git log --format='%h %cI %s' <base>..<head>`.
   - **Light ledger (`low`):** the description (`glab mr view <iid>`) + the newest review thread: `glab api "projects/:id/merge_requests/<iid>/discussions?per_page=100" --paginate 2>/dev/null | jq -rs --arg a <MR author> '[add[] | select(.notes[0].system | not) | select(.notes[0].author.username != $a) | select((.notes[0].body | length) > 400)] | last | .notes[]? | "--- \(.author.username) \(.created_at)\n\(.body)"'`. Requirements = the description.
   - **Full ledger (`medium`+):** the description (`glab mr view <iid>`) and **all** comments: `glab api "projects/:id/merge_requests/<iid>/notes?per_page=100&sort=asc" --paginate | jq -r '.[] | select(.system | not) | "--- \(.author.username) \(.created_at)\n\(.body)"'` (`glab … --comments` shows only the first 20, so read issues and referenced MRs the same way, `projects/:id/issues/<n>/notes`); the issue (`/work_items/<n>` or `#<n>` in the description, else from the branch name) via `glab issue view <n>` and its notes, its child issues if it is an epic, then every issue and MR on the preflight `Odkazy:` line (depth 1: named in the MR, its comments or its main issues) via `glab issue view <n>` / `glab mr view <n>` and their notes, read whole — never cut with `head` — keeping only what decides scope (D/R items, requirements, overlaps); an unread ref goes to Nepokryto; memories naming the MR or issue. Requirements = *Očekávané chování* / acceptance criteria / the *Chci:* list + scope changes agreed in comments. Description still the empty template → the author's first substantial comment. Labels/milestone from the MR, else the issue (say which).
   - Build the lists, each item with its source (`MR komentář <datum>`, `popis MR`, `#<n> Rozhodnuto`, …):
     - **The MR description counts as a comment:** search it with the same phrases as the comments, at every level — a pasted review (a `# Code review` / `# Srovnání review` heading — optionally after `<n>. kolo ` — or numbered 🔴/🟠/❓/🟡/⚪ findings) is an earlier round (→ `rounds.md`), „opraveno“ / ✅ next to a finding is a P item, the D/R phrases below are D/R items.
     - **P/B** (earlier rounds only): per `rounds.md`.
     - **D — mimo rozsah:** „Mimo rozsah“, „follow-up“, „patří do #n“, „odloženo“, „vědomě přijato“, „nehlásí se“, an author reply „nech“ / „issue #n“ to a finding, topics of referenced issues labelled `Waiting for info`; each names its target issue or reason.
       MR target ≠ `master` and `~/.claude/mr-reviews/<target branch, / → ->.md` exists → each of its `Nálezy` is a D item „nahlášeno na epic větvi (<state file>)“: code in the target branch, not in this diff. A finding in this MR whose root cause is one of them names it („příčina: epic 🟠1“) instead of re-reporting it.
     - **R — rozhodnuto:** „Rozhodnuto …“, struck-through or „Zrušeno“ requirements (`~~…~~`, „není potřeba“), accepted answers to ❓. A withdrawn requirement is not a requirement; a B item matching D/R is ⏸ (with its target), never ❌.
   - **Scope and checklists.** At the final preflight range use `git diff --name-only --no-renames <base> <head>` and `Oblasti`. Restrict every reviewer, preflight finding and follow-up to the requested area. `src/` → `checklist-be.md`, `frontend/` → `checklist-fe.md`. For infra trace the changed job/config to its consumers and check paths, defaults and execution conditions. Use the CyberScore CI/operations role, inspect whitespace-sensitive diffs without `-w`. Include all remaining paths in full review with applicable project docs. Assign otherwise unowned files to the general reviewer or one domain reviewer. For docs-only use one project domain role when a domain reviewer is due. No FE commands for other areas. If requested area is empty, state that, leave history untouched and stop.
   - **Specialists.** Only for selected flags in the two specialist rows above, read [specialists.md](specialists.md). Record selected methods, owners, sources and expected evidence in the packet. Add only the assigned briefs to each existing reviewer. Preserve `cr`/`sp`/`both` and all level limits. No extra agents for these checks.
   - **Optional FE checks:** if selected and FE is in scope, read [optional-fe-checks.md](optional-fe-checks.md). For design resolve the matching reference before dispatch. Record selected checks, source paths and required coverage in the packet; none selected → do not load the extension reference or its skills.
   - **Packet + worktree:** preserve prior rounds on the same SHA. On collision use one free suffix (`-2`, `-3`, …) before `.md` for packet, report and partials, and record the actual paths in state. By default write `~/.claude/mr-reviews/<iid or branch>/<short SHA>-packet.md` (round `<n>`, in-scope paths and excluded areas, preflight output, commits, requirements amended by R, D/R and P/B with sources, checklist paths; leave out tokens, passwords, cookies, `Authorization` headers and personal data quoted in comments, job logs or console output: write „[vynecháno]“ and link the source), then `cat ~/.claude/skills/mr-review/review-rules.md >> <packet>`. `git worktree add --detach <scratchpad>/review-<short SHA> <head> 2>/dev/null` (use a fresh unique path on collision, record ownership).

   - **Optional FE routing:** attach only the selected static extension brief from `optional-fe-checks.md` to the existing FE/domain reviewer; if none runs, attach it to `code-review`. Only `browser` adds a verification agent. Keep profile and reviewer overrides unchanged. In a combined FE/BE review the extensions apply only to FE files.

2. **Launch every reviewer in one message**, in the background, each with this **brief:** "Read `<packet>` first — requirements, D/R, P/B, review rules, preflight and pipeline are there; don't call `glab`. Review only the packet scope at `<base>..<head>`. Apply your assigned specialist checks and record limits. Code at HEAD is in `<worktree>`: Read and Grep there; `git` only for history and `git diff <base>..<head>` (use `-w` only for whitespace-insensitive files). Answer the questions of `<checklist paths>` for the changed files; a finding that matches an item names it. The pipeline is green on HEAD → don't rerun lint, typecheck, affected tests, build, phpstan, cs-fixer or unit tests; run a check only to make a finding `[test]`, and code of the MR only as `~/.claude/skills/mr-review/run-code.md` says." Drop the pipeline sentence when it didn't run on HEAD or failed.
   - **Browser** (only explicit `browser` with FE): launch per [browser.md](browser.md) with its own brief instead of the code reviewer brief. Count it for merging, never for profile selection. Wait for completion before final report or mbt.
   - **`code-review`:** Skill `code-review` (the built-in one, not `code-review:code-review`; it forks in the background), args `<level> --max-findings default --include-nits --include-pre-existing <head>` — level **first** and `--max-findings` on every run (both are sticky; after the target the level is swallowed); without the two `--include-…` flags every level below `max` drops ⚪ and older bugs, leave them out only at `low` (its ≤4 findings are for the important ones) — then the brief and "Output format: ~/.claude/skills/mr-review/review-format.md (§ Kompaktní at `low`). Cite file lines at HEAD. Verify the P/B items from the packet."
   - **Domain reviewer:** `cyberscore-reviewer` Agent, `run_in_background: true`, `effort: <level>`; prompt = the brief + "Area: <React / Symfony / CI and operations / combined as applicable>. Report format: `~/.claude/skills/mr-review/review-format.md`. Report path: `~/.claude/mr-reviews/<iid or branch>/<short SHA>-<sp|fe|be|infra>.md`." No other reviewer runs (`sp`) → add "You are the only reviewer." Its method is in `agents/cyberscore-reviewer.md`; it saves the partial itself and replies with the counts. Agent type unknown (not linked into `~/.claude/agents/`) → `general-purpose` with "Follow `~/.claude/skills/mr-review/agents/cyberscore-reviewer.md`." before the brief. Pipeline missing or red on HEAD → include only the applicable parts of "Run eslint, tsc and the tests of the touched folders exactly as `~/.claude/skills/mr-review/run-code.md` says, never on the host; for BE say tests weren't run."
3. **While waiting**, print `## Analýza MR !<iid>`: state/labels/milestone/reviewers, the preflight output verbatim, what the MR does, one bullet per comment thread, commits since the last review, the D/R ledger (one line per item with its source) — the user corrects it before the results arrive. `low`: preflight output and ledger only.
4. **Each result, as it arrives:**
   - Selected specialist checks: one short Czech coverage line across all results naming methods, evidence, actual sources and limitations. Merge overlaps with FE, base and preflight findings. Never label unselected options as missing. Scope-filter before numbering. A suggestion or an unverified preflight warning alone cannot block merge.
   - Optional FE checks: include one Czech coverage line in the report (selected checks, reviewed surfaces, code/browser evidence and limits). Deduplicate overlapping findings. Unselected extensions are not missing required coverage; never claim an automated or visual check that did not run.
   - A finding about a D/R topic → one line in `🧭 Rozhodnuto / mimo rozsah` with its source — unless the code contradicts an R decision.
   - `medium`+: spot-check every 🔴/🟠 at the reviewed SHA (`git show <head>:<path> | sed -n '<a>,<b>p'`, never the local working tree); fix or flag wrong lines; for a proposed fix grep the readers of the value it changes (`git grep -n <symbol> <head>`) — a missed side effect goes to **Oprava** or makes the finding ❓. `low`: no check, every reviewer finding is `[?]`.
   - Preflight ❌ lines (missing cs/en key, grown baseline, `CREATE SCHEMA public` in `down()`, leftovers) are numbered findings `[kód]`; ⚠️ ones only once a reviewer or you confirm them; „MR CI nespouští“ → Nepokryto.
   - `code-review` reports another level than requested → header `**úroveň** <reported> (vyžádáno <requested>)`.
   - One reviewer: print its report in one four-backtick fence (the user pastes it into GitLab) and save the same text to `~/.claude/mr-reviews/<iid or branch>/<short SHA>-report.md`. More: write each to `~/.claude/mr-reviews/<iid or branch>/<short SHA>-<cr|sp|fe|be|infra|pt|browser>.md` (exists → `-2`, `-3`, …; the domain reviewer already saved its own) and print only `<cr|sp|fe|be|infra|pt|browser> hotovo: N 🔴 · N 🟠 · N ❓ · N 🟡 · N ⚪ → <path>`.
   - Before the final report: `git fetch -q origin && git rev-parse origin/<branch>` differs from `<head>` → keep reviewing `<head>` and say in the header that newer commits are not covered.
5. **More than one reviewer:** print the merged report in a four-backtick fence and save it as `<short SHA>-report.md` next to the partials: header + verdict, Shoda, `Kdo co našel`, every deduplicated finding with **Oprava / Proč / Rozhodnout** (check fix snippets against the reviewed SHA), `✅ Před merge` ordered by recommendation, Nepokryto, `🚦 Ready to master?`.
6. **Finish:** After all agents finish remove only the worktree created here with `git worktree remove <worktree>`. Preserve and report unexpected modifications. Overwrite the state file `~/.claude/mr-reviews/<iid or branch>.md` — R<n> = the round number from step 1, every numbered finding as printed. Carry open out-of-scope items forward with original IDs and sources as unverified, never mark them fixed:
   ```markdown
   # !<iid> <title> — stav review
   R<n> · head <the head SHA: right side of the preflight's base..head> · <`date -u +%FT%TZ`> · <level> · master <✅/❌/⏳> · issue #<n> · packet <path> · report <path>
   Scope <all|fe|be|infra> · checks <completed flags or none> · skipped <flags or none>
   ## D/R
   - D1 <topic> — <source>
   ## P/B po R<n>
   - B1 <finding> (R<k>) — ✅ / ⚠️ / ❌ / ⏸
   ## Nálezy R<n>
   - 🟠1 `file:line` — <claim> → <fix in one line> `[kód]`
   ```
   The printed report always ends with `🚦 Ready to master?` (review-format.md): yes/no for merging into `master` with every blocker named; for it, check the MR head and Draft flag now (`glab mr view <iid> -F json 2>/dev/null | jq -r '"\(.sha) \(.draft) \(.target_branch)"'`) — a head newer than the reviewed SHA blocks.
   Then one line `Stav: <state file>, report: <report file> — teď můžeš dát /clear.` and the usual practical tip. `mbt` → instead of the /clear line, check out the MR head in the user's dev worktree only with a clean tree (else ask), then invoke Skill `manual-browser-test` with the `🧪 Jak ručně otestovat` section as the scenario. Never post to GitLab unless the user says so (`glab mr note <iid> -m "$(cat file)"`).

## Common mistakes

- `code-review` level after the target (`origin/<branch> high`) — it silently reran at the previous level (!438, !440).
- Diffing against `git merge-base origin/master`: an MR into an epic branch, or stacked on another MR (!484 on !483), pulls in commits reviewed elsewhere.
- Reviewing the epic branch when the task is its child MRs (#627: `feat/627-table-text-level` reviewed instead of !483–!500) — the branch-argument check in step 1 lists them first.
- Subagent output with only a title, JSON or a table row — expand it to **Oprava** + **Proč** in readable sentences before printing.
- zsh: `"$R:path"` applies the `:p`/`:f` history modifier — write `"${R}:path"`.
- Re-reporting a topic moved to a follow-up, or a withdrawn requirement (!475: 17 findings in six rounds circled one withdrawn rule — now #1098).

## Misses

`~/.claude/mr-reviews/misses.md` collects the bugs our review missed and someone else found. `preflight.py --mr` runs `misses.py`, which reads the notes on every MR we reviewed and appends a `## NÁVRH` section with each finding whose code our last review had already read. A finding without `file:line`, or one found outside GitLab, is added by hand. A review never reads it (it holds the answers a replay is testing).

„projdi misses“ → for each open `- [ ]`: open the note by its link, check the claim at our SHA and compare it with our report of that SHA. Then tick it and add one line under it, `Třída: … · Proč zmeškáno: … · Oprava skillu: …`, or `Není zmeškané: <reason>` (wrong claim, already in our report). Keep the heading, its link stops the note from being drafted again. A class that repeats → propose a skill change: prefer a deterministic `preflight.py` check over a new prompt rule, replay the entry's SHA after the change (`preflight.py <base> <sha>`) and keep the change only if it now catches the bug.

## Cost check

`python3 -I ~/.claude/skills/mr-review/cost.py ~/.claude/projects/<your CyberScore project dir, e.g. -home-<user>-www-cyberscore>` — tokens of every past run (main thread + subagents, input-token equivalents).
