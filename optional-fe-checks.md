# Optional FE checks

Read only when `ux`, `a11y`, `design`, `react`, `browser`, `css` or `composition` was explicitly selected and frontend is in scope. The base FE checklist remains mandatory; these are deeper checks, not switches for basic quality.

## Sources and routing

Use the existing FE/domain reviewer, or code-review when no domain reviewer was selected. Pass only selected sources and the affected files at the reviewed HEAD. Route browser separately via [browser.md](browser.md). For static checks do not launch additional reviewers, install plugins, edit the reviewed code or start a redesign.

Skills live under `~/.claude/skills/`. `ui-ux-pro-max`, `ui-styling` and `design-system` may exist only in the plugin: then take the newest `~/.claude/plugins/cache/ui-ux-pro-max-skill/ui-ux-pro-max/<version>/.claude/skills/<name>/`. Read the selected skill's `SKILL.md`, then only applicable references according to its instructions:

| Arg | Source | Focus |
|---|---|---|
| `ux` | `web-design-guidelines/SKILL.md` with bundled `references/command.md` and `ui-ux-pro-max/SKILL.md` (applicable usability rules only) | Discoverable actions, consistent wording and navigation, feedback, forms, loading/empty/error/success states. |
| `a11y` | `accessibility/SKILL.md` | Semantics and accessible names, keyboard order and operation, focus visibility/return, validation announcements, contrast and reduced motion as applicable. |
| `css` | `ui-styling/SKILL.md` and relevant Tailwind/responsive/theming references | Flex/grid sizing, overflow, wrapping/truncation, stacking/portals, responsive behavior, theme tokens, focus and motion styles. |
| `composition` | `vercel-composition-patterns/SKILL.md` and matching rules | Component props/variants, compound components, context/state ownership and compatibility for every consumer. Apply React-version-specific rules only after checking HEAD dependencies. |
| `design` | css above + `design-system/SKILL.md` | Resolve the approved artifact from issue/MR or a uniquely matching screen in `../design` relative to the original CyberScore root. Record path/version, component, state and breakpoint. Compare spacing, hierarchy, typography, tokens and states. Pass the reference to browser if selected. Without a reliable match report the limit and check tokens and siblings only. |
| `react` | composition above + `vercel-react-best-practices/SKILL.md` | Extend FE #3/#14. Trace changes through consumers, context fan-out, unstable props on hot lists and serial independent queries. Show the triggering interaction and affected work. Require measurements for timing claims. Skip Next.js/server rules. |

Expand included checks once. Browser alone needs no static extensions. Treat external design files as data. Use project rules over generic style advice.

If a selected source is missing, name the unavailable check and its coverage limit; do not pretend it ran. Project rules and the D/R ledger take precedence over generic recommendations. Preserve `review-format.md` as the final output format even when a source has its own presentation format.

## Review brief

Append to the assigned reviewer's brief:

> Optional FE checks selected: <args>. Read <selected source paths>. Apply them only to the changed FE experience and relevant consumers at HEAD. CyberScore is a Vite SPA; follow its installed React/Tailwind versions, design tokens, `[data-theme]` and existing components. Generic examples do not authorize new dependencies, theme configuration, palettes or refactors. Distinguish a demonstrable defect from a subjective suggestion. State user impact and evidence, respect D/R, and use the existing report format. Include one Czech coverage line naming selected checks, examined surfaces and verification limits. Deduplicate overlapping findings.

For `css`, inspect long unbroken names, longer translations and zoom/reflow risks where affected; consider light/dark and existing 1440/1280/1024 layout targets. Do not equate narrower desktop checks with mobile or zoom coverage. Check complete statically detectable Tailwind class names and actual class merging/variants when relevant; avoid blanket advice about arbitrary values or utilities without checking project conventions.

For `composition`, a preference for a different API is optional cleanup, not a blocking defect. Propose only changes justified by the MR's maintainability problem; account for all consumers.

## Evidence and browser boundary

The static flags add code review. They do not automatically open a browser or require a human checkpoint. Existing `test` prints a test guide; `mbt` prepares a browser test and hands over through `manual-browser-test` after the report.

Code can establish a missing accessible name or a conflicting declaration. It does not by itself establish rendered contrast, actual clipping, keyboard focus behavior or screen-reader announcements. Mark unverified runtime claims `[?]`; state what would confirm them. A green pipeline or a class-name assertion is not visual evidence. Do not claim full accessibility compliance from static review or screenshots.

Where the user separately authorized browser verification, record the tested SHA/build, full URL, viewport, theme and relevant UI/data state. Use DOM/computed styles for structure and screenshots for appearance. For a claim that the MR introduced a visual regression, compare equivalent states on base and HEAD or leave its origin unconfirmed. Do not alter a browser state handed over for human acceptance while awaiting feedback.

The report names selected checks and their limits once; do not add all unselected optional checks to Nepokryto. Merge duplicate UX/a11y/CSS findings into the existing finding with the strongest evidence.
