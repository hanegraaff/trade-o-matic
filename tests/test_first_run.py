"""Drive the real NiceGUI form against synthetic responses and a fixed clock."""

from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).with_name("fake_alpaca.py")


class BrowserHarness(unittest.TestCase):
    """Provide a temporary database, app and browser for acceptance checks."""

    def setUp(self):
        """Create an isolated data directory and launch Chromium."""
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.data = self.directory / "data"
        self.data.mkdir()
        self.database = self.data / "equity-history.sqlite3"
        self.calls = self.data / "calls.jsonl"
        self.token_file = self.directory / "data-token"
        self.token_file.write_text("synthetic-data-token")
        self.token_file.chmod(0o600)
        browser = self.enterContext(sync_playwright()).chromium.launch()
        self.addCleanup(browser.close)
        self.browser = browser

    def _boot(self, *fixture_args):
        """Start the synthetic server and open the production entry point."""
        port = _available_port()
        log = self.directory / "app.log"
        with log.open("w") as output:
            server = subprocess.Popen(
                [sys.executable, str(FIXTURE), str(self.data), str(port), *fixture_args],
                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
            )
        self.addCleanup(_stop, server)
        return self._open(port, server, log)

    def _open(self, port, process=None, log=None):
        """Wait for the server and for the browser to finish connecting."""
        url = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if process is not None and process.poll() is not None:
                self.fail(f"Fixture server exited with {process.returncode}\n{log.read_text()}")
            try:
                with urlopen(url, timeout=1):
                    break
            except (OSError, URLError):
                time.sleep(0.1)
        else:
            self.fail(f"tape-deck did not start at {url}")
        page = self.browser.new_page()
        page.goto(url)
        page.wait_for_function("() => window.did_handshake === true")
        return page

    def _submit(self, page, start, end, pair=None):
        """Submit an inclusive range, entering a pair only on the pair form."""
        if pair is not None:
            page.get_by_label("Ticker", exact=True).fill(pair)
        page.get_by_label("Start date (ET)", exact=True).fill(start)
        page.get_by_label("End date (ET)", exact=True).fill(end)
        page.get_by_role("button", name="Download" if pair is not None else "Download range", exact=True).click()

    def _recorded(self):
        """Read the synthetic exchange requests made during the test."""
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def _prices(self):
        """Read AAPL price rows in chronological order."""
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute("SELECT * FROM bars WHERE symbol = 'AAPL' ORDER BY timestamp_utc").fetchall()

