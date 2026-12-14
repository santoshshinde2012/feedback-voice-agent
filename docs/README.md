# Feedback Voice Agent documentation

Use Voice Studio to run a feedback interview, review the transcript and export a customer satisfaction (CSAT) report. The application is designed for one trusted operator on a private workstation. Anyone with access to its control API can read reports and start paid calls.

| I want to… | Start here |
| --- | --- |
| Try the Studio without a microphone or keys | [Run a scripted interview](#run-a-scripted-interview) |
| Take a microphone call | [Live setup](live-setup.md) |
| Integrate a local client | [HTTP API, events and WebRTC](api.md) |
| Understand the code or add a provider | [Architecture and dependency rules](architecture.md) |
| Test a change or verify a release | [Testing guide](testing.md) |
| Deploy, diagnose or recover the service | [Operations](operations.md) · [Backup and recovery](operations.md#back-up-and-restore-reports) |

## Run a scripted interview

From the repository root, use Python 3.12, Node.js 22.14+ with npm, Make and a POSIX shell. Installation downloads dependencies. The scripted interview itself makes no calls to OpenAI or Krisp.

```bash
make setup PYTHON=python3.12
make app
```

1. Open [Voice Studio](http://127.0.0.1:7865/). Under **Input mode**, select **$0 Demo** even if live credentials are available.
2. Choose **Modular** and **Krisp Split Path**. On phones, tap the row below **Input mode** to expand these settings. The **Audio routing** preview illustrates which signal each stage receives.
3. Select **Run $0 Demo Call**. The initial scenario is **Noisy Café**. Wait for **Saved**, then choose **View report** and **Show transcript**.
4. Check the summary against the caller’s words. The caller describes a freeze after fingerprint login, gives a score of **4/5** and agrees to follow-up.
5. Enter `login` and select **Search** to find similar reports. Select **Reset** to clear the filters. Return to Voice Studio to try another script. Selecting a scenario starts it immediately.

**End** stops demo playback in the browser. The server can still finish and save the report. Each run creates a separate session and contributes to the report totals.

![Voice Studio with the free demo selected, a preview of Split Path audio routing and three playable scenarios](assets/studio.png)

[Watch the scripted walkthrough](assets/demo.gif) to see the call, the saved report and the expanded transcript.

### Expected reports

| Studio scenario | API value | Product area | CSAT | Sentiment | Follow-up permitted |
| --- | --- | --- | --- | --- | --- |
| Noisy Café | `noisy_cafe` | login | 4/5 | Mixed | Yes |
| Open Office | `open_office` | reporting | 4/5 | Positive | Yes |
| Quiet Checkout | `quiet_checkout` | checkout | 5/5 | Positive | No |

### Compare audio routes

Repeat **Noisy Café** with each route while keeping the pipeline fixed. These are deterministic results from the script. They illustrate how turn detection and transcription can disagree.

| Route | False barge-ins | Clipped words | Leaked words |
| --- | ---: | ---: | ---: |
| Raw Mic | 1 | 0 | 7 |
| Krisp Isolation | 0 | 1 | 0 |
| Krisp Split Path | 0 | 0 | 7 |

With Split Path, the agent can keep speaking through a background conversation while the speech model still receives those words. In a real call, use a quiet room and read the [audio routing and fallback rules](architecture.md#audio-routing). Live audio lacks the script’s speaker labels, so a zero counter cannot establish that the room was quiet.

## Review and export feedback

- In [Feedback Reports](http://127.0.0.1:7865/reports), **Search** matches the summary, product area and transcript. On phones, open **Filters** for sentiment, route and pipeline. Selecting a filter also applies the text in the search box. **Reset** clears everything.
- Use the arrow keys in **Sessions** to change reports. Selecting a different session closes the previous transcript. The sidebar lists recent calls independently of the filters.
- **View report** opens the call you just saved. If you change its settings, use **Last report** to reopen it. Saving a new call clears previous report filters. Use **Refresh data** to check for a report that finished saving in the background.
- The totals cover all saved calls, including demos. **Noise Blocked** counts simulated interruptions prevented in demos. [API statistics](api.md#search-and-statistics) explains the calculation.
- **Copy MD** copies the product area, summary, pain points and follow-up actions. **MD** and **JSON** download it with its transcript. **Export CSV** downloads up to 200 matching summaries using the applied filters.
- Check live scores, proposed actions and follow-up permission against the transcript before contacting a caller. Protect downloaded files and clipboard contents as carefully as the database.

## Check the current configuration

Open [System & Architecture](http://127.0.0.1:7865/system) between calls to inspect the selected audio route, pipeline stages and SQLite status. Provider readiness reflects configuration. The [provider checks](testing.md#provider-checks) exercise real connections and can incur charges.

## Watch a live call

[View the live demo GIF](assets/demo-live.gif) · [Watch the full call with sound and captions (1 min 49 sec)](assets/demo-live.mp4)

The recording follows a generated caller through a WebRTC interview using **Modular** and **Krisp Split Path** with OpenAI and Krisp Cloud. Open the transcript to see how the caller qualified their permission to follow up. They agreed to email about the login problem. We captured the screen and generated voices separately from the app.

To try the same route, follow [Krisp Cloud setup](live-setup.md#krisp-cloud) and [make a call](live-setup.md#make-a-call). Live calls use metered services.

[Project overview](../README.md) · [Configuration template](../.env.example) · [Make targets](../Makefile)
