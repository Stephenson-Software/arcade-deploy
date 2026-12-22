"""Offline tests for onboard/onboard-game: python3 -m unittest discover -s onboard

With ARCADE_SRC set to an arcade checkout's src/, the registry entry is also
validated by arcade's own registry loader; with PyYAML installed, the deploy
workflow is parsed as YAML.
"""

import argparse
import hashlib
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
loader = importlib.machinery.SourceFileLoader("onboard_game", os.path.join(HERE, "onboard-game"))
spec = importlib.util.spec_from_loader("onboard_game", loader)
og = importlib.util.module_from_spec(spec)
loader.exec_module(og)

REGISTRY = """# comment
games:
  - slug: tidewater
    title: Tidewater
    repo: Stephenson-Software/Tidewater
    owner: dmccoystephenson
    token_sha256: "693249fcd5b95e30ee4abc0eb648c6ddb3dc2999fb4ed43315be5ae83ce85b45"
    aliases: [tidewater.danielstephenson.dev]
    tags: [story, puzzle]

  # A static one.
  - slug: tangle
    title: Tangle
    repo: Preponderous-Software/tangle
    token_sha256: "2cb114f53024309af00c284b5ad824a9e6bf1bea9c66ed0990af395950515e94"
    kind: static
"""


def args(**overrides):
    base = dict(slug="new-game", repo="Preponderous-Software/new-game", title="New Game", owner="dmccoystephenson",
                kind="static", tags=["puzzle", "story"], engine="strata", canonical=None, blurb="A test game.",
                site_dir="web", build=None, after_workflow=None, version_cmd=None)
    base.update(overrides)
    return argparse.Namespace(**base)


class RegistryTests(unittest.TestCase):
    def test_parse_finds_entries_and_keys(self):
        entries = og.parse_registry(REGISTRY)
        self.assertEqual(sorted(entries), ["tangle", "tidewater"])
        self.assertEqual(entries["tangle"]["kind"], "static")
        self.assertEqual(entries["tangle"]["token_sha256"][:8], "2cb114f5")
        self.assertNotIn("kind", entries["tidewater"])

    def test_token_hash_ignores_a_trailing_newline(self):
        self.assertEqual(og.token_hash("abc\n"), hashlib.sha256(b"abc").hexdigest())

    def test_entry_round_trips(self):
        text = REGISTRY + "\n" + og.registry_entry(args(), "a" * 64, "2026-12-05")
        entry = og.parse_registry(text)["new-game"]
        self.assertEqual(entry["repo"], "Preponderous-Software/new-game")
        self.assertEqual(entry["token_sha256"], "a" * 64)
        self.assertEqual(entry["tags"], "[puzzle, story]")
        self.assertEqual(entry["added"], "2026-12-05")

    def test_title_with_a_colon_is_quoted(self):
        self.assertEqual(og.yaml_scalar("Tangle: Loops"), '"Tangle: Loops"')
        self.assertEqual(og.yaml_scalar("Second Helping"), "Second Helping")

    @unittest.skipUnless(os.environ.get("ARCADE_SRC"), "ARCADE_SRC not set")
    def test_arcade_accepts_the_entry(self):
        sys.path.insert(0, os.environ["ARCADE_SRC"])
        from arcade import registry
        text = REGISTRY + "\n" + og.registry_entry(args(), "a" * 64, "2026-12-05")
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as handle:
            handle.write(text)
        try:
            games = registry.load(handle.name, domain="play.danielstephenson.dev")
        finally:
            os.unlink(handle.name)
        slugs = [g.slug for g in (games.values() if isinstance(games, dict) else games)]
        self.assertIn("new-game", slugs)


class WorkflowTests(unittest.TestCase):
    def test_finds_a_direct_deploy(self):
        flows = {"ci.yml": "jobs:\n  deploy:\n    steps:\n      - uses: Stephenson-Software/arcade-deploy@v1\n"
                           "        with:\n          slug: coastline\n"}
        self.assertEqual(og.has_deploy(flows, "coastline"), "ci.yml")
        self.assertIsNone(og.has_deploy(flows, "tangle"))

    def test_finds_a_reusable_workflow_call(self):
        flows = {"ci.yml": "jobs:\n  game:\n    uses: org/.github/.github/workflows/game.yml@v1\n"
                           "    with:\n      arcade-slug: forward-two\n    secrets:\n"
                           "      arcade-token: ${{ secrets.ARCADE_TOKEN }}\n"}
        self.assertEqual(og.has_deploy(flows, "forward-two"), "ci.yml")

    def test_slug_must_be_a_whole_word(self):
        flows = {"ci.yml": "uses: Stephenson-Software/arcade-deploy@v1\nslug: forward-two\n"}
        self.assertIsNone(og.has_deploy(flows, "forward"))

    def test_version_command_prefers_package_json(self):
        self.assertIn("package.json", og.default_version_cmd({"package.json", "version.txt"}))
        self.assertIn("version.txt", og.default_version_cmd({"version.txt"}))
        self.assertEqual(og.default_version_cmd(set()), "echo 0.0.0")

    def test_generated_workflow(self):
        for after in (None, "CI"):
            text = og.deploy_workflow(args(after_workflow=after, build="npm ci && npm run build"), "main", "echo 1.0.0")
            self.assertIn("Stephenson-Software/arcade-deploy@v1", text)
            self.assertIn("slug: new-game", text)
            self.assertIn("site-dir: web", text)
            self.assertIn("vars.ARCADE_ENABLED == 'true'", text)
            self.assertEqual(og.has_deploy({"arcade.yml": text}, "new-game"), "arcade.yml")
            try:
                import yaml
            except ImportError:
                continue
            data = yaml.safe_load(text)
            self.assertIn("deploy", data["jobs"])
            if after:
                self.assertEqual(data[True]["workflow_run"]["workflows"], ["CI"])

    def test_tak_workflow_has_no_site_dir(self):
        text = og.deploy_workflow(args(kind="tak", site_dir=None), "main", "echo 1.0.0")
        self.assertNotIn("site-dir", text)


