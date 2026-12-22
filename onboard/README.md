# onboard-game

One command to put a game on the arcade at `<slug>.play.danielstephenson.dev`, or to see how far
an existing one is. It runs with Python 3 (standard library only) and an authenticated `gh`; no
Claude is needed.

```sh
# Report every step (the default, changes nothing):
onboard/onboard-game --repo Preponderous-Software/tangle --slug tangle

# Do every step that is not done yet:
onboard/onboard-game --repo Preponderous-Software/new-game --slug new-game --apply \
  --title "New Game" --tags puzzle,story --engine strata --site-dir web --after-workflow CI
```

Each step is checked before anything is done, so the command is safe to re-run. A new game
normally takes two runs: the first mints the token, opens the gateway PR and the deploy-workflow
PR, and sets the secret; after the gateway PR is merged and deployed, the second run sets
`ARCADE_ENABLED` (so the first deploy can't fail on an unknown slug) and reports what is left.

| Step | Done when | `--apply` |
|---|---|---|
| `token` | `~/gateway-claude/arcade-tokens/<slug>.token` exists and its sha256 matches the registry | mints one (mode 600, no trailing newline); never re-mints once the registry has a hash |
| `registry` | the slug is in the gateway's `config/arcade/games.yaml` for this repo | opens a gateway PR adding the entry (not merged) |
| `live` | `https://play.danielstephenson.dev/api/games` lists the slug | nothing: merge and deploy the gateway PR, then re-run |
| `secret` | the repo has an `ARCADE_TOKEN` secret | `gh secret set ARCADE_TOKEN -R <repo> < <token file>`; if that is refused, the command is printed for a human to run |
| `workflow` | a workflow uses `arcade-deploy` (or passes `ARCADE_TOKEN` to a reusable workflow) with the slug | opens a PR adding `.github/workflows/arcade.yml` (needs `--site-dir` for a static game) |
| `variable` | the repo variable `ARCADE_ENABLED` is `true` | sets it, but only once the slug is live |
| `garden` | the repo is in gardener's garden (`garden.json`, or `garden.full.json` while the active garden is trimmed) and, if it has CI, on the merge allow-list | adds it |
| `portal` | `danielstephenson.dev/play` has a tile whose `playLink` is the slug's URL | nothing: prints a starting entry for `pages/data/projects.json` (the description needs a human) |
| `hall` | the game's cabinet in the walkable hall (`https://play.danielstephenson.dev/hall/layout.json`) has a `poster`, `clip` and `blurb` | nothing: advisory only, never affects the exit status; names the arcade tool that fills each gap (`tools/make_hall_posters.py`, `make_hall_clips.py`, `make_hall_blurbs.py` in Stephenson-Software/arcade) |
| `watch` | always: arcade-watch reads the registry live and page-checks every game | nothing: a dedicated `games.json` entry is optional |

Exit status (the advisory `hall` step aside): `0` when every step is done (dry run) or nothing failed (`--apply`), `1` when steps are
left or one failed, `2` on a usage error. `--json` prints the report as JSON for scripts.

PR bodies and commit messages get the text in `ONBOARD_PR_FOOTER` and `ONBOARD_COMMIT_TRAILER`
(or `--footer`, `--commit-trailer`) appended, so attribution rules can be followed. Run
`onboard/onboard-game --help` for every option.

Tests: `python3 -m unittest discover -s onboard` (set `ARCADE_SRC` to an arcade checkout's `src/` to
also validate the registry entry with arcade's own loader).
