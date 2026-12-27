# Running code from the MR

Read before any reviewer runs code of the reviewed branch: its tests, `npm ci`, eslint, tsc, a Vitest probe. The branch controls all of them, including config files that are programs, so the same rule holds at every level.

**Only in a container, never directly on the host.** No Docker, no Docker permission or the image is missing and the user does not want to download it → read the code only and write „testy nespuštěny: <důvod>“ to Nepokryto. The finding stays `[kód]`.

```bash
IMAGE=node:26-bookworm   # the major version of frontend/.nvmrc
BOX=(docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp --cap-drop ALL --security-opt no-new-privileges
     --memory 4g --pids-limit 512 -v "<worktree>:/w" -w /w/frontend)
"${BOX[@]}" "$IMAGE" npm ci --ignore-scripts                               # network, but no script of the MR runs
"${BOX[@]}" --network none "$IMAGE" npx --no-install vitest run <files>    # code of the MR, no network
```

- Mount only the review worktree. Never the home folder, the main clone, `/var/run/docker.sock`, an `.env` file or a token, and never add `--privileged` or `--network host`.
- `npx --no-install eslint <files>` and `npx --no-install tsc --noEmit` run the second way too.
- A private registry that needs a login → do not pass the login in; report tests as not run.
- PHP tests need the project stack and its database, so they do not run here: use the pipeline result.
- Two reviewers must not install into the same worktree at once: the FE reviewer runs the code, the others ask for nothing.
