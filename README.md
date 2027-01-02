# Buffy Desktop

<img src="buffy-desktop-logo.png" alt="Buffy Desktop logo" width="144">

**Give Buffy a mouse and keyboard on your Windows PC or Mac.** Buffy Desktop is an unofficial MCP connector for Freebuff. Buffy can look at the active window, use your apps through their visible controls, and check the result on screen. You can watch the pointer move, see a teal outline around the window in use, and take over with **Ctrl+Alt+F11**.

This repository is a fork. The Windows connector and the 2.x feature set come from [namanstudiox/buffy-desktop](https://github.com/namanstudiox/buffy-desktop). This fork adds a native macOS port with a ready-to-run download that does not need a Python install. The macOS connector covers the core desktop tools; Windows-only tools in 2.0 (such as macros, files, clipboard, Excel/Word, voice and browser tabs) are not available on macOS yet.

[Install on macOS](#install-on-macos) · [Install on Windows](#install-on-windows) · [Try it](#try-it) · [Troubleshooting](#troubleshooting) · [Development](#development)

## Install on macOS

You'll need **macOS** and [Freebuff Desktop](https://freebuff.com/). Keep Freebuff Desktop open and your Mac unlocked while Buffy is working.

### Ready-to-run download (no Python needed)

1. Open the repository's **Releases** page and download the ZIP for your Mac:
   - **Apple Silicon** (M1, M2, M3, M4 and newer): `buffy-desktop-macos-arm64.zip`
   - **Intel**: `buffy-desktop-macos-x86_64.zip`

   Not sure which chip you have? Open the Apple menu → **About This Mac** and look at **Chip** or **Processor**.
2. Unzip the download and move the whole folder to a place you will keep, such as **Applications** or your home folder. The folder name is `buffy-desktop-macos-arm64` or `buffy-desktop-macos-x86_64`.
3. Double-click **Install.command** in that folder. It sets up the connector with the Python runtime that is already inside the folder, copies the **Command** line to your clipboard, and shows it on screen.

   If macOS says the file cannot be opened because it is from an unidentified developer, right-click (or Control-click) **Install.command**, choose **Open**, then choose **Open** again. You only need to do this once. The script then removes the download quarantine from the whole folder, so macOS does not ask again for the bundled Python or its libraries.

4. The installer now checks **Accessibility** and **Screen Recording** for you. If a permission is missing, it opens the right page in System Settings, shows the app name **Freebuff**, and checks again. **In Applications and in System Settings, the app is called Freebuff, not Freebuff Desktop.** Freebuff Desktop is the full product name. If **Freebuff** is already in the list with its switch on, do not add it again. The list name depends on your macOS version:
   - **macOS 26 and earlier:** **Privacy & Security → Accessibility**. If **Freebuff** is not in the list, click **+** and choose **Freebuff** in Applications, then turn on its switch.
   - **macOS 27.0 to 27.2:** **Privacy & Security → Device Control and Data Access**. If **Freebuff** is not in the list, click **+** and choose **Freebuff** in Applications, then turn on its switch.
   - **macOS 27.3 and later:** **Privacy & Security → System & App Protection Override**. The page called **Accessibility** now lists only screen readers and voice control apps, so **Freebuff** is not shown there. If **Freebuff** is not in the list, click **+**, choose **Freebuff**, click **Override System Protections**, click **OK** on each warning, click **Allow System & App Protection Override**, and enter your Mac password. If **Freebuff** is already in the list with access turned on, do not add it again.

   For the second step, open **Screen Recording**, which is called **Screen & System Audio Recording** on macOS 27. Turn on the switch for **Freebuff**, or click **+** and add **Freebuff** from Applications. The installer shows **allowed** or **still missing** after each check. macOS does not let another app turn these permissions on for you. If this Mac is controlled from another machine (for example, the Mac mini), do the change on that Mac mini. Quit and reopen Freebuff Desktop after you change permissions.
5. In Freebuff Desktop, open **Integrations → Custom MCP → This computer** and fill in the form.

   | Field | Value |
   | --- | --- |
   | Name | `buffy-desktop` |
   | Command | The line shown by `Install.command` (also on your clipboard) |
   | Environment variables | Leave blank |

6. Select **Add** and review the tools Freebuff asks you to enable. If you have an older Buffy Desktop entry, disable it before using the new one.
7. In the **Buffy** thread, send this message.

   > Use `buffy-desktop` to tell me your connector version and my active window title. Stay in this Buffy thread.

   Buffy should report **Buffy Desktop 2.1.6** and the name of the foreground window. This checks the connection without clicking or typing.

### From source (Python 3.13)

You'll need **macOS** and [Python 3.13 for macOS](https://www.python.org/downloads/macos/). The ready-to-run download above does not need this.

1. Clone this repository or choose **Code → Download ZIP** on GitHub and extract it. Open Terminal in the folder containing [`setup_local.py`](setup_local.py).
2. Run the setup.

   ```bash
   python3.13 setup_local.py
   ```

   Setup installs dependencies in a local `.venv` and prints a **Command** line with the correct paths for your Mac. Copy that whole line, including any quotes.
3. Follow steps 4–7 under the ready-to-run download above to set permissions and add the connector.

## Install on Windows

You'll need **Windows on an x64 PC**, [Python 3.13 for Windows](https://www.python.org/downloads/windows/), and [Freebuff Desktop](https://freebuff.com/). Keep Freebuff Desktop open and your Windows session unlocked while Buffy is working.

1. Clone this repository or choose **Code → Download ZIP** on GitHub and extract it. Open PowerShell in the folder containing [`setup_local.py`](setup_local.py).
2. Double-click **Install Buffy Desktop.cmd** or run this command in PowerShell.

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

   Buffy should report **Buffy Desktop 2.1.6** and the name of the foreground window. This checks the connection without clicking or typing.

## macOS release 2.1.6

- **The app is called Freebuff, not Freebuff Desktop.** In Applications and in System Settings, the macOS app is named **Freebuff**. The installer now shows **Freebuff** and says that Freebuff Desktop is only the full product name. If you click **+** and see only **Freebuff**, choose it. It is the right app.
- **Already allowed? Do not add it again.** On macOS 27.3, some Macs do not report the permission state back to the installer. The installer now says: if **Freebuff** is already in the list with its switch on, the permission is allowed. Do not add it again. Type `s` and Enter to move on, then quit and reopen Freebuff.
- **Finds the app by its real file name.** The installer looks for **Freebuff.app** first, then **Freebuff Desktop.app**, and also uses Spotlight to find any app with Freebuff in its name.

## macOS release 2.1.5

- **Permission guide for macOS 27.** macOS 27 renamed the Accessibility list, so the installer now shows the right page and steps for your version. On **macOS 27.0 to 27.2** the list is **Device Control and Data Access**. On **macOS 27.3 and later** it is **System & App Protection Override**: the installer says to click **+**, choose **Freebuff Desktop**, click **Override System Protections**, and confirm. The page called **Accessibility** on macOS 27.3 is only for screen readers and voice control apps, so the installer no longer sends you there. The Screen Recording step uses the name **Screen & System Audio Recording** on macOS 27. The check also tries the app path, because macOS 27.3 can store the permission by path.
- **Guided permission setup in the installer.** On first run, `Install.command` checks if **Accessibility** is on. If it is missing, the installer opens the right System Settings page, shows the exact app name **Freebuff Desktop** in a clear box, and tells you what to do if the app is not in the list. Then it does the same for **Screen Recording**. After each step it checks again and shows **allowed** or **still missing**.

## macOS release 2.1.4

- **Guided permission setup in the installer.** On first run, `Install.command` checks if **Accessibility** is on. If it is missing, the installer opens **System Settings → Privacy & Security → Accessibility**, shows the exact app name **Freebuff Desktop** in a clear box, and tells you what to do if the app is not in the list: click **+** and choose it from Applications. Then it does the same for **Screen Recording**. After each step it checks again and shows **allowed** or **still missing**.
- **Remote machines.** The installer says that macOS does not let another app turn these switches on for you. If you run it on another machine (for example, the Mac mini), do the switch change on that Mac mini. The installer can only open the right page and guide you.

## macOS release 2.1.3

- **No more `python3.13` malware prompt when Freebuff starts the connector.** The bundled download now starts through `launch_macos.sh` with the system `/bin/bash`. The launcher clears the macOS download quarantine for the folder before the bundled Python starts, so Gatekeeper does not block `python3.13`. The connector command is `/bin/bash "<folder>/launch_macos.sh" --release 2.1.3`.
- **If you already added the old command**, replace it with the new command printed by `Install.command` from the 2.1.3 download. You can also clear the flag yourself in Terminal: `xattr -dr com.apple.quarantine "<folder>"`.
- **Still not signed or notarized.** The one-time right-click → **Open** for `Install.command` stays until the release is signed with an Apple Developer ID.

## macOS release 2.1.2

- **Safari, Chrome, and Edge navigation.** `browser_navigate`, `safari_navigate`, `chrome_navigate`, and `edge_navigate` work like `firefox_navigate`: Cmd+L, confirm the address bar has focus, type the address, and press Return. `browser_navigate` uses the frontmost browser.
- **Tabs, history, and cleanup.** `new_tab`, `switch_tab`, `close_tab`, `browser_back`, `browser_forward`, `browser_reload`, and `close_window` let Buffy open pages and close the tabs or windows it opened when the job is done.
- **Wait for slow pages.** `wait_for_title_contains`, `wait_for_text`, and `sleep` check the active window until a page or app is ready.
- **Reliable typing and clicks.** `type_text(replace=true)` clears an existing field before typing, typing adds small gaps so web forms keep every character, and `click` raises a background window before clicking so the first click lands. `open_app(press_return=true)` opens the top Spotlight result.

## macOS release 2.1.1

- **Install without repeated security prompts.** `Install.command` now removes the macOS download quarantine for the whole folder before it starts the bundled Python. macOS asks for approval once when you first open `Install.command`, then no more security prompts appear for `python3` or the bundled libraries.
- **Signing still needed for zero prompts.** The ZIP is not signed or notarized. The one-time **Open** step stays until the release is signed with an Apple Developer ID.

## macOS release 2.1.0

Version 2.1.0 is the first public macOS release of this fork. It sits on top of upstream 2.0.2, so Windows users keep every 2.0.2 feature, and Mac users get these tools:

- **Windows and vision:** `desktop_status`, `list_windows`, `switch_window`, `list_apps`, `open_app` (through Spotlight), `close_window`, `window_status`, `read_screen` (Apple Vision), `click_visible_text`, `screenshot`.
- **Observation and control:** `observe_window`, `desktop_step`, `list_controls`, `aim_at_control`, `click`, `scroll`, `move`, `drag`, `type_text`, `press_key`, `browser_navigate`, `safari_navigate`, `chrome_navigate`, `edge_navigate`, `firefox_navigate`, `new_tab`, `switch_tab`, `close_tab`, `browser_back`, `browser_forward`, `browser_reload`.
- **Waiting:** `sleep`, `wait_for_title_contains`, `wait_for_text`.
- **macOS input and keys:** Cmd shortcuts (`Cmd+L`, `Cmd+T`, and so on, also written `command`, `super` or `meta`), Option as `alt`, and Spotlight in place of Windows Start.
- **Permissions:** Accessibility and Screen Recording are checked before use, with guidance in the error text when a permission is missing.
- **Indicator:** the teal border runs in a small helper process (`activity_glow_mac.py`). **Ctrl+Alt+F11** (Fn+Ctrl+Option+F11 on laptops with media keys) pauses or resumes local control. The border is teal for input and grey when paused.
- **Bundled runtime:** the ready-to-run ZIP includes a relocatable Python 3.13 runtime and all packages, so users do not install Python. Builds are about 30 MB (86 MB unzipped).

## Upgrading to 2.0.2 (Windows)

After updating the files, rerun setup and replace the old Freebuff connector with the printed command ending in `--release 2.0.2`. This refreshes the tool list. Ask Buffy to confirm it sees `smart_action`, `observe_changes`, and `zoom_window`. Older launch commands still start the server.

## What's new in 2.0.2 (Windows)

- **Badge stays accurate.** The indicator now correctly clears `waiting` and `attention` states after blocking calls return, so the badge and tray no longer get stuck when an action errors out.
- **Faster screenshots.** Screen grabs now run off the MCP event loop, which keeps Freebuff responsive during long operations. OCR and control scans use `asyncio.to_thread` where possible.
- **Smaller previews, same quality.** The JPEG encoder now shrinks oversized previews once instead of re-scaling inside the quality loop, cutting peak memory and speeding up large windows.
- **Reliable pointer arrival.** The cursor verifier tolerates sub-pixel drift and retries a clamped `SetCursorPos` when Windows drops a request at a monitor edge.
- **Safer window and handle handling.** `DwmGetWindowAttribute` failures no longer leak hidden UWP windows into `list_windows`, and invalid handles stop being cached in `active_controls`.
- **OCR phrase matching is more forgiving.** Punctuation is normalised, so OCR noise like "Save!" still matches "save". The OCR engine is also cached for the lifetime of the connector instead of being rebuilt per call.
- **Better keyboard focus check.** The Precision-mode focus check now also fires when the user explicitly pinned an expected edit, not only in Precision mode.
- **Drag verifies pixels.** After a drag the connector waits for the dragged pixels to settle before returning the next frame, preventing follow-up actions from landing on stale state.
- **Installer for free.** Double-click `Install Buffy Desktop.cmd` for a one-click setup. `requirements.txt` now lists every dependency the code actually imports.
- **Tougher against UI glitches.** Hotkey, tray, dashboard and indicator loops catch transient errors instead of killing the connector, and the pause/menu hotkey race with the dashboard is resolved.
- **Perceptual tile hashing.** `observe_changes` now uses a perceptual fingerprint per tile instead of CRC32. Animations, blinking carets and sub-pixel anti-aliasing no longer count as changes. Pass `--no-perceptual` to restore the CRC32 behaviour.
- **OCR post-processing.** Common OCR confusions (`0`↔`O`, `1`↔`l`↔`I`, `rn`↔`m`) are auto-fixed. Small regions are upscaled 2× before recognition.
- **Structured session log.** Every tool call is recorded in `~/.buffy-desktop/sessions/<timestamp>.jsonl` with duration and outcome (sensitive text is redacted). Crashes write a JSON report to `~/.buffy-desktop/crashes/`.
- **Event counters + per-call timing.** `desktop_status` now shows uptime, total calls, last-call duration, longest-call duration and error counters per tool.
- **`buffy_debug` tool.** Returns a full low-level connector state snapshot for troubleshooting.
- **`suggested_next` tool.** Reads session state and suggests one concrete next action — useful when Flash gets stuck.
- **`buffy://current` MCP resource.** Ambient connector state that clients can poll without a tool call.
- **`buffy_undo` tool.** Reverses the last click, scroll, drag or typing action when an inverse is available.
- **`fill_form` tool.** Fills several Edit fields in one call using a `{label: value}` map.
- **`buffy_config_show` / `buffy_config_update` tools.** Manage the blocked-apps allowlist and confirmation budget without editing files by hand.
- **`--dry_run` on `desktop_step`.** Describe what would happen without executing.
- **`--gallery` flag.** Save every `desktop_step` screenshot to `~/.buffy-desktop/gallery/` for review.
- **Confirmation budget.** Set `confirmation_budget` in config to auto-pause after N consecutive input actions. Resets on pause/resume.
- **Blocked-app allowlist.** `blocked_apps` in config refuses input for listed EXE names.
- **Strict tool allowlist.** `allowed_tools` in config (or `--tools` CLI flag) disables all tools not in the list.
- **Graceful shutdown.** `SIGINT`/`SIGTERM` flushes the session log and writes `~/.buffy-desktop/shutdown.json`.
- **`GET /health` and `POST /token/rotate` in `serve_http.py`.** Both work on macOS too; the macOS connector reports zero counters until it tracks events.
- **`carry_text` / `paste_text` tools.** Copy text from one window's focused Edit and paste into another's without using the Windows clipboard.
- **`clipboard_status` tool.** Inspect the connector-local clipboard buffer.
- **`check_for_updates` tool.** Poll the remote VERSION file and return the upgrade command if newer.
- **`list_available_tools` tool.** Debug the strict tool allowlist.
- **`--check-updates` flag.** Print an upgrade notice on startup if a newer release exists.
- **Macro recording & replay.** `start_recording` / `stop_recording` capture input actions into `~/.buffy-desktop/macros/<name>.json`. `replay_macro` re-executes them with spatial tolerance and automatic re-targeting on drift. `list_recorded_macros`, `show_macro`, `delete_macro` manage the library.
- **Windows clipboard tools.** `clipboard_read`, `clipboard_write`, `clipboard_preserve_and_set`, `clipboard_restore` let Buffy manipulate the Windows clipboard directly. `clipboard_preserve_and_set` remembers the previous value for safe restoration.
- **Follow-pointer mode.** `follow_pointer` waits for the user to hover over a target and holds it steady, then returns the coordinates and accessibility labels under the cursor. Useful when Buffy cannot disambiguate identical controls.
- **Multi-instance connectors.** `--instance NAME` runs an isolated connector with its own data dir (`~/.buffy-desktop/instances/<NAME>/`), config, session log, gallery, and macros.
- **Portable mode.** `--portable` stores data in `<script_dir>/.buffy-data/` so the whole connector can be carried on a USB stick.
- **First-run wizard.** `--setup` (or `python wizard.py`) interactively detects the environment and writes a starter `config.json`.
- **Encrypted audit log.** Sensitive actions (password-field access) write to a HMAC-signed log at `~/.buffy-desktop/audit/`. `audit_show`, `audit_verify`, `audit_key_info` inspect it. Tampered entries are flagged.
- **Bearer token TTL & client allowlist.** `serve_http.py` now supports `BUFFY_DESKTOP_TOKEN_TTL` (seconds) and `BUFFY_DESKTOP_ALLOWED_CLIENTS` (comma-separated `X-Client-Id` values). `/token/status` shows remaining TTL.

## Your controls on Windows

Once the connector starts, click **Buffy Desktop** in the Windows notification area and choose **Open dashboard**. The dashboard shows the mode and recent calls. Close or minimize it before asking Buffy to work. Settings and history reset when the connector process restarts.

| Local control | Behaviour |
| --- | --- |
| **Ctrl+Alt+F11** | Pause or resume. |
| **Ctrl+Alt+F12** | Stop this connector until restart. Disable it in Freebuff to keep access off across restarts. |
| **Ctrl+Alt+F10** | Lock to the foreground window or release the lock. Start with the pointer inside that window. Switching apps, whole-screen tools and input outside the window are restricted. |
| **Ctrl+Alt+F9** | Point at one corner of a private area and press the shortcut. Point at the opposite corner and press again. Input and observation are suspended between corners. Clear masks from the tray. |

Check `desktop_status` for registered shortcuts. Conflicts with other apps or a second connector can prevent registration.

Choose **Balanced** for everyday work, **Turbo** for shorter glides and smaller previews, **Human** for slower movement and gradual scrolling, or **Precision** for larger previews and stricter targeting. **Observe** blocks input while allowing screen and text tools. A click-through badge names the current tool. The border turns blue for observation, teal for input, amber for waiting, purple for attention, red for blocked actions and grey for pause during recent activity. You can turn off the badge and pointer effects from the tray.

### What stays private

- Masks black out fixed desktop coordinates before screenshots or OCR. They also suppress titles and disable tools that return unfiltered accessibility text. Masks stay in place when windows move. Recheck them after resizing or rearranging displays.
- Window lock checks the foreground window and restricts input. Screen capture still includes overlapping pixels inside its rectangle. A shortcut can open a dialog or another window. The lock cannot isolate apps like a separate Windows session.
- History keeps the last 20 tool names, times and return or error status in memory. The dashboard shows the latest nine. History excludes input text, titles and screenshots. Calls may still be recorded by your MCP client.
- Keyboard input checks Windows accessibility information for password flags and common English payment labels. Some apps expose neither. A local confirmation appears for certain English labels such as Send, Delete or Buy through `smart_action`. Generic mouse clicks, OCR clicks and keyboard shortcuts do not have this label check. Take over for sign-in, payments and irreversible actions.

### Pointer fixes in 2.0.1 and 2.0.2

Direct mouse tools use the most recent screenshot, window view or zoomed crop. A hover can be followed by a click using the same coordinates. After clicking, dragging or scrolling, get a fresh image. Prefer `desktop_step` with the latest frame ID to receive the next image automatically. Long glides use smaller position changes, and drags follow a straight path for sliders and selection. The pointer ring appears on arrival.

## Try it

**Start with Calculator.** This exercises app search, visible mouse input, and result verification without changing your files.

On Windows:

> Use `buffy-desktop` to open Calculator through Windows Start search. Calculate 48 × 17 and verify the answer on screen.

On macOS:

> Use `buffy-desktop` to open Calculator through Spotlight search. Calculate 48 × 17 and verify the answer on screen.

**Try a search (Windows).** Open an app with a named search field and ask Buffy to use one verified interaction.

> Observe the active window. If it has a unique Search edit field, use smart_action to search for "example". Show me the result. If the view is still loading, use observe_changes without submitting again.

**Try Firefox.** Bring Firefox to the front, then send this message.

> Use `buffy-desktop` and `firefox_navigate` to open `https://example.com/` in a new Firefox tab. Then use `window_status` to check the page title.

**Try a Safari lesson.** Bring Safari to the front, then send this message.

> Use `buffy-desktop`. Open my lesson page in Safari, wait for the title to load, do each question on the page, verify each answer, then close the tabs you opened when you are done.

**Press Ctrl+Alt+F11 to pause or resume.** On a Mac laptop, press **Fn+Ctrl+Option+F11** when the top row keys control media, or turn on "Use F1, F2, etc. keys as standard function keys" in System Settings → Keyboard. If you move the mouse away during a glide, Buffy stops that move and has to look again.

## How Buffy works on Windows

| When Buffy needs to… | It can use… |
| --- | --- |
| See an app and check what changed | `observe_window` gives Buffy a cropped screenshot. `desktop_step` acts on that view and returns a fresh one. |
| See the element tree before a screenshot | `ui_tree` dumps the active window's Windows UI Automation tree with control names, types, screen rectangles, flags, and parent-child links. If the tree is empty, fall back to `observe_window` or `read_screen`. |
| Search or target a label | `smart_action` uses the current frame and exact accessible name. It retries discovery once, checks for duplicates, and can fall back to a unique OCR phrase for an unqualified click. Search replaces the field contents and checks focus through Enter. |
| Check a loading screen | `observe_changes` compares tile checksums with the latest full frame or zoomed crop. It sends a clickable crop for changed pixels or just text if nothing changed. Animations and blinking carets can count as changes. |
| Reuse an observed control | `aim_at_control` rechecks the control ID, name, geometry and visibility for up to 15 seconds. A stale reference requires a new observation. |
| Click or type accurately | Buffy can target named controls, glide to a point, drag, scroll, type Unicode, or send shortcuts such as `Ctrl+L`. |
| Inspect a tiny button | `zoom_window` takes a fresh 2x to 6x crop around a point. Buffy uses the new frame ID and crop coordinates. The next action returns the full window. |
| Check a navigation result | `desktop_step` can wait for part of the foreground title with `wait_for_title_contains`. It checks for up to two seconds and never retries the input. A matching title alone does not prove a page finished loading. |
| Get labels alongside the result | Set `include_controls=true` on `desktop_step` to request Windows accessibility text in the same response. Leave it off for faster screenshots. |
| Finish routine keyboard work quickly | A single `desktop_step` can run up to five keyboard actions in sequence and stops if the window changes. |
| Work when images don't come through | `window_status` returns the title and accessibility labels. `read_screen` uses Windows OCR, and `click_visible_text` can click a phrase that appears once. |
| Open or switch apps | Buffy can search through Windows Start, inspect the results, and click the match. It can also switch between open windows. |
| Manage open windows | `minimize_window`, `maximize_window`, `restore_window`, `close_window`, and `resize_window` act on one window by its exact title from `list_windows`. |
| Browse in Chrome or Edge | `chrome_navigate` and `edge_navigate` open an address with Ctrl+L, check that the address bar has focus, and press Enter, like `firefox_navigate`. |
| Manage browser tabs | `new_tab`, `switch_tab`, `close_tab`, `browser_back`, `browser_forward`, and `browser_reload` work in the focused Firefox, Chrome, or Edge window. Pass `browser` as `firefox`, `chrome`, or `edge`. |
| Hold a key down | `key_down` holds one key until `key_up` releases it. Use it to hold W, Ctrl, or Shift. `press_key` only taps. |
| Use media keys | `media_key` presses `play_pause`, `next`, `prev`, `volume_up`, `volume_down`, or `mute`. |
| Move files | `list_files`, `copy_file`, `move_file`, `rename_file`, `make_folder`, and `delete_file` work on paths. `delete_file` sends items to the Recycle Bin. `copy_file` and `move_file` use `source` and `destination`. |
| Open a folder in Explorer | `open_in_explorer` opens File Explorer at a folder path. |
| Wait for the screen | `sleep` pauses for a number of seconds. `wait_for_window` waits for a window with an exact title. `wait_for_idle` waits until the screen stops changing for about half a second. |
| Find a phrase across windows | `find_text` searches window titles and accessibility names in all visible windows. `wait_for_text` polls the active window until a phrase appears or the timeout ends. |
| Use more than one monitor | `list_monitors` lists each screen with size, position, work area, and primary flag. `screenshot(monitor=N)` captures one monitor, and `screenshot_region` captures one rectangle of the desktop. |
| Read or write Excel and Word | `excel_read_cell` and `excel_write_cell` read or set one cell in the active Excel workbook. `word_insert_text` types text at the cursor in the active Word document. |
| Reopen a recent file | `recent_files` lists the newest items in the Windows Recent folder with their target paths. |
| Look back at held text | `clipboard_history` shows the last values stored by `carry_text` and `clipboard_preserve_and_set` (memory only, not on disk). |
| Preview or confirm a macro | `replay_macro(dry_run=true)` lists the planned steps without running them. Recorded clicks and moves use window-relative coordinates, so replay still works after the window moves. Steps without relative coordinates ask for confirmation when the window moved more than 40 px unless `confirm=false`. |
| Hear the user | `listen` records from the microphone until you stop speaking and returns the text. Speech-to-text runs locally with faster-whisper. |
| Talk back | `speak` reads a short reply aloud with Windows text-to-speech. |
| Point at something | `draw` shows a label, box, point, or arrow on screen in screen coordinates without taking focus. It hides after a few seconds, or when Buffy calls another desktop tool or you pause. |

## How Buffy works on macOS

The macOS connector (`macos_desktop.py`) uses Apple's Quartz and Accessibility APIs for windows and input, the Vision framework for text recognition, and AppKit for the highlight border.

| When Buffy needs to… | It can use… |
| --- | --- |
| See an app | `observe_window` returns the active window's accessibility labels and a compressed screenshot with a frame ID. `desktop_step` acts on that frame and returns a fresh view. |
| Check state without an image | `window_status` returns the title and text. `read_screen` runs Apple Vision OCR over the screen or window. `desktop_status` reports version, pauses and permissions. |
| Target a control by name | `list_controls` lists accessibility controls; `aim_at_control` confirms a control is still in the same place; `click_visible_text` clicks a phrase that appears once in the window. |
| Click, type and scroll | `click`, `move`, `drag`, `scroll`, `type_text`, `press_key` and `desktop_step` use Quartz events. Shortcuts use Cmd on macOS; Option is `alt`. |
| Open or switch apps | `open_app` uses Spotlight (Cmd+Space) and leaves the results for you to see, or pass `press_return=true` to open the top result. `list_apps` searches installed apps. `switch_window` brings a window to the front. `close_window` closes one window by title or the active window. |
| Browse in Safari, Chrome, Edge, or Firefox | `browser_navigate` (or `safari_navigate`, `chrome_navigate`, `edge_navigate`, `firefox_navigate`) focuses the address bar with Cmd+L, confirms focus, types the address and presses Return. `browser_navigate` uses the frontmost browser. |
| Manage browser tabs and history | `new_tab`, `switch_tab`, `close_tab`, `browser_back`, `browser_forward`, and `browser_reload` work in the frontmost browser. Use `close_tab` to clean up pages you opened. |
| Wait for a slow page or app | `wait_for_title_contains` polls the active window title, `wait_for_text` polls accessibility text and OCR, and `sleep` pauses up to 30 seconds. |
| Clear a field before typing | `type_text(replace=true)` selects all with Cmd+A before typing. `desktop_step` type actions also accept `replace=true`. |

Windows-only features in 2.0.2 (dashboard, tray controls, window masks, macros, files, clipboard, Office, voice, drawing, plugins and multi-instance data folders) are not part of the macOS connector yet. The macOS pause shortcut is **Ctrl+Alt+F11** (also listed as Option+Ctrl+F11 on some keyboards); there is no tray, so use Freebuff to disable the connector when you want to revoke access.

### Plugins and privacy (Windows)

Drop a Python file into `~/.buffy-desktop/plugins/` to add tools. The file must define `register(server)` and can use `@server.tool()` inside it. Plugins load at startup; a broken plugin is reported in `buffy_debug` and skipped.

Set `privacy_mode: true` in `~/.buffy-desktop/config.json` (or pass `--no-logs` or call `buffy_config_update(privacy_mode=true)`) to turn off the session log, audit log, crash reports, and shutdown marker. Nothing is written to the data folder except the folder itself.

The connector pauses itself when Windows shows the lock screen or a secure prompt. Unlock the screen and call a tool again to resume. When the active window changes during an action, the error now names the current window.

### Voice loop (Windows)

Ask Buffy to start a voice loop. For example:

> Use `buffy-desktop` to call `listen`, act on what I say, check the screen, and call `listen` again until I say stop.

This is a listen, act, look, listen loop. Buffy calls one tool at a time. It does not hear you while it is acting. Press **Ctrl+Alt+F11** to pause listening or speaking, or **Ctrl+Alt+F12** to stop.

The first `listen` call downloads the speech model (`base.en`, about 150 MB) into the Hugging Face cache. Set `stt_model`, `language`, `input_device`, `tts_voice`, `tts_rate`, and `tts_volume` in `~/.buffy-desktop/config.json` to change the defaults.

The connector blocks a third consecutive identical smart action within 12 seconds. It also checks repeated frame clicks, typing and keyboard sequences against unchanged pixels. A changed picture or matching title is only a signal. Buffy should check the intended result before moving on.

## Troubleshooting

| What you see | What to try |
| --- | --- |
| PowerShell says `py` isn't recognized | Check that Python 3.13 is installed. If `python --version` reports 3.13, run `python setup_local.py`. |
| Terminal says `python3.13` isn't recognized on macOS | You are using the source install. Install Python 3.13 from python.org or Homebrew, or use the ready-to-run download instead. Check with `python3.13 --version`. |
| Setup says your `.venv` is incomplete or uses a different Python version | Rename the existing `.venv` folder, then rerun setup with Python 3.13. |
| macOS won't open `Install.command` | Right-click or Control-click `Install.command`, choose **Open**, then choose **Open** again. The script clears the download quarantine itself. |
| macOS keeps asking to approve `python3` or bundled libraries | Rerun `Install.command` from the 2.1.3 folder. It prints a command that starts through `launch_macos.sh`, which clears the quarantine before Python starts. If Freebuff still has the old command, replace it with the new one. You can also clear the flag in Terminal: `xattr -dr com.apple.quarantine "<folder>"`. |
| Apple could not verify `python3.13` is free of malware | Use the 2.1.3 download and add the command from its `Install.command`. That command starts with `/bin/bash` and clears the quarantine first. Or open System Settings → Privacy & Security, scroll down, and choose **Open Anyway**. |
| Setup says the bundled Python runtime is missing or incomplete | Download the release again, unzip the whole folder, and do not move files out of `runtime/`. |
| The bundled download won't start on this Mac | Check your chip in **About This Mac** and download the build for it: Apple Silicon or Intel. |
| Buffy sees only the original seven tools or misses `desktop_status` | Check that you added a **This computer** connector. Disable the old entry, rerun setup, and use the newly printed command. |
| `desktop_status` says Accessibility permission is missing, or you cannot find Freebuff Desktop in the list | In Applications and System Settings the app is called **Freebuff**, not Freebuff Desktop. Open System Settings → Privacy & Security. On macOS 26 and earlier, open **Accessibility** and enable **Freebuff**. On macOS 27.0 to 27.2, open **Device Control and Data Access** and enable **Freebuff**. On macOS 27.3 and later, open **System & App Protection Override**. If **Freebuff** is already in the list with access turned on, do not add it again. If it is not, click **+**, choose **Freebuff**, click **Override System Protections**, confirm, then quit and reopen Freebuff. |
| `desktop_status` says Screen Recording permission is missing, or capture fails on macOS | Open System Settings → Privacy & Security → **Screen Recording** (called **Screen & System Audio Recording** on macOS 27), enable **Freebuff**, then quit and reopen Freebuff. |
| Buffy can't see the screenshot | Ask it to use `window_status` or `read_screen`. Text tools work without image delivery. OCR needs a Windows OCR language for your profile; macOS uses Vision. |
| Buffy says the view expired, the window changed, or another window covers a target | Bring the target app forward and ask Buffy to run `observe_window` again. |
| The pause shortcut doesn't respond | Ask Buffy to call `desktop_status`. If the shortcut is unavailable, check for a duplicate connector or another app using the same shortcut. You can disable the connector in Freebuff to revoke access. |

If a problem persists, include your Buffy Desktop version, Windows or macOS version, Freebuff Desktop version, and the exact tool error when reporting it. Remove private window titles, screenshots, and credentials before sharing.

## Desktop access

The connector runs in your signed-in desktop session. When Buffy calls a capture or text tool, the result can include screen pixels, window titles, or recognized text and may be sent to Freebuff. Use the connector on screens you're comfortable sharing. You can pause access with the hotkey or disable the connector in Freebuff.

## Development

Run the tests after setup.

On Windows:

```powershell
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe test_portable.py
.\.venv\Scripts\python.exe test_state.py
.\.venv\Scripts\python.exe test_perception.py
```

On macOS:

```bash
.venv/bin/python3 -m unittest -v test_macos
```

Or, with the ready-to-run runtime:

```bash
runtime/python/bin/python3 -m unittest -v test_macos
```

### Build a ready-to-run macOS download

[`build_release.py`](build_release.py) builds the ZIP that includes its own Python runtime and all packages, so users do not install Python. Build on macOS with Python 3.13 and [uv](https://docs.astral.sh/uv/):

```bash
uv python install 3.13
python3 build_release.py --python ~/.local/share/uv/python/cpython-3.13.1-macos-aarch64-none --arch arm64
```

Use `--arch x86_64` with an Intel Python runtime to build the Intel download. Output goes to `dist/`. The bundled runtime comes from [python-build-standalone](https://github.com/astral-sh/python-build-standalone). Its license files stay inside `runtime/python/`.

Without `--python`, `build_release.py` downloads the latest Python 3.13 runtime for the chosen chip, cross-installs the macOS wheels with pip, and builds the ZIP. This works on Linux and macOS. On Windows use WSL. Cross-builds need Python 3.13 with pip and the `zip` command.

The [release workflow](.github/workflows/release.yml) builds both chip types on `ubuntu-latest` when you push a tag such as `v2.1.0` and attaches both ZIPs to the release. GitHub's hosted macOS runners were short of capacity in December 2026, so the builds do not wait for them. A separate optional job runs the macOS tests with the bundled runtime on `macos-15`; use **Re-run failed jobs** if it is skipped or cancelled because no runner was free. The ZIPs are not signed or notarized, so macOS asks users to right-click → **Open** `Install.command` the first time. `Install.command` prints a command that starts through `launch_macos.sh`, which clears the download quarantine for the folder before the bundled Python starts, so later prompts for `python3.13` and its libraries do not appear. Intel ZIPs cross-built on Linux contain the x86_64 runtime and wheels, but they have not been run on an Intel Mac.

### CLI flags

| Flag | Behaviour |
| --- | --- |
| `--release VERSION` | Versioned launch argument used to refresh connector discovery. |
| `--no-perceptual` | Use CRC32 tile hashing instead of perceptual hashing. Useful on very fast-moving video. |
| `--gallery` | Save every `desktop_step` screenshot to `~/.buffy-desktop/gallery/`. |

### Session data layout (Windows)

Everything the Windows connector writes lives under `~/.buffy-desktop/`:

```
~/.buffy-desktop/
  config.json             blocked_apps, confirmation_budget, allowed_tools
  sessions/               JSONL tool-call logs (sensitive text redacted)
  crashes/                JSON crash reports from unexpected exceptions
  gallery/                --gallery screenshots
  shutdown.json           graceful-shutdown marker
```

### Configuration schema (Windows)

`~/.buffy-desktop/config.json` (or `config.template.json` for the defaults):

```json
{
  "blocked_apps": ["banking-app.exe", "keepass.exe"],
  "confirmation_budget": 5,
  "allowed_tools": null
}
```

| Field | Type | Default | Behaviour |
| --- | --- | --- | --- |
| `blocked_apps` | `list[str]` | `[]` | Lowercase EXE names that refuse input. Users must take over manually. |
| `confirmation_budget` | `int` | `0` | Pause after N consecutive input actions. `0` = unlimited. Resets on pause/resume. |
| `allowed_tools` | `list[str] \| null` | `null` | If `null`, all tools are enabled. If a list, only those tools are callable; all others return an error. Useful for restricting what a specific Buffy thread can do. |

CLI flags override config: `--tools observe_window,click,move` enables only those three tools for the session.

To include the live screenshot check, run the suite in an unlocked session and allow Screen Recording (macOS) or run in an unlocked Windows session.

On macOS:

```bash
BUFFY_LIVE_TEST=1 .venv/bin/python3 -m unittest -v test_macos
```

On Windows:

```powershell
$env:BUFFY_LIVE_TEST = '1'
.\.venv\Scripts\python.exe -m unittest -v
Remove-Item Env:BUFFY_LIVE_TEST
```

For an optional end-to-end input test, save your work and leave the mouse and keyboard alone. This test moves the real pointer and enters a fixed search in a temporary Windows app. It closes the app afterward.

```powershell
$env:BUFFY_INPUT_TEST = '1'
.\.venv\Scripts\python.exe -m unittest -v test_v2.LiveSearch
Remove-Item Env:BUFFY_INPUT_TEST
```

Tests keep screenshot pixels and desktop text out of their output. Git ignores your virtual environment, bundled runtime, release ZIPs and generated local connector configuration.

<details>
<summary>Optional HTTP transport</summary>

[`serve_http.py`](serve_http.py) serves the MCP tools at `http://127.0.0.1:8765/mcp`. Run the following command from the repository.

On Windows:

```powershell
.\.venv\Scripts\python.exe serve_http.py
```

On macOS:

```bash
.venv/bin/python3 serve_http.py
```

Enter a random bearer token of at least 32 characters when prompted, or supply it through `BUFFY_DESKTOP_TOKEN`. A remote client needs an HTTPS reverse proxy that forwards the `Authorization` header. Stop the server with **Ctrl+C** when finished. The 2.0.2 options `BUFFY_DESKTOP_TOKEN_TTL`, `BUFFY_DESKTOP_ALLOWED_CLIENTS`, `/health`, `/token/rotate` and `/token/status` also work on macOS.

</details>
