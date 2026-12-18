# Alpaca equity history implementation plan

[Approved design](../specs/2026-12-17-alpaca-equity-history-design.md)

Use the existing tape-deck branch workflow and the ordinary test command. Baseline `0aabadd` ran 46 tests with 44 passing and two Docker checks skipped.

### Task 1: Session schedule and request planning

- [x] Add failing cases to `tests/test_planner.py` for the Thanksgiving range, an in-progress day, DST and windows across a closed weekend. Compare with literal UTC opens and literal counts.
- [x] Update `schedule.py` to expose `sessions(start, end)` and `eligible_slots(start, end, now)` with session metadata and a 15-minute delay. Update `planner.py` for inclusive bar opens and trading-session adjacency.
- [x] Run the planner tests and verify the new cases pass.

### Task 2: Canonical storage, provider and readers

- [x] Write the Alpaca HTTP fixture and exercise download credentials, bounded paging, retries, deduplication, checked gaps, and read parity using a temporary database. Expect 78 bars for Oct 5–7, 52 additional bars through Oct 9, and 0 calls to repeat.
- [x] Implement `Alpaca.pages` with a data-only credential, fixed feed, sanitized errors and exact bar validation. Adapt the existing download worker. Update `schema.sql`, `Store`, public SQL queries and Python readers for the session-date contract and source metadata.
- [x] Verify the unit and SQLite tests, including incompatible database and hot journal preservation.

### Task 3: UI, Docker and Jupyter

- [x] Adapt the browser fixtures and checks to tickers and market sessions. Check closed dates are inert, early closes can complete, pending bars remain distinct, and gap repairs and SQL work on the same data.
- [x] Wire the app, data token mount, session calendar, notebook sample and README to the equity database. Update Compose fixture checks to cover namespace and credential isolation.
- [x] Run `python3 -m unittest discover -s tests -v` with the project dependencies. Enable the Docker checks when the daemon is available. Verify changed Python docstrings and `git diff --check`.
- [x] Request independent spec and code review against the baseline and candidate.
- [x] Publish [PR #11](https://github.com/hanegraaff/trade-o-matic/pull/11) with the acceptance evidence.

## Acceptance evidence

- Implementation candidate `5f8a5ca4ffad410dc7b6b9659ee0650a5bc96858` against baseline `0aabaddc60b75be89ac3d11355a81d8223e3ff4d`.
- `TAPE_DECK_TEST_DOCKER=1 PYTHONPATH=src ../tape-deck-sprint-1/.venv/app/bin/python -m unittest discover -s tests -v` completed with 49 passing tests, including Chromium browser checks, both real Docker container recreation checks and executed Jupyter notebook parity against synthetic prices.
- Independent review used four separate synthetic tests for the literal Thanksgiving session counts, daylight saving and extended-hour filtering, interrupted pagination and recovery, SQL/reader parity and invalid numeric response handling. Additional pacing checks covered reset-time and Retry-After handling. The first review found an unrepresentable decimal exception. The developer corrected it, added a discoverable regression test, and the reviewer reran the original independent tests on the revised candidate. All four passed.
- Independent verdicts for the revised implementation are **spec PASS** and **code quality PASS**, with no blocking findings.
- Python docstrings were checked with AST inspection and `git diff --check` passed. Public previews show only independently generated synthetic prices. Real Alpaca provider verification remains pending authorized access and private retention.

### Final implementation and publication

- Follow-up fixes captured native date values during submission, added API key configuration through the ignored `.env` file, and explicitly initialized both dates in Eastern Time for WebKit. Each change received a passing independent spec and code-quality review.
- Final local implementation revision `cf169f3616fc9a0e115f98c6022a5fa5b6732cff`. The fresh project test command with Python 3.13, `TAPE_DECK_TEST_DOCKER=1` and real API key variables unset passed all **54 tests** in 40.326 seconds. Both Docker checks, synthetic notebook execution, credential isolation and the date regression tests passed. Independent WebKit tests confirmed the displayed date values, keyboard submission and historical range editing.
- The initial published implementation commit `4ec3a9c3af3f898484f5b17d93ed7a7677780251` was created through the GitHub connector using the exact reviewed local tree `f081a1e1d596d88c7352c60a27127fbf490a98bf`. Git's HTTPS credential helper did not return credentials for the local push.
- [PR #11](https://github.com/hanegraaff/trade-o-matic/pull/11) is open for Mark's review. The live provider response comparison and private-retention release check remain pending.
