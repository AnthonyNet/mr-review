# Automated browser verification

Only for explicit `browser` with FE in scope. Launch one background general-purpose Agent with Chrome DevTools MCP access, the packet, reviewed base and head SHAs, original project root, selected checks, design reference if available and this brief. If unavailable, record the blocker in Nepokryto and continue static review. Do not silently substitute mbt.

## Prepare

- Read packet, D/R, P/B, applicable FE checklist and report format. Choose changed journeys and affected consumers. Name the expected behavior and local test data before testing. Respect the current round's scope.
- Use an isolated tab/context and local disposable data. Prefer an existing verified build or project-supported isolated server in a separate disposable worktree at the exact SHA, with private ports and no shared writes. Check the actual server root/build revision and served app, including stale bundles. A checkout SHA alone cannot identify a running stack. Use a developer server only when already clean, matching and verifiable. Never switch branches, stash, reset shared data, replace a running service or change the user's browser state.
- If tools, dependencies, revision, authentication or data prevent an observation, give the specific limit. Never report skipped scenarios as successful. Use only safe, reversible actions on local fixtures. Avoid outbound submissions, real messages and destructive operations. Keep screenshots and traces local, redact sensitive data.

## Observe

1. **Lighthouse first.** On every changed page, and again in each state that shows new content (open dialog or panel, validation errors, empty list), run `lighthouse_audit` with `mode: "snapshot"` in the light and in the dark theme (`document.documentElement.dataset.theme = 'light'` or `'dark'` through `evaluate_script`). The default `navigation` mode reloads the page and loses the state. Check that the `URL:` line of the result is the page you meant. Use only its `accessibility` and `best-practices` audits. A failing node that the change added or restyled is a `[browser]` finding with the measured value, the other failing nodes are one line in Nepokryto. Lighthouse doesn't see hover and focus colours, icon contrast or keyboard behaviour, so steps 3 and 4 still apply.
2. Exercise the changed happy path and relevant loading, empty, validation, error, retry and success states. Include long Czech labels, narrow containers and boundary data where relevant. Check console and failed requests during the interaction.
3. For keyboard journeys use real Tab, Shift+Tab, Enter/Space and Escape. Record active element before, during and after closing. Inspect focus visibility, accessible tree, names, roles and error relationships. Do not infer spoken output from the tree.
4. For affected layouts inspect 1440, 1280 and 1024 CSS px in both themes and any changed breakpoint. Check DOM dimensions, actual clipping, scroll and computed foreground/background including opacity. Use screenshots for appearance. Report covered combinations and gaps. With design selected compare the matching state to the approved reference.
5. For React performance claims reproduce the interaction and capture relevant network ordering or render evidence where available. Do not infer latency from source alone.
6. For a suspected regression repeat on BASE with equivalent data, viewport, theme, locale and interaction in isolation. If unavailable distinguish HEAD symptom from unconfirmed attribution. Exclude unchanged behavior from new defects.

## Return

Return a Czech partial per review-format.md, with SHA/build, safe full local URL, state, steps, expected vs actual, viewport/theme, evidence and HEAD file:line. Use `[browser]` for observations, `[?]` for unverified claims. Include coverage even with zero findings. Required coverage row per audited page or state: `Lighthouse <page or state>: světlý <accessibility score>, <n> chyb · tmavý <score>, <n> chyb`, or the reason why it did not run. Keep a single merged finding per root cause. At low preserve compact limits.
Close only resources created for this automated run, including owned servers and temporary worktrees, even on failure. Never touch the separate manual handoff. The orchestrator starts mbt only after this agent finishes and the report is saved.
