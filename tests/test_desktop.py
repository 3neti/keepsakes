import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import desktop


class DesktopTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.object(desktop, "ROOT", root))
        self.run = self.enterContext(patch.object(desktop.subprocess, "run"))
        (root / "herd-issuer.pem").touch()
        self.db = dict(Id="db", State={"Running": True, "Health": {"Status": "healthy"}},
                       Mounts=[dict(Destination="/var/lib/postgresql/data", Type="volume", Name=desktop.VOLUME)],
                       HostConfig={"NetworkMode": desktop.NETWORK, "PortBindings": {}})
        self.container = dict(Id="demo", State={"Running": False},
                              HostConfig={"NetworkMode": desktop.NETWORK, "PortBindings": {"8443/tcp": [
                                  dict(HostIp="127.0.0.1", HostPort="19446")]}})

    def test_starts_existing_container_only(self):
        self.run.return_value.stdout = json.dumps([self.db, self.container])
        self.assertFalse(desktop.identity_ready())
        self.assertEqual(self.run.call_args.args[0], [desktop.DOCKER, "start", "demo"])

    def test_database_before_keycloak(self):
        self.db["State"]["Running"] = False
        self.run.return_value.stdout = json.dumps([self.db, self.container])
        self.assertFalse(desktop.identity_ready())
        self.assertEqual(self.run.call_args.args[0], [desktop.DOCKER, "start", "db"])

    def test_wait_for_postgres(self):
        self.db["State"]["Health"]["Status"] = "starting"
        self.run.return_value.stdout = json.dumps([self.db, self.container])
        self.assertFalse(desktop.identity_ready())
        self.run.assert_called_once()

    def test_missing_pin_never_seeds_empty_identity(self):
        with patch.object(Path, "is_file", return_value=False), self.assertRaises(ValueError):
            desktop.identity_ready()
        self.run.assert_not_called()

    def test_rejects_replaced_mount(self):
        self.db["Mounts"][0]["Name"] = "other"
        self.run.return_value.stdout = json.dumps([self.db, self.container])
        with self.assertRaises(ValueError):
            desktop.identity_ready()
        self.run.assert_called_once()

    def test_rejects_nonlocal_binding(self):
        self.container["HostConfig"]["PortBindings"]["8443/tcp"][0]["HostIp"] = "0.0.0.0"
        self.run.return_value.stdout = json.dumps([self.db, self.container])
        with self.assertRaises(ValueError):
            desktop.identity_ready()
        self.run.assert_called_once()

    @patch.object(desktop.subprocess, "Popen")
    @patch.object(desktop, "listening")
    def test_reuses_services_and_restarts_exited_child(self, listening, spawn):
        children = {}
        listening.return_value = True
        desktop.start_missing(children, "app", [1234], ["example.py"])
        spawn.assert_not_called()
        listening.return_value = False
        children["app"] = Mock()
        children["app"].poll.return_value = None
        desktop.start_missing(children, "app", [1234], ["example.py"])
        spawn.assert_not_called()
        children["app"].poll.return_value = 1
        desktop.start_missing(children, "app", [1234], ["example.py"])
        spawn.assert_called_once()

    def test_agent_starts_at_login_without_secrets(self):
        config = desktop.agent()
        self.assertTrue(config["RunAtLoad"] and config["KeepAlive"])
        self.assertEqual(config["ProgramArguments"][1], str(desktop.BASE / "desktop.py"))
        self.assertEqual(set(config["EnvironmentVariables"]), {"PATH", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE"})
