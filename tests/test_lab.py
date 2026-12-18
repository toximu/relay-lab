"""Regression tests for interrupted Docker runs; no Docker daemon required."""
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('lab', Path(__file__).resolve().parents[1] / 'scripts/lab.py')
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


class LabCleanupTests(unittest.TestCase):
    def test_removes_created_exited_and_dead_in_this_project_only(self):
        result = subprocess.CompletedProcess([], 0, stdout='abc created\ndef exited\nghi dead\n')
        with patch.object(lab.subprocess, 'run', return_value=result) as run, patch.object(lab, 'command') as command:
            lab.cleanup_cli('relaylab')
        args = run.call_args.args[0]
        self.assertIn('label=com.docker.compose.project=relaylab', args)
        self.assertIn('label=com.docker.compose.service=cli', args)
        command.assert_called_once_with('docker', 'rm', 'abc', 'def', 'ghi')

    def test_active_cli_blocks_cleanup_without_deleting_anything(self):
        for state in ('running', 'paused', 'restarting'):
            result = subprocess.CompletedProcess([], 0, stdout=f'abc exited\ndef {state}\n')
            with patch.object(lab.subprocess, 'run', return_value=result), patch.object(lab, 'command') as command:
                with self.assertRaises(SystemExit):
                    lab.cleanup_cli('relaylab')
                command.assert_not_called()

    def test_no_stale_containers_needs_no_remove(self):
        result = subprocess.CompletedProcess([], 0, stdout='')
        with patch.object(lab.subprocess, 'run', return_value=result), patch.object(lab, 'command') as command:
            lab.cleanup_cli('relaylab')
        command.assert_not_called()
