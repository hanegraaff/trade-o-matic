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


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.data = self.directory / "data"
        self.data.mkdir()
        self.database = self.data / "prices.sqlite3"
        self.calls = self.data / "calls.jsonl"
        browser = self.enterContext(sync_playwright()).chromium.launch()
        self.addCleanup(browser.close)
        self.browser = browser

    def _open(self, port, process=None, log=None):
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

    def _submit(self, page, start, end, ticker="NVDA"):
        page.get_by_label("Ticker", exact=True).fill(ticker)
        page.get_by_label("Start date", exact=True).fill(start)
        page.get_by_label("End date", exact=True).fill(end)
        page.get_by_role("button", name="Download", exact=True).click()

    def _recorded(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def _prices(self):
        with closing(sqlite3.connect(self.database)) as db:
            return db.execute("SELECT * FROM bars ORDER BY timestamp_utc").fetchall()

    def test_first_run(self):
        port = _available_port()
        log = self.directory / "app.log"
        with log.open("w") as output:
            server = subprocess.Popen(
                [sys.executable, str(FIXTURE), str(self.data), str(port)],
                cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
            )
        self.addCleanup(_stop, server)
        page = self._open(port, server, log)
        expect(page.locator("input:visible, button:visible, a[href]:visible")).to_have_count(4)

        self._submit(page, "2026-10-10", "2026-10-11")
        expect(page.get_by_role("status")).to_contain_text("No regular-session bars are due")
        self.assertEqual(self._recorded(), [])

        self._submit(page, "2026-10-05", "2026-10-07", ticker="FAIL")
        expect(page.get_by_role("status")).to_contain_text("Alpaca rejected the data credential")
        expect(page.get_by_label("Ticker", exact=True)).to_have_value("FAIL")
        expect(page.get_by_label("Start date", exact=True)).to_have_value("2026-10-05")
        expect(page.get_by_label("End date", exact=True)).to_have_value("2026-10-07")

        self._submit(page, "2026-10-05", "2026-10-07")
        expect(page.get_by_role("status")).to_contain_text("78 bars added")
        saved = self._prices()
        self.assertEqual(len(saved), 78)

        self._submit(page, "2026-10-06", "2026-10-09")
        expect(page.get_by_role("status")).to_contain_text("52 bars added")
        self.assertEqual(self._recorded()[-1]["start"], "2026-10-08T13:30:00Z")
        self.assertEqual(self._prices()[:78], saved)

        self._submit(page, "2026-10-05", "2026-10-09")
        expect(page.get_by_role("status")).to_contain_text("130 already saved")
        expect(page.get_by_role("status")).to_contain_text("0 HTTP attempts")
        self.assertEqual(len(self._recorded()), 3)

        self._submit(page, "2026-10-05", "2026-10-05", ticker="EMPTY")
        expect(page.get_by_role("status")).to_contain_text("Alpaca returned no bars")
        self._submit(page, "2026-10-05", "2026-10-05", ticker="EMPTY")
        expect(page.get_by_role("status")).to_contain_text("0 HTTP attempts")
        page.get_by_role("button", name="Retry empty range").click()
        expect(page.get_by_role("status")).to_contain_text("26 bars added")
        self.assertEqual(len(self._recorded()), 5)

    @unittest.skipUnless(os.environ.get("TAPE_DECK_TEST_DOCKER") == "1", "enable with TAPE_DECK_TEST_DOCKER=1")
    def test_recreate_container(self):
        port = _available_port()
        secret = self.directory / "empty-token"
        secret.touch(mode=0o600)
        fixture_compose = self.directory / "fixture.json"
        fixture_compose.write_text(json.dumps({"services": {"tape-deck": {
            "command": ["python", "/test-fixture/fake_alpaca.py", "/data", "8080"],
            "volumes": [f"{FIXTURE}:/test-fixture/fake_alpaca.py:ro"],
        }}}))
        project = "tape-deck-test-" + self.directory.name.lower()
        compose = ["docker", "compose", "-p", project, "-f", "compose.yaml"]
        fixture = [*compose, "-f", str(fixture_compose)]
        environment = {
            **os.environ,
            "TAPE_DECK_PORT": str(port),
            "TAPE_DECK_DATA_DIR": str(self.data),
            "TAPE_DECK_TOKEN_FILE": str(secret),
            "TAPE_DECK_UID": str(os.getuid()),
            "TAPE_DECK_GID": str(os.getgid()),
        }

        def run(command, *args):
            subprocess.run([*command, *args], cwd=ROOT, env=environment, check=True, timeout=240)

        self.addCleanup(run, fixture, "down", "--remove-orphans")
        with TemporaryDirectory(prefix="tape-deck-context-", dir=ROOT / "src") as directory:
            marker = Path(directory) / "private.log"
            marker.write_text("synthetic build context marker")
            run(compose, "up", "--build", "--detach")
            run(compose, "exec", "-T", "tape-deck", "test", "!", "-e", f"/app/{marker.parent.relative_to(ROOT)}")
        page = self._open(port)
        self._submit(page, "2026-10-10", "2026-10-11")
        expect(page.get_by_role("status")).to_contain_text("No regular-session bars are due")
        page.close()

        run(fixture, "up", "--detach", "--force-recreate")
        page = self._open(port)
        self._submit(page, "2026-10-05", "2026-10-07")
        expect(page.get_by_role("status")).to_contain_text("78 bars added")
        self._submit(page, "2026-10-06", "2026-10-09")
        expect(page.get_by_role("status")).to_contain_text("52 bars added")
        page.close()
        saved = self._prices()
        self.assertEqual(len(saved), 130)
        self.assertEqual(len({row[:2] for row in saved}), 130)
        self.assertEqual(len(self._recorded()), 2)

        run(fixture, "up", "--detach", "--force-recreate")
        page = self._open(port)
        self._submit(page, "2026-10-05", "2026-10-09")
        expect(page.get_by_role("status")).to_contain_text("130 already saved")
        self.assertEqual(len(self._recorded()), 2)
        self.assertEqual(self._prices(), saved)


def _available_port():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


def _stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