class ArgumentTests(unittest.TestCase):
    def test_defaults(self):
        a = og.parse_args(["--repo", "Preponderous-Software/second-helping", "--slug", "second-helping"])
        self.assertFalse(a.apply)
        self.assertEqual(a.title, "Second Helping")
        self.assertEqual(a.kind, "static")

    def test_tags_split(self):
        a = og.parse_args(["--repo", "o/r", "--slug", "rr", "--tags", "puzzle, story,"])
        self.assertEqual(a.tags, ["puzzle", "story"])

    def test_rejects_a_bad_slug(self):
        with self.assertRaises(SystemExit):
            og.parse_args(["--repo", "o/r", "--slug", "Bad_Slug"])

    def test_rejects_slugs_arcade_would_refuse(self):
        for slug in ("2048", "g", "a" * 32, "api", "arcade"):
            with self.subTest(slug=slug), self.assertRaises(SystemExit):
                og.parse_args(["--repo", "o/r", "--slug", slug])


class TokenTests(unittest.TestCase):
    def test_existing_token_must_match_the_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "gg.token"), "w") as handle:
                handle.write("secret-value")
            a = og.parse_args(["--repo", "o/g", "--slug", "gg", "--tokens-dir", tmp])
            run = og.Onboarding(a)
            self.assertEqual(run.step_token({"token_sha256": og.token_hash("secret-value")}), "secret-value")
            self.assertEqual(run.steps[-1].state, og.DONE)
            self.assertIsNone(run.step_token({"token_sha256": "0" * 64}))
            self.assertEqual(run.steps[-1].state, og.FAIL)

    def test_dry_run_never_mints(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = og.parse_args(["--repo", "o/g", "--slug", "gg", "--tokens-dir", tmp])
            run = og.Onboarding(a)
            self.assertIsNone(run.step_token(None))
            self.assertEqual(run.steps[-1].state, og.TODO)
            self.assertEqual(os.listdir(tmp), [])

    def test_apply_mints_without_a_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = og.parse_args(["--repo", "o/g", "--slug", "gg", "--tokens-dir", tmp, "--apply"])
            run = og.Onboarding(a)
            token = run.step_token(None)
            path = os.path.join(tmp, "gg.token")
            with open(path) as handle:
                self.assertEqual(handle.read(), token)
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertFalse(token.endswith("\n"))

    def test_missing_token_with_a_registry_hash_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = og.parse_args(["--repo", "o/g", "--slug", "gg", "--tokens-dir", tmp, "--apply"])
            run = og.Onboarding(a)
            self.assertIsNone(run.step_token({"token_sha256": "0" * 64}))
            self.assertEqual(run.steps[-1].state, og.FAIL)
            self.assertEqual(os.listdir(tmp), [])


class HallTests(unittest.TestCase):
    def check(self, layout):
        run = og.Onboarding(og.parse_args(["--repo", "o/g", "--slug", "gg"]))
        with mock.patch.object(og, "http_json", return_value=layout):
            run.step_hall()
        return run.steps[-1]

    def test_complete_cabinet_is_done(self):
        step = self.check({"cabinets": [{"slug": "gg", "poster": "p.jpg", "clip": "c.mp4", "blurb": "A game."}]})
        self.assertEqual((step.state, step.action), (og.DONE, None))

    def test_each_gap_names_its_tool(self):
        step = self.check({"cabinets": [{"slug": "gg", "poster": "p.jpg", "blurb": ""}]})
        self.assertEqual(step.state, og.INFO)
        self.assertEqual(step.detail, "the cabinet has no clip, blurb")
        self.assertIn("make_hall_clips.py", step.action)
        self.assertIn("make_hall_blurbs.py", step.action)
        self.assertNotIn("make_hall_posters.py", step.action)
        self.assertIn("make_hall_posters.py --only gg", self.check({"cabinets": [{"slug": "gg"}]}).action)

    def test_unreadable_or_absent_is_only_information(self):
        for layout in (None, [], {"cabinets": None}, {"cabinets": [{"slug": "other"}]}):
            with self.subTest(layout=layout):
                self.assertEqual(self.check(layout).state, og.INFO)

    def test_hall_is_advisory(self):
        self.assertNotIn("hall", og.REQUIRED)


if __name__ == "__main__":
    unittest.main()
