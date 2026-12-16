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
FIXTURE = Path(__file__).with_name("fake_binance_us.py")


class BrowserHarness(unittest.TestCase):
    """Provide a temporary database, app and browser for acceptance checks."""

    def setUp(self):
        """Create an isolated data directory and launch Chromium."""
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.data = self.directory / "data"
        self.data.mkdir()
        self.database = self.data / "binance-us-spot.sqlite3"
        self.calls = self.data / "calls.jsonl"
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
            page.get_by_label("Pair", exact=True).fill(pair)
        page.get_by_label("Start date (UTC)", exact=True).fill(start)
        page.get_by_label("End date (UTC)", exact=True).fill(end)
        page.get_by_role("button", name="Download" if pair is not None else "Download range", exact=True).click()

    def _recorded(self):
        """Read the synthetic exchange requests made during the test."""
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def _prices(self):
        """Read BTCUSD price rows in chronological order."""
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute("SELECT * FROM bars WHERE symbol = 'BTCUSD' ORDER BY timestamp_utc").fetchall()

class FirstRunTests(BrowserHarness):
    """Verify the empty-store workflow and container persistence."""

    def test_first_run(self):
        """Download, extend, repeat, and retry ranges through the browser."""
        page = self._boot()
        expect(page.locator("input:visible, button:visible, a[href]:visible")).to_have_count(4)

        self._submit(page, "2026-12-14", "2026-12-15", pair="BTCUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("No closed candles are due")
        self.assertEqual(self._recorded(), [])

        self._submit(page, "2026-10-10", "2026-10-11", pair="ETHUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("192 candles added")
        self.assertEqual(self._recorded()[-1]["symbol"], "ETHUSD")

        page.get_by_role("button", name="Add pair").click()
        self._submit(page, "2026-10-05", "2026-10-07", pair="FAIL")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("Binance.US denied access")
        expect(page.get_by_label("Pair", exact=True)).to_have_value("FAIL")
        expect(page.get_by_label("Start date (UTC)", exact=True)).to_have_value("2026-10-05")
        expect(page.get_by_label("End date (UTC)", exact=True)).to_have_value("2026-10-07")

        self._submit(page, "2026-10-05", "2026-10-07", pair="BTCUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("288 candles added")
        saved = self._prices()
        self.assertEqual(len(saved), 288)

        self._submit(page, "2026-10-06", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("192 candles added")
        self.assertEqual(self._recorded()[-1]["startTime"], "1791417600000")
        self.assertEqual(self._prices()[:288], saved)

        self._submit(page, "2026-10-05", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("480 already saved")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("0 HTTP attempts")
        self.assertEqual(len(self._recorded()), 4)

        page.get_by_role("button", name="Add pair").click()
        self._submit(page, "2026-10-05", "2026-10-05", pair="EMPTY")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("Binance.US returned no candles")
        self._submit(page, "2026-10-05", "2026-10-05", pair="EMPTY")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("0 HTTP attempts")
        page.get_by_role("button", name="Retry empty range").click()
        expect(page.get_by_role("status", name="Download result")).to_contain_text("96 candles added")
        self.assertEqual(len(self._recorded()), 6)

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
            "command": ["python", "/test-fixture/fake_binance_us.py", "/data", "8080"],
            "volumes": [f"{FIXTURE}:/test-fixture/fake_binance_us.py:ro"],
        }}}))
        project = "tape-deck-test-" + self.directory.name.lower().replace("_", "-")
        compose = ["docker", "compose", "-p", project, "-f", "compose.yaml"]
        fixture = [*compose, "-f", str(fixture_compose)]
        environment = {
            **os.environ,
            "TAPE_DECK_PORT": str(port),
            "TAPE_DECK_DATA_DIR": str(self.data),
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
        self._submit(page, "9999-10-10", "9999-10-11", pair="BTCUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("No closed candles are due")
        page.close()

        run(fixture, "up", "--detach", "--force-recreate")
        page = self._open(port)
        self._submit(page, "2026-10-10", "2026-10-11", pair="ETHUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("192 candles added")
        page.get_by_role("button", name="Add pair").click()
        self._submit(page, "2026-10-05", "2026-10-07", pair="BTCUSD")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("288 candles added")
        self._submit(page, "2026-10-06", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("192 candles added")
        page.close()
        saved = self._prices()
        self.assertEqual(len(saved), 480)
        self.assertEqual(len({row[:2] for row in saved}), 480)
        self.assertEqual({row[8] for row in saved}, {"0.00000001"})
        self.assertEqual(len(self._recorded()), 3)

        run(fixture, "up", "--detach", "--force-recreate")
        page = self._open(port)
        self._submit(page, "2026-10-05", "2026-10-09")
        expect(page.get_by_role("status", name="Download result")).to_contain_text("480 already saved")
        page.get_by_role("link", name="SQL workspace").click()
        page.get_by_role("button", name="Run query").click()
        expect(page.get_by_role("status", name="Query result")).to_have_text("100 rows · truncated")
        prices = page.get_by_role("region", name="Results")
        expect(prices.get_by_role("cell", name="0.00000001", exact=True).first).to_be_visible()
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
