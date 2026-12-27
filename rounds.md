# Round 2+

Read when `~/.claude/mr-reviews/<iid or branch>.md` exists, or the comments hold an earlier review. It replaces the round-1 ledger and P/B steps; the rest of SKILL.md stays.

## Scope before delta (applies with or without a state file)

Record scope and selected checks with each round. Only use `--since` and the no-new-commits shortcut when the last scope covers this request (same or previously `all`) and all requested checks were already covered. If scope changes from a partial review to another area or full review, a check is newly requested, or prior coverage cannot be established from state or report, run the full relevant range even at the same SHA. Say why. Keep the round number and ledger. Carry open items outside scope forward as unverified, separate from the current verdict. Only judge items in scope.

## With a state file

- **State:** round R<n>, reviewed head SHA, UTC time, level, issue, packet path, D/R, P/B, open findings of R<n>.
- **Only new notes**, our own pasted reports skipped:
  `glab api "projects/:id/merge_requests/<iid>/notes?per_page=100&sort=asc" --paginate 2>/dev/null | jq -r --arg t <state time> '.[] | select(.system | not) | select(.created_at > $t) | select(.body | test("^# ([0-9]+\\. kolo )?(Code review|Srovnání review)") | not) | "--- \(.author.username) \(.created_at)\n\(.body)"'`
  and the same for the issue (`projects/:id/issues/<n>/notes`). No output with a non-zero exit code of `glab` (`setopt pipefail` / `set -o pipefail`) means unread, not empty → Nepokryto. Every level also: `glab mr view <iid>` — the description counts as a note (SKILL.md step 1): a pasted review, „opraveno“ claims and D/R items not yet in the state; `medium`+ also issues newly referenced in the new notes.
- **Requirements** come from the state's packet, amended by new R items.
- **Range:** when delta is eligible, `low`/`medium` add `--since <the state's head SHA>` to the preflight; it reviews only the new commits, or says why the whole branch (rebase, merge of the target or of the parent MR). `high`+ review the whole branch.
- **Nothing new at `low`/`medium`** (preflight: no new commits, and no new notes) → no reviewers: print the state's round, SHA and open findings, say `/mr-review <iid> high` reviews the whole branch again, leave the state file as it is. New notes but no new commits → update D/R and P/B, print the P/B table, no reviewers.

## Without a state file (reviews posted before state files)

- The previous round = the newest review **of this MR** (a review of a stacked MR is sometimes posted here — its findings name the other MR's files). Posted reviews lack our header, so its SHA is the head at the note's time: `git rev-list -1 --before=<note created_at> <head>` (a `**Review @** <sha>` line wins when present). That SHA and the note's time act as the state; when delta is eligible, `low`/`medium` re-run the preflight with `--since <sha>` (after a rebase all committer dates postdate the review, and the preflight falls back to the whole branch).
- A review pasted into the MR description has no note time: its SHA is its `**Review @** <sha>` line; without one, review the whole branch (no `--since`) — the description's edit time is unknown.
- Dedupe findings across all review comments and the description (they reappear each round).

## P/B and header

- **B** = the previous round's findings the author did not claim fixed, plus older B items still ❌, each with its round. **P** = the author's „opraveno“ claims.
- **A fix our own review proposed** (the P item names our finding and the author took its **Oprava**) is checked independently, not by its tests alone: what does it leave in stored or computed state, next run and a year later? (!492: our `legacyUnseen` migration passed its tests and never wrote the entry back.)
- Status per item, checked in the new commits: ✅ platí / ⚠️ napůl — viz n / ❌ neplatí — viz n / ⏸ with its D/R target (a B item matching D/R is ⏸, never ❌). A claim with no commit since the previous SHA is ❌ unless a note explains it (then it is D/R).
- D/R: carry the state's ledger forward; add from the new notes with the round-1 phrases.
- Header: the title starts with `<n+1>. kolo` (review-format.md); with `--since`, the verdict line also says `rozsah: jen nové commity <since>..<head>`.
