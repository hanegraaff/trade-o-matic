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
            "command": ["python", "/test-fixture/fake_alpaca.py", "/data", "8080"],
            "volumes": [f"{FIXTURE}:/test-fixture/fake_alpaca.py:ro"],
        }}}))
        project = "tape-deck-research-test-" + self.directory.name.lower().replace("_", "-")
        env_file = self.directory / ".env"
        env_file.write_text("APCA_API_KEY_ID=synthetic-id\nAPCA_API_SECRET_KEY=synthetic-secret\n")
        compose = ["docker", "compose", "--env-file", str(env_file),
                   "-p", project, "-f", "compose.yaml", "-f", str(override)]
        environment = {
            **os.environ,
            "TAPE_DECK_PORT": str(app_port), "TAPE_DECK_DATA_DIR": str(self.data),
            "TAPE_DECK_UID": str(os.getuid()), "TAPE_DECK_GID": str(os.getgid()),
            "TAPE_DECK_JUPYTER_PORT": str(lab_port), "TAPE_DECK_NOTEBOOK_DIR": str(notebooks),
            "TAPE_DECK_TOKEN_FILE": str(self.token_file),
        }

        environment.pop("APCA_API_KEY_ID", None)
        environment.pop("APCA_API_SECRET_KEY", None)

        def run(*args, profile=True, capture=False):
            """Run a bounded command for the isolated test project."""
            command = [*compose, *(["--profile", "research"] if profile else []), *args]
            return subprocess.run(command, cwd=ROOT, env=environment, check=True, timeout=300,
                                  text=True, stdout=subprocess.PIPE if capture else None).stdout

        self.assertEqual(run("config", "--services", profile=False, capture=True).split(), ["tape-deck"])
        config = json.loads(run("config", "--format", "json", capture=True))
        self.assertIn("jupyter", config["services"])
        app_environment = config["services"]["tape-deck"]["environment"]
        self.assertEqual(app_environment["APCA_API_KEY_ID"], "synthetic-id")
        self.assertEqual(app_environment["APCA_API_SECRET_KEY"], "synthetic-secret")
        research_environment = config["services"]["jupyter"].get("environment", {})
        self.assertNotIn("APCA_API_KEY_ID", research_environment)
        self.assertNotIn("APCA_API_SECRET_KEY", research_environment)
        self.assertEqual(config["services"]["jupyter"]["ports"][0]["host_ip"], "127.0.0.1")
        self.addCleanup(run, "down", "--remove-orphans")
        run("up", "--build", "--detach")

        page = self._open(app_port)
        self._submit(page, "2026-10-05", "2026-10-07", pair="AAPL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("78 bars added")
        self._submit(page, "2026-10-08", "2026-10-08")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("26 bars added")
        page.close()
        saved = self._prices()
        self.assertEqual(len(saved), 104)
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

assert not Path("/run/secrets/alpaca_token").exists()
assert "APCA_API_KEY_ID" not in os.environ
assert "APCA_API_SECRET_KEY" not in os.environ
bars = read_bars("AAPL", "2026-10-01", "2026-10-09")
assert len(bars) == 104
assert set(bars["open"]) == {"100.0000000000000001"}
days = read_daily_coverage("AAPL", "2026-10-05", "2026-10-08")
assert days["stored_bars"].tolist() == [26, 26, 26, 26]
assert days["evaluated_at_utc"].str.endswith("Z").all()
with sqlite3.connect("/data/equity-history.sqlite3") as db:
    try:
        db.execute("DELETE FROM bars")
    except sqlite3.OperationalError as error:
        assert "readonly" in str(error)
    else:
        raise AssertionError("Database was writable")
executed = json.loads(Path("/tmp/executed.ipynb").read_text())
assert executed["cells"][-1]["outputs"][0]["text"] == ["104 saved bars match SQL.\\n"]
"""
        run("exec", "-T", "jupyter", "python", "-c", validation)
        image = run("images", "-q", "jupyter", capture=True).strip()
        self._exercise_simulation(image)
        private = (notebooks / "private.ipynb").read_bytes()

        run("up", "--detach", "--force-recreate")
        page = self._open(app_port)
        self._submit(page, "2026-10-05", "2026-10-08")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("104 already saved")
        self._assert_login_required(endpoint)
        self.assertEqual([entry["name"] for entry in contents()], ["private.ipynb"])
        self.assertEqual((notebooks / "private.ipynb").read_bytes(), private)
        self.assertEqual(self._prices(), saved)
        self.assertEqual(len(self._recorded()), 2)

    def _exercise_simulation(self, image):
        """Execute the clean teaching example twice in isolated offline kernels."""
        script = r"""
import json
import nbformat
from hashlib import sha256
from html.parser import HTMLParser
from nbclient import NotebookClient
from pathlib import Path

source = Path("/opt/tape-deck/simulation.ipynb")
database = source.with_name("example.sqlite3")
before = sha256(database.read_bytes()).digest()
book = nbformat.read(source, as_version=4)
check = '''
from pathlib import Path
import json
import os
assert not any(k.startswith("APCA_") for k in os.environ)
assert not Path("/run/secrets/alpaca_token").exists()
assert sim.complete and str(sim.cash) == "10097.90"
assert sim.show_fills().time.astype(str).tolist() == ["10:30:00", "11:15:00"]
assert sim.show_trades().net.astype(str).tolist() == ["97.90"]
print(json.dumps([frame.drop(columns="run_id").to_csv(index=False)
                  for frame in (sim.show_fills(), sim.show_trades(), sim.show_pnl())]))
'''
book.cells.append(nbformat.v4.new_code_cell(check))
NotebookClient(book, kernel_name="python3", timeout=60).execute()
class Markers(HTMLParser):
    "Collect only actual execution markers embedded in notebook output."

    def handle_starttag(self, tag, attrs):
        "Keep each marker's time, price and identity."
        values = dict(attrs)
        if "data-fill-id" in values:
            markers.append(values)

outputs = [o for c in book.cells for o in c.get("outputs", [])]
html = outputs[0].get("data", {}).get("text/html", "")
assert "+$97.90" in html and "10:15" in html and "11:00" in html, "Missing performance report"
assert 'data-shares="0,10,0"' in html and 'type="radio"' in html
markers = []
Markers().feed(html)
assert [(m["data-fill-id"], m["data-price"], m["data-at"]) for m in markers] == [
    ("1", "100", "2026-10-05T14:30:00+00:00"),
    ("2", "110", "2026-10-05T15:15:00+00:00"),
]
assert before == sha256(database.read_bytes()).digest()
print(book.cells[-1].outputs[0].text)
"""
        command = ["docker", "run", "--rm", "--network", "none", image, "python", "-c", script]
        results = [subprocess.check_output(command, text=True, timeout=120) for _ in range(2)]
        self.assertEqual(json.loads(results[0]), json.loads(results[1]))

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
