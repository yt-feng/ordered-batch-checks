"""Exercise both manual check modes with synthetic values and no network."""
import base64
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from check_consumer import main


class ConsumerCheck(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.env = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
                        GITHUB_REPOSITORY_OWNER="owner", GITHUB_ACTOR="owner",
                        GITHUB_RUN_ATTEMPT="1", CONSUMER_TOKEN="example-only",
                        CONSUMER_NAME="test-fixtures")
        self.command = self.enterContext(patch("subprocess.run"))
        self.command.return_value.returncode = 0
        self.enterContext(patch("os.umask"))
        self.output = self.enterContext(redirect_stdout(io.StringIO()))

    def check_isolation(self):
        auth = base64.b64encode(b"x-access-token:example-only").decode()
        for call in self.command.call_args_list:
            args = list(call.args[0])
            env = call.kwargs["env"]
            self.assertEqual(call.kwargs["stdout"], subprocess.DEVNULL)
            self.assertEqual(call.kwargs["stderr"], subprocess.DEVNULL)
            self.assertNotIn("example-only", repr(call))
            self.assertNotIn(auth, repr(args))
            if args[:2] in (["git", "fetch"], ["git", "push"]):
                self.assertEqual(env["GIT_CONFIG_VALUE_0"], "Authorization: Basic " + auth)
                self.assertEqual(env["GIT_CONFIG_KEY_0"],
                                 "http.https://github.com/owner/test-fixtures.git.extraheader")
                self.assertEqual(env["GIT_CONFIG_KEY_1"], "http.followRedirects")
                self.assertEqual(env["GIT_CONFIG_VALUE_1"], "false")
            else:
                self.assertNotIn(auth, repr(env))
        for value in ("test-fixtures", "example-only", auth):
            self.assertNotIn(value, self.output.getvalue())
        self.assertFalse(any(p.is_file() for p in self.root.rglob("*")))

    def test_access_only(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(main(self.root, verify_only=True), 0)
        args = [call.args[0] for call in self.command.call_args_list]
        self.assertEqual([cmd[1] for cmd in args], ["init", "fetch", "push"])
        self.assertEqual(args[1][-1], "refs/heads/main")
        self.assertIn("--dry-run", args[2])
        self.assertEqual(args[2][-1], "FETCH_HEAD:refs/heads/main")
        self.check_isolation()

    def test_consumer(self):
        config = dict(name=self.env.pop("CONSUMER_NAME"), branch="reports", path="test/output",
                      code="1"*40, data="2"*40, library="3"*40, reports="4"*40)
        self.env.update(SETTINGS=json.dumps(config), FIXTURE="synthetic",
                        GITHUB_SHA=config["library"], GITHUB_RUN_ID="1")
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(main(self.root), 0)
        args = [call.args[0] for call in self.command.call_args_list]
        self.assertEqual([cmd[-1] for cmd in args if cmd[1] == "fetch"],
                         [config["code"], config["data"], config["reports"]])
        self.assertEqual([cmd[-1] for cmd in args if cmd[1] == "push"], ["HEAD:refs/heads/reports"])
        self.check_isolation()

    def test_rejects_invalid_context_before_any_command(self):
        for key, value in (("GITHUB_ACTOR", "other"), ("GITHUB_RUN_ATTEMPT", "2"),
                           ("GITHUB_REF", "refs/heads/other"), ("GITHUB_EVENT_NAME", "push"),
                           ("CONSUMER_NAME", "../other"), ("CONSUMER_NAME", ".."), ("CONSUMER_TOKEN", "")):
            with self.subTest(key=key), patch.dict(os.environ, {**self.env, key: value}, clear=True):
                with self.assertRaises(ValueError):
                    main(self.root, verify_only=True)
                self.command.assert_not_called()
