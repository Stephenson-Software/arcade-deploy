# arcade-deploy

A GitHub Action that uploads a game's browser bundle to [arcade](https://github.com/Stephenson-Software/arcade),
the shared host for browser games at `<slug>.play.danielstephenson.dev` (Stephenson-Software RFC 0006).

It tars the game's `index.html`, `game.zip` and `version.txt` (or, with `site-dir`, a whole static
site) and `PUT`s them to arcade's API with the game's token. The version deployed is whatever
`version.txt` says, and arcade refuses a `version.txt` that disagrees with it. Only a `201 Created`
counts as success: any other response fails the step with the status and the server's reason,
except a 409 when `skip-existing` is `true`.

A 502, 503 or 504, or no response at all, is retried: 3 attempts in all, 10 s then 20 s apart
(`ARCADE_ATTEMPTS` and `ARCADE_RETRY_DELAY` change these). Those usually come from the proxy in
front of arcade, which can give up after arcade has stored the upload, so a 409 on a retry counts
as deployed and leaves a notice to check the game shows the new version.

## Use

```yaml
# .github/workflows/deploy.yml in a game's repository
name: Deploy
on:
  push:
    tags: ['v*']
jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with: { python-version: '3.12' }
      - run: pip install -r requirements.txt && python3 web/build_zip.py
      - uses: Stephenson-Software/arcade-deploy@v1
        with:
          slug: tidewater
          token: ${{ secrets.ARCADE_TOKEN }}
```

Before the first deploy, the game needs an entry in the gateway's `games.yaml` with the
`token_sha256` of its token, and the token itself as the repository secret `ARCADE_TOKEN`. The
arcade README explains how to mint both.

## A static game (pygbag, Emscripten, plain HTML/JS)

For a game registered with `kind: static`, upload a whole build directory:

```yaml
      - run: pip install pygbag && python -m pygbag --build src
      - uses: Stephenson-Software/arcade-deploy@v1
        with:
          slug: rock-paper-scissors
          token: ${{ secrets.ARCADE_TOKEN }}
          site-dir: src/build/web
```

The action writes `version.txt` into the uploaded tree and dereferences links, which arcade refuses.
A broken link fails the step.

## Putting a new game on the arcade

[`onboard/onboard-game`](onboard/README.md) does or checks every step in one command: the token,
the gateway registry PR, the `ARCADE_TOKEN` secret, the deploy workflow, `ARCADE_ENABLED`, the
gardener garden and the portal tile. It also reports, without blocking, a hall cabinet with no poster,
clip or blurb. It is a dry run unless given `--apply`.

## Inputs

| Input | Default | |
|---|---|---|
| `slug` | (required) | the game's slug in `games.yaml` |
| `token` | (required) | the upload token; pass a secret |
| `index` | `web/index.html` | the page |
| `game-zip` | `web/game.zip` | the built bundle |
| `site-dir` | (empty) | for a `kind: static` game, a directory uploaded as the whole site (must hold `index.html`); `index` and `game-zip` are then ignored |
| `version-file` | `version.txt` | its contents are the version |
| `url` | `https://play.danielstephenson.dev` | arcade's API base |
| `activate` | `true` | `false` stores the version without making it live (promote later with arcade's `POST /api/games/<slug>/current`) |
| `skip-existing` | `false` | treat "already deployed" (409) as success, for re-run jobs |

`activate` and `skip-existing` take exactly `true` or `false`. Any other value (`False`, `yes`) is
treated as the default and leaves a warning on the run.

Outputs: `version` and `url`. `url` is `https://<slug>.<rest>/`, where `<rest>` is the `url`
input without its `http://` or `https://` and trailing slash, so it is `https` either way.

Versions are immutable. Re-running a deploy of the same version fails unless `skip-existing` is
`true`, so a changed game needs a new `version.txt`.

The token is written to a temporary header file (mode 600), not passed on the command line, and the
file is deleted when the step ends.

## By hand

`deploy.sh` runs outside Actions with the same inputs as `ARCADE_*` variables:

```sh
ARCADE_SLUG=tidewater ARCADE_TOKEN="$(cat token.txt)" ./deploy.sh
```

## Tests

CI starts a real arcade from a pinned release on `play.localhost` and deploys through the action.
It covers a first deploy, the game being served, a re-run failing, `skip-existing`, a wrong token,
an empty token, an empty slug, an invalid slug or version, a missing `index`, `game-zip` or
`version-file` (with or without `site-dir`), a `site-dir` without `index.html` or with a broken
link, `site-dir` ignoring a missing `index` and `game-zip`, an unreachable `url`, any other non-2xx
status, `activate: false`, the closing line saying whether a version was stored, made live or
skipped, and a static site uploaded with `site-dir` (holding absolute and relative symlinks to a
file outside it, through a `url` with a trailing slash).
A separate job runs `test/retry_test.sh` against `test/flaky_arcade.py`, a stand-in that answers
from a script of statuses: a 502 then 201 retries and passes, a 502 then 409 passes with a notice,
a 503 every time fails after 3 attempts, a 500 and a 409 each fail without a retry, and nothing
listening fails after 3 attempts.
Every successful deploy, including a `skip-existing` one, is checked for its `version` and `url`
outputs. The re-run and wrong-token failures are checked for an error saying what to do next, and
a `skip-existing` re-run for its notice. The invalid slug and version, each missing file, the broken
link and the unreachable `url` are checked for their exact error, and the other non-2xx status for
the status and the server's reason.

## License

[Stephenson Software Non-Commercial License (Stephenson-NC)](LICENSE).
