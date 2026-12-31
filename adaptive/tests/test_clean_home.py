"""Use only temporary files and synthetic replies. No host launch."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clean_home_check as clean


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.files = clean.dispatch.pilot.benchmark.snapshot()

    def test_defaults_and_wrong_user_layer_cannot_pass(self):
        config = Path("/scratch/clean/.codex/config.toml")
        source = {"type":"user", "file":str(config), "profile":None}
        settings = {"analytics":{"enabled":False}, "mcp_servers":{}}
        def reply(name):
            return {"config":settings, "origins":{"analytics.enabled":{"name":name},
                    "cli_auth_credentials_store":{"name":name}}}

        for bad in ({"config":settings}, reply({**source,"file":"/ambient/config.toml"}),
                    {"config":settings, "origins":{"analytics.enabled":{"name":source}}},
                    reply({**source,"profile":"custom"}), reply({"type":"user","file":str(config)}),
                    reply({**source,"type":"system"}), {**reply(source),"config":{}},
                    {**reply(source),"config":{**settings,"mcp_servers":{"extra":{"enabled":False}}}}):
            with self.subTest(reply=bad), self.assertRaises(ValueError):
                clean.check_origin(bad, config)
        self.assertEqual(clean.check_origin(reply(source), config), "MATCH")

    def test_only_trusted_files_enter_new_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source/.codex"
            source.mkdir(parents=True)
            (source / "config.toml").write_text(clean.dispatch.BASE_CONFIG + clean.dispatch.SERVERS)
            (source / "ambient-only").write_text("synthetic")
            with patch.dict(os.environ, HOME=str(source.parent), CODEX_HOME=str(source)):
                target = root / "separate"
                target.mkdir()
                expected = clean.prepare(target, self.files)
                self.assertEqual(Path.home(), source.parent)
                self.assertEqual(os.environ["CODEX_HOME"], str(source))
            self.assertTrue(clean.check_files(target, expected))
            config = target / ".codex/config.toml"
            self.assertEqual(config.read_text(), clean.dispatch.BASE_CONFIG)
            self.assertFalse((config.parent / "ambient-only").exists())
            for name in ("velez-delivery", "ponytail", "tdd"):
                key = f"skills/{name}/SKILL.md"
                self.assertEqual((config.parent / key).read_bytes(), self.files[key])
            config.write_text(clean.dispatch.SERVERS)
            with self.assertRaises(ValueError):
                clean.check_files(target, expected)

    def test_reject_replaced_or_extra_skill_files(self):
        for mutation in ("link","new","drift"):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                expected = clean.prepare(root, self.files)
                p = root / ".codex/skills/tdd/SKILL.md"
                if mutation == "link":
                    p.rename(root/"copy")
                    p.symlink_to(root/"copy")
                elif mutation == "new":
                    p.with_name("extra").write_text("unexpected")
                else:
                    p.write_text("modified")
                with self.assertRaises(ValueError):
                    clean.check_files(root, expected)

    def test_command_and_child_both_use_the_clean_home(self):
        ambient, root = Path("/scratch/ambient"), Path("/scratch/separate")
        flags = ["mcp_servers.inline.enabled=false", "mcp_servers.quoted-name.enabled=false"]
        for first, second in ((flags, []), ([], []), (flags, flags)):
            seen = []

            def command(folder):
                seen.append((folder, Path.home(), Path(os.environ["CODEX_HOME"])))
                return ["codex", *(first if folder == ambient else second)]

            with patch.dict(os.environ, HOME=str(ambient), CODEX_HOME=str(ambient/".codex"), EXTRA="no"), \
                    patch.object(clean.dispatch.pilot, "command", command):
                if first and not second:
                    args, env = clean.launch_plan(ambient, root)
                    self.assertEqual(args, ["codex"])
                    self.assertEqual(seen, [(p, p, p/".codex") for p in (ambient, root)])
                    self.assertEqual(env, {"HOME":str(root), "CODEX_HOME":str(root/".codex"),
                                           "TMPDIR":str(root), "PATH":"/usr/bin:/bin"})
                else:
                    with self.assertRaises(ValueError):
                        clean.launch_plan(ambient, root)
                self.assertEqual(Path.home(), ambient)
                self.assertEqual(os.environ["CODEX_HOME"], str(ambient/".codex"))

    def test_missing_provenance_stops_before_thread_creation(self):
        host = clean.HomeHost(Mock(), Path("/scratch/.codex/config.toml"))
        host.read = Mock(side_effect=[{"id":1,"result":{}},
                                     {"id":2,"result":{"config":{"mcp_servers":{}}}}])
        with self.assertRaisesRegex(ValueError, "unconfirmed temporary configuration"):
            clean.dispatch.inspect(host, "/work", control=True)
        self.assertEqual(host.sent, ["initialize","initialized","config/read"])
