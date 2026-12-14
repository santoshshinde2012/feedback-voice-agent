# Testing and verification

[Documentation](README.md) · [Live setup](live-setup.md) · [Architecture](architecture.md) · [Operations](operations.md)

Use the smallest check that covers the change. The default suite runs without paid providers. The two live targets can spend money even when the Studio is in demo mode.

| Goal | Command | Provider access | Server and storage |
| --- | --- | --- | --- |
| Check Python behavior | `make test` | None | Test fixtures |
| Verify a change before review | `make check` | None | Test fixtures and a fresh frontend build |
| Check individual integrations | `make verify-live` | Metered where keys exist | Local API check uses an existing server. Extraction uses temporary storage. |
| Exercise both live WebRTC pipelines | `make test-e2e` | OpenAI and Krisp Cloud required, metered | Separate loopback process, temporary database and logs |
| Verify microphone, playback and permission prompts | [Manual live call](live-setup.md#make-a-call) | Metered | Running Studio and its configured database |

## Offline checks

From the repository root, use Python 3.12, Node.js 22.14+ with npm and Make. Setup downloads dependencies and builds the Studio.

```bash
make setup PYTHON=python3.12
make check
```

The [Makefile](../Makefile) runs pytest, `pip check`, Ruff lint and format checks, strict mypy over `src`, `tests` and `scripts`, Vitest, TypeScript and the production Vite build. The [pytest defaults](../pyproject.toml) exclude the `e2e` marker. A new build replaces `web/dist`.

For a focused rerun after setup, choose the relevant command.

```bash
.venv/bin/python -m pytest -q tests/test_architecture.py tests/test_*_contract.py
.venv/bin/python -m pytest -q tests/test_demo_e2e.py tests/test_api.py
.venv/bin/python -m pytest -q tests/test_pipecat_assembly.py tests/test_live_offer.py tests/test_media_lifecycle.py tests/test_failover.py
.venv/bin/python -m pytest -q tests/test_backup.py tests/test_production.py tests/test_privacy_and_config.py
.venv/bin/python -m pytest -q tests/test_docs_timeless.py
(cd web && npm test && npm run build)
```

The [API tests](../tests/test_api.py) exercise all 18 combinations of three scenarios, three routes and two pipeline modes. They compare streamed turns and telemetry with the saved report and check the exports. [Assembly tests](../tests/test_pipecat_assembly.py) construct Pipecat processors without placing calls. Check provider access and actual audio separately.

## Test a clean Studio

Use a fresh database to keep demo calls out of the operator’s report totals. Choose an unused loopback port. This example clears provider keys for the launched process and leaves existing configuration files untouched.

```bash
umask 077
test_dir=$(mktemp -d "$HOME/feedback-test.XXXXXXXX") &&
  printf 'Test database at %s\n' "$test_dir/feedback.db" &&
  OPENAI_API_KEY= KRISP_API_KEY= KRISP_VIVA_API_KEY= KRISP_VIVA_FILTER_MODEL_PATH= \
  FEEDBACK_AGENT_REQUIRE_LIVE=0 FEEDBACK_AGENT_CORS_ORIGINS= \
  HOST=127.0.0.1 PORT=7866 SQLITE_PATH="$test_dir/feedback.db" make app
```

In a second terminal, confirm storage readiness and check that the new database has zero calls.

```bash
curl -fsS http://127.0.0.1:7866/api/ready
curl -fsS http://127.0.0.1:7866/api/feedback/stats
```

1. Open the [test Studio](http://127.0.0.1:7866/) and run [Noisy Café](README.md#run-a-scripted-interview) once. Expect **Saved**, a login report with **4/5** and one session in [test reports](http://127.0.0.1:7866/reports).
2. Check that search, filters and **Reset** change the session list while totals stay global. Open the transcript. Compare the Markdown and JSON downloads with the selected session.
3. Run the [API examples](api.md) with `base=http://127.0.0.1:7866` in place of the default. The two POST examples should bring the total to three. Replaying the event stream should leave it at three.
4. For a UI change, check narrow and wide layouts, keyboard focus, call controls and transcript expansion. Verify the reports page remains usable with a long transcript.
5. Stop the test server with Ctrl+C. The printed directory remains available for inspection or a [recovery drill](operations.md#back-up-and-restore-reports). Remove only the disposable test files when finished.

## Provider checks

**These commands can incur charges.** Read [live setup](live-setup.md) first. Keep credentials in a private `.env` or set `ENV_FILE` to a private file outside the checkout. Review the selected credentials before running a target.

| Target | Credential precedence |
| --- | --- |
| `make verify-live` | An explicit `ENV_FILE` overrides matching shell values. With the default `.env`, existing shell values win. |
| `make test-e2e` | Nonempty shell values override the selected file, which defaults to `.env`. |

### Check individual services

Start the Studio separately to include the local API check. If it uses a custom port, set `VERIFY_BASE_URL` to its loopback URL. Otherwise the script uses `PORT` or 7865.

```bash
make verify-live
```

The [verification script](../scripts/verify_live_e2e.py) probes configured services independently of the selected Studio route. Providing a Cloud key can trigger a Cloud request even if the UI uses Raw Mic.

| Output row | What it checks |
| --- | --- |
| `openai_modular` | Generate sample speech, transcribe it, call chat, extract a report and exercise temporary SQLite storage |
| `openai_realtime` | Establish an OpenAI Realtime session |
| `krisp_cloud` | Send generated audio through the Cloud cleaner |
| `local_api` | Read health and configuration and check rejection of an invalid WebRTC offer against the running server |

Read each row. `FAIL` produces a nonzero exit code. Missing credentials or an unreachable Studio can yield `SKIPPED`. The command can exit successfully with every row skipped. The speech fixture uses the HTTP `gpt-4o-mini-tts` model. The live Modular pipeline uses a separate Realtime TTS service, so a passing probe cannot establish live playback.

### Run generated speech through WebRTC

Use a built checkout with `OPENAI_API_KEY` **and** `KRISP_API_KEY`. Missing credentials fail this target. No existing server is required.

```bash
make test-e2e
```

The [real integration suite](../tests/test_e2e_real.py) starts its own loopback server on a free port. It sends generated speech through Krisp Cloud and checks Split Path calls with both Modular and Realtime. Assertions cover session completion, the stored report, transcript, telemetry, exports, demo streaming and local request guards. The suite stops its own server afterward. Treat temporary test logs and reports as private.

A generated call bypasses browser permissions and physical audio hardware. For a release that changes live behavior, also [make a microphone call](live-setup.md#make-a-call) on the intended workstation. If using VIVA, verify it separately. The generated suite selects Cloud.

## Release checks

- Run `make check` from the revision being reviewed. Rebuild after any subsequent frontend changes.
- Check the [CI workflow](../.github/workflows/check.yml) for both jobs. `verify` runs setup and the offline checks. `container` builds Compose, waits for readiness, verifies the Studio root and saves a Raw Mic demo in an empty disposable volume.
- For storage changes, [restore a verified backup](operations.md#back-up-and-restore-reports) and compare a known report. The CI container job discards its volume. Keep real report volumes separate.
- Record which live checks ran, which were skipped and why. Share request IDs and redacted failure details. Keep keys, SDP, transcripts and raw logs private.