class FirstRunTests(BrowserHarness):
    """Verify the empty-store workflow and container persistence."""

    def test_first_run(self):
        """Download, extend, repeat, and retry ranges through the browser."""
        page = self._boot()
        expect(page.locator("input:visible, button:visible, a[href]:visible")).to_have_count(4)

        self._submit(page, "2026-12-14", "2026-12-15", pair="AAPL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("No eligible bars are due")
        self.assertEqual(self._recorded(), [])

        self._submit(page, "2026-10-08", "2026-10-09", pair="MSFT")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("52 bars added")
        self.assertEqual(self._recorded()[-1]["symbols"], "MSFT")

        page.get_by_role("button", name="Add ticker").click()
        self._submit(page, "2026-10-05", "2026-10-07", pair="FAIL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("Alpaca denied access")
        expect(page.get_by_label("Ticker", exact=True)).to_have_value("FAIL")
        expect(page.get_by_label("Start date (ET)", exact=True)).to_have_value("2026-10-05")
        expect(page.get_by_label("End date (ET)", exact=True)).to_have_value("2026-10-07")

        self._submit(page, "2026-10-05", "2026-10-07", pair="AAPL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("78 bars added")
        saved = self._prices()
        self.assertEqual(len(saved), 78)

        self._submit(page, "2026-10-06", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("52 bars added")
        self.assertEqual(self._recorded()[-1]["start"], "2026-10-08T13:30:00.000000Z")
        self.assertEqual(self._prices()[:78], saved)

        self._submit(page, "2026-10-05", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("130 already saved")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("0 HTTP attempts")
        self.assertEqual(len(self._recorded()), 4)

        page.get_by_role("button", name="Add ticker").click()
        self._submit(page, "2026-10-05", "2026-10-05", pair="EMPTY")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("Alpaca returned no bars")
        self._submit(page, "2026-10-05", "2026-10-05", pair="EMPTY")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("0 HTTP attempts")
        page.get_by_role("button", name="Retry empty range").click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("26 bars added")
        self.assertEqual(len(self._recorded()), 6)

    def test_default_trading_dates_can_be_submitted_without_editing(self):
        """Default both date inputs to the current Eastern date and allow immediate submission."""
        page = self._boot("2026-12-18T00:30:00+00:00")
        page.get_by_label("Ticker", exact=True).fill("NVDA")
        start = page.get_by_label("Start date (ET)", exact=True)
        end = page.get_by_label("End date (ET)", exact=True)
        expect(start).to_have_value("2026-12-17")
        expect(end).to_have_value("2026-12-17")
        page.get_by_role("button", name="Download", exact=True).click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("26 bars added")
        calls = self._recorded()
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0]["symbols"], calls[0]["start"], calls[0]["end"]),
                         ("NVDA", "2026-12-17T14:30:00.000000Z", "2026-12-17T20:45:00.000000Z"))

        page.get_by_role("button", name="Add ticker").click()
        expect(start).to_have_value("2026-12-17")
        expect(end).to_have_value("2026-12-17")

    def test_download_uses_visible_date_inputs(self):
        """Use native dates even when browser restore or input changes emit no model event."""
        page = self._boot()
        page.get_by_label("Ticker", exact=True).fill("AAPL")
        start = page.get_by_label("Start date (ET)", exact=True)
        end = page.get_by_label("End date (ET)", exact=True)
        result = page.get_by_role("status", name="Download result")

        start.evaluate("(input) => { input.value = '2026-10-05' }")
        end.evaluate("(input) => { input.value = '2026-10-06' }")
        expect(start).to_have_value("2026-10-05")
        expect(end).to_have_value("2026-10-06")
        page.get_by_role("button", name="Download", exact=True).click()
        expect(result).to_contain_text("52 bars added")
        expect(start).to_have_value("2026-10-05")
        expect(end).to_have_value("2026-10-06")
        self.assertEqual(len(self._prices()), 52)

        page.get_by_role("button", name="Download range", exact=True).click()
        expect(result).to_contain_text("52 already saved")
        expect(result).to_contain_text("0 HTTP attempts")
        self.assertEqual(len(self._recorded()), 1)

        start.evaluate("(input) => { input.value = '2026-10-07' }")
        end.evaluate("(input) => { input.value = '2026-10-09' }")
        page.get_by_role("button", name="Download range", exact=True).click()
        expect(result).to_contain_text("78 bars added")
        self.assertEqual(len(self._prices()), 130)
        self.assertEqual([call["start"] for call in self._recorded()],
                         ["2026-10-05T13:30:00.000000Z", "2026-10-07T13:30:00.000000Z"])

        end.evaluate("(input) => { input.value = '' }")
        page.get_by_role("button", name="Download range", exact=True).click()
        expect(result).to_contain_text("Enter a start date and an end date.")
        self.assertEqual(len(self._recorded()), 2)

    @unittest.skipUnless(os.environ.get("TAPE_DECK_TEST_DOCKER") == "1", "enable with TAPE_DECK_TEST_DOCKER=1")
    def test_recreate_container(self):
        """Recreate the real app and confirm prices and schema identity persist."""
        port = _available_port()
        previous = self.data / "prices.sqlite3"
        with closing(sqlite3.connect(previous)) as db, db:
            db.executescript("CREATE TABLE bars (symbol TEXT); INSERT INTO bars VALUES ('OLD'); PRAGMA user_version = 1;")
        previous_bytes = previous.read_bytes()
        fixture_compose = self.directory / "fixture.json"
        fixture_compose.write_text(json.dumps({"services": {"tape-deck": {
            "command": ["python", "/test-fixture/fake_alpaca.py", "/data", "8080"],
            "volumes": [f"{FIXTURE}:/test-fixture/fake_alpaca.py:ro"],
        }}}))
        project = "tape-deck-test-" + self.directory.name.lower().replace("_", "-")
        compose = ["docker", "compose", "-p", project, "-f", "compose.yaml"]
        fixture = [*compose, "-f", str(fixture_compose)]
        environment = {
            **os.environ,
            "TAPE_DECK_PORT": str(port),
            "TAPE_DECK_DATA_DIR": str(self.data),
            "TAPE_DECK_TOKEN_FILE": str(self.token_file),
            "APCA_API_KEY_ID": "", "APCA_API_SECRET_KEY": "",
            "TAPE_DECK_UID": str(os.getuid()),
            "TAPE_DECK_GID": str(os.getgid()),
        }

        def run(command, *args):
            """Run a bounded Compose operation against the temporary project."""
            subprocess.run([*command, *args], cwd=ROOT, env=environment, check=True, timeout=240)

        self.addCleanup(run, fixture, "down", "--remove-orphans")
        with TemporaryDirectory(prefix="tape-deck-context-", dir=ROOT / "src") as directory:
            marker = Path(directory) / "private.log"
            marker.write_text("synthetic build context marker")
            run(compose, "up", "--build", "--detach")
            run(compose, "exec", "-T", "tape-deck", "test", "!", "-e", f"/app/{marker.parent.relative_to(ROOT)}")
        page = self._open(port)
        self._submit(page, "2050-10-10", "2050-10-11", pair="AAPL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("No eligible bars are due")
        page.close()

        run(fixture, "up", "--detach", "--force-recreate")
        page = self._open(port)
        self._submit(page, "2026-10-08", "2026-10-09", pair="MSFT")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("52 bars added")
        page.get_by_role("button", name="Add ticker").click()
        self._submit(page, "2026-10-05", "2026-10-07", pair="AAPL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("78 bars added")
        self._submit(page, "2026-10-06", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("52 bars added")
        page.close()
        saved = self._prices()
        self.assertEqual(len(saved), 130)
        self.assertEqual(len({row[:2] for row in saved}), 130)
        self.assertEqual({row[8] for row in saved}, {1234})
        self.assertEqual(len(self._recorded()), 3)

        run(fixture, "up", "--detach", "--force-recreate")
        page = self._open(port)
        self._submit(page, "2026-10-05", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("130 already saved")
        page.get_by_role("link", name="SQL workspace").click()
        page.get_by_role("button", name="Run query").click()
        expect(page.get_by_role("status", name="Query result")).to_have_text("100 rows · truncated")
        prices = page.get_by_role("region", name="Results")
        expect(prices.get_by_role("cell", name="1234", exact=True).first).to_be_visible()
        self.assertEqual(len(self._recorded()), 3)
        self.assertEqual(self._prices(), saved)
        self.assertEqual(previous.read_bytes(), previous_bytes)


def _available_port():
    """Ask the OS for a loopback port for this test server."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def _stop(process):
    """Stop the test server, escalating if it misses its shutdown deadline."""
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
