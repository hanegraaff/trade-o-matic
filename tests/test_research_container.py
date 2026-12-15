"""Exercise the optional JupyterLab service against synthetic app downloads."""

import json
import os
import subprocess
from time import monotonic, sleep
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from playwright.sync_api import expect

from test_first_run import BrowserHarness, FIXTURE, ROOT, _available_port


@unittest.skipUnless(os.environ.get("TAPE_DECK_TEST_DOCKER") == "1", "enable with TAPE_DECK_TEST_DOCKER=1")
class ResearchContainerTests(BrowserHarness):
    """Verify authentication, offline reads and recreation through Compose."""

    def test_research_profile(self):
        """Use the same history in the app and notebook without write access."""
        app_port, lab_port = _available_port(), _available_port()
        notebooks = self.directory / "notebooks"
        notebooks.mkdir(mode=0o700)
        override = self.directory / "fixture.json"
        override.write_text(json.dumps({"services": {"tape-deck": {
            "command": ["python", "/test-fixture/fake_binance_us.py", "/data", "8080"],
            "volumes": [f"{FIXTURE}:/test-fixture/fake_binance_us.py:ro"],
        }}}))
        project = "tape-deck-research-test-" + self.directory.name.lower().replace("_", "-")
        compose = ["docker", "compose", "-p", project, "-f", "compose.yaml", "-f", str(override)]
        environment = {
            **os.environ,
            "TAPE_DECK_PORT": str(app_port), "TAPE_DECK_DATA_DIR": str(self.data),
            "TAPE_DECK_UID": str(os.getuid()), "TAPE_DECK_GID": str(os.getgid()),
            "TAPE_DECK_JUPYTER_PORT": str(lab_port), "TAPE_DECK_NOTEBOOK_DIR": str(notebooks),
            "BINANCE_US_API_KEY": "synthetic-sentinel",
        }

        def run(*args, profile=True, capture=False):
            """Run a bounded command for the isolated test project."""
            command = [*compose, *(["--profile", "research"] if profile else []), *args]
            return subprocess.run(command, cwd=ROOT, env=environment, check=True, timeout=300,
                                  text=True, stdout=subprocess.PIPE if capture else None).stdout

        self.assertEqual(run("config", "--services", profile=False, capture=True).split(), ["tape-deck"])
        config = json.loads(run("config", "--format", "json", capture=True))
        self.assertIn("jupyter", config["services"])
        self.assertEqual(config["services"]["jupyter"]["ports"][0]["host_ip"], "127.0.0.1")
        self.addCleanup(run, "down", "--remove-orphans")
        run("up", "--build", "--detach")

        page = self._open(app_port)
        self._submit(page, "2026-10-05", "2026-10-07", pair="BTCUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("288 candles added")
        self._submit(page, "2026-10-08", "2026-10-08")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("96 candles added")
        page.close()
        saved = self._prices()
        self.assertEqual(len(saved), 384)
        self.assertEqual(len(self._recorded()), 2)

        endpoint = f"http://127.0.0.1:{lab_port}/api/contents"
        self._assert_login_required(endpoint)

        def token():
            """Read the synthetic session's generated token without printing it."""
            entries = run("exec", "-T", "jupyter", "jupyter", "server", "list", "--json", capture=True)
            value = json.loads(entries)["token"]
            self.assertTrue(value)
            return value

        def contents(path="", *, notebook=None):
            """List contents or save a notebook through the authenticated API."""
            headers = {"Authorization": "token " + token()}
            data = None
            if notebook is not None:
                headers["Content-Type"] = "application/json"
                data = json.dumps({"content": notebook, "type": "notebook", "format": "json"}).encode()
            request = Request(endpoint + path, data=data, headers=headers,
                              method="GET" if data is None else "PUT")
            with urlopen(request, timeout=5) as response:
                return json.load(response)["content"]

        self.assertEqual(contents(), [])
        template = self.directory / "template.ipynb"
        run("cp", "jupyter:/opt/tape-deck/getting_started.ipynb", str(template))
        contents("/private.ipynb", notebook=json.loads(template.read_text()))
        self.assertEqual([entry["name"] for entry in contents()], ["private.ipynb"])
        run("stop", "tape-deck")

        run("exec", "-T", "jupyter", "jupyter", "nbconvert", "--to", "notebook", "--execute",
            "--output", "/tmp/executed.ipynb", "/notebooks/private.ipynb")
        validation = """
from pathlib import Path
import json
import os
import sqlite3

from trade_o_matic.market_data import read_bars, read_daily_coverage

assert "BINANCE_US_API_KEY" not in os.environ
bars = read_bars("BTCUSD", "2026-10-01", "2026-10-09")
assert len(bars) == 384
assert set(bars["open"]) == {"100.0000000000000001"}
days = read_daily_coverage("BTCUSD", "2026-10-05", "2026-10-08")
assert days["stored_bars"].tolist() == [96, 96, 96, 96]
assert days["evaluated_at_utc"].str.endswith("Z").all()
with sqlite3.connect("/data/binance-us-spot.sqlite3") as db:
    try:
        db.execute("DELETE FROM bars")
    except sqlite3.OperationalError as error:
        assert "readonly" in str(error)
    else:
        raise AssertionError("Database was writable")
executed = json.loads(Path("/tmp/executed.ipynb").read_text())
assert executed["cells"][-1]["outputs"][0]["text"] == ["384 saved candles match SQL.\\n"]
"""
        run("exec", "-T", "jupyter", "python", "-c", validation)
        private = (notebooks / "private.ipynb").read_bytes()

        run("up", "--detach", "--force-recreate")
        page = self._open(app_port)
        self._submit(page, "2026-10-05", "2026-10-08")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("384 already saved")
        self._assert_login_required(endpoint)
        self.assertEqual([entry["name"] for entry in contents()], ["private.ipynb"])
        self.assertEqual((notebooks / "private.ipynb").read_bytes(), private)
        self.assertEqual(self._prices(), saved)
        self.assertEqual(len(self._recorded()), 2)

    def _assert_login_required(self, endpoint):
        """Wait for the API and require authentication for notebook contents."""
        deadline = monotonic() + 30
        while monotonic() < deadline:
            try:
                with urlopen(endpoint, timeout=2):
                    self.fail("Notebook contents were accessible without a token.")
            except HTTPError as error:
                with error:
                    self.assertEqual(error.code, 403)
                return
            except (URLError, OSError):
                sleep(0.1)
        self.fail("JupyterLab did not start on loopback.")
