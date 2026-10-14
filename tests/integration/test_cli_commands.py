import contextlib
import io
import unittest

from console_agent.cli.main import make_parser


class CommandTests(unittest.TestCase):
    def test_cli_has_only_level_9_commands(self):
        parser = make_parser()
        for command in ("diff", "rollback"):
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parser.parse_args([command, "example-run"])
