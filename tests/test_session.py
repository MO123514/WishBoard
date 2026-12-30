"""A missing response must never trigger another write to the editor."""
import unittest
from unittest.mock import patch

from wishboard.editor import EdaTimeout, EdaError, call
from wishboard.workflow import _open, _read_context


class Session(unittest.TestCase):
    @patch("wishboard.workflow.time.sleep")
    @patch("wishboard.workflow.execute")
    def test_slow_renderer(self, execute, delay):
        ctx={"project":{"uuid":"example"}}
        execute.side_effect=[{}, EdaTimeout("cold"), {"project":None}, ctx]
        self.assertEqual(_read_context("trial", False),ctx)
        self.assertEqual([item.args[1] for item in execute.call_args_list],["context.js"]*4)
        self.assertEqual(delay.call_count,2)

    @patch("wishboard.workflow.time.sleep")
    @patch("wishboard.workflow.execute")
    def test_two_timeouts(self, execute, delay):
        execute.side_effect=[{},EdaTimeout("slow"),EdaTimeout("stalled")]
        with self.assertRaises(EdaTimeout):
            _open("trial","blank",None)
        self.assertEqual(execute.call_count,3)
        self.assertEqual(delay.call_count,1)

    @patch("wishboard.workflow.execute")
    def test_writes_never_repeated(self, execute):
        execute.side_effect=[{},{"project":None},EdaTimeout("unknown state")]
        with self.assertRaises(EdaTimeout):
            _open("trial","blank",None)
        self.assertEqual([item.args[1] for item in execute.call_args_list],["context.js","context.js","create.js"])

    @patch("wishboard.workflow.execute")
    def test_other_error_never_retried(self, execute):
        execute.side_effect=EdaError("wrong mode")
        with self.assertRaises(EdaError):
            _open("trial","blank",None)
        execute.assert_called_once()

    @patch("wishboard.editor.executable",return_value="local")
    @patch("wishboard.editor.subprocess.run")
    def test_cli_timeout(self, run, _):
        run.return_value.stdout='{"ok":false,"error":{"code":"REQUEST_TIMEOUT","message":"time limit"}}'
        with self.assertRaises(EdaTimeout):
            call("invoke")
