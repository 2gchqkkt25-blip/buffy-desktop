# Buffy Desktop

<img src="buffy-desktop-logo.png" alt="Buffy Desktop logo" width="144">

**Give Buffy a mouse and keyboard on your Windows PC.** Buffy Desktop is an unofficial MCP connector for Freebuff. Buffy can look at the active window, use your apps through their visible controls, and check the result on screen. You can watch the pointer move, see a teal outline around the window in use, and take over with **Ctrl+Alt+F11**.

[Install](#install) · [Try it](#try-it) · [Troubleshooting](#troubleshooting) · [Development](#development)

## Install

You'll need **Windows on an x64 PC**, [Python 3.13 for Windows](https://www.python.org/downloads/windows/), and [Freebuff Desktop](https://freebuff.com/). Keep Freebuff Desktop open and your Windows session unlocked while Buffy is working.

1. Clone this repository or choose **Code → Download ZIP** on GitHub and extract it. Open PowerShell in the folder containing [`setup_local.py`](setup_local.py).
2. Run the setup.

   ```powershell
   py -3.13 setup_local.py
   ```

   Setup installs dependencies in a local `.venv` and prints a **Command** line with the correct paths for your PC. Copy that whole line, including any quotes.

3. In Freebuff Desktop, open **Integrations → Custom MCP → This computer** and fill in the form.

   | Field | Value |
   | --- | --- |
   | Name | `buffy-desktop` |
   | Command | The line printed by setup |
   | Environment variables | Leave blank |

4. Select **Add** and review the tools Freebuff asks you to enable. If you have an older Buffy Desktop entry, disable it before using the new one.
5. In the **Buffy** thread, send this message.

   > Use `buffy-desktop` to tell me your connector version and my active window title. Stay in this Buffy thread.

   Buffy should report **Buffy Desktop 1.1** and the name of the foreground window. This checks the connection without clicking or typing.

## Try it

**Start with Calculator.** This exercises app search, visible mouse input, and result verification without changing your files.

> Use `buffy-desktop` to open Calculator through Windows Start search. Calculate 48 × 17 and verify the answer on screen.

**Try Firefox.** Bring Firefox to the front, then send this message.

> Use `buffy-desktop` and `firefox_navigate` to open `https://example.com/` in a new Firefox tab. Then use `window_status` to check the page title.

**Press Ctrl+Alt+F11 to pause or resume.** If you move the mouse away during a glide, Buffy stops that move and has to look again.

## How Buffy works on your PC

| When Buffy needs to… | It can use… |
| --- | --- |
| See an app and check what changed | `observe_window` gives Buffy a cropped screenshot. `desktop_step` acts on that view and returns a fresh one. |
| Click or type accurately | Buffy can target named controls, glide to a point, drag, scroll, type Unicode, or send shortcuts such as `Ctrl+L`. |
| Finish routine keyboard work quickly | A single `desktop_step` can run up to five keyboard actions in sequence and stops if the window changes. |
| Work when images don't come through | `window_status` returns the title and accessibility labels. `read_screen` uses Windows OCR, and `click_visible_text` can click a phrase that appears once. |
| Open or switch apps | Buffy can search through Windows Start, inspect the results, and click the match. It can also switch between open windows. |

## Troubleshooting

| What you see | What to try |
| --- | --- |
| PowerShell says `py` isn't recognized | Check that Python 3.13 is installed. If `python --version` reports 3.13, run `python setup_local.py`. |
| Setup says your `.venv` is incomplete or uses a different Python version | Rename the existing `.venv` folder, then rerun setup with Python 3.13. |
| Buffy sees only the original seven tools or misses `desktop_status` | Check that you added a **This computer** connector. Disable the old entry, rerun setup, and use the newly printed command. |
| Buffy can't see the screenshot | Ask it to use `window_status` or `read_screen`. Text tools work without image delivery. OCR needs a Windows OCR language for your profile. |
| Buffy says the view expired, the window changed, or another window covers a target | Bring the target app forward and ask Buffy to run `observe_window` again. |
| The pause shortcut doesn't respond | Ask Buffy to call `desktop_status`. If the shortcut is unavailable, check for a duplicate connector or another app using the same shortcut. You can disable the connector in Freebuff to revoke access. |

If a problem persists, include your Buffy Desktop version, Windows version, Freebuff Desktop version, and the exact tool error when reporting it. Remove private window titles, screenshots, and credentials before sharing.

## Desktop access

The connector runs in your signed-in Windows session. When Buffy calls a capture or text tool, the result can include screen pixels, window titles, or recognized text and may be sent to Freebuff. Use the connector on screens you're comfortable sharing. You can pause access with the hotkey or disable the connector in Freebuff.

## Development

Run the tests after setup.

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_connector
```

To include the live screenshot check, run the suite in an unlocked Windows session.

```powershell
$env:BUFFY_LIVE_TEST = '1'
.\.venv\Scripts\python.exe -m unittest -v test_connector
Remove-Item Env:BUFFY_LIVE_TEST
```

Tests keep screenshot pixels and desktop text out of their output. Git ignores your virtual environment and generated local connector configuration.

<details>
<summary>Optional HTTP transport</summary>

[`serve_http.py`](serve_http.py) serves the MCP tools at `http://127.0.0.1:8765/mcp`. Run the following command from the repository.

```powershell
.\.venv\Scripts\python.exe serve_http.py
```

Enter a random bearer token of at least 32 characters when prompted, or supply it through `BUFFY_DESKTOP_TOKEN`. A remote client needs an HTTPS reverse proxy that forwards the `Authorization` header. Stop the server with **Ctrl+C** when finished.

</details>
