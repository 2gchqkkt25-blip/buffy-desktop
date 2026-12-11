# Buffy Desktop

<img src="buffy-desktop-logo.png" alt="Buffy Desktop logo" width="160">

An unofficial Windows computer-use connector for Buffy in Freebuff. Buffy can inspect the active window, glide the real mouse to controls, type, and check what happened. A teal outline shows which window Buffy is using.

## Quick start

You need Windows, Python 3.13, and Freebuff Desktop.

1. Open PowerShell in the cloned repository or extracted ZIP folder.
2. Run the setup:

   ```powershell
   py -3.13 setup_local.py
   ```

   This creates a local virtual environment, installs dependencies, and prints the Freebuff command with the correct paths for your PC.

3. In Freebuff Desktop, open **Integrations → Custom MCP → This computer**. Set the name to `buffy-desktop`, paste the printed command, and approve the tools you want to use. If you already added an older Buffy Desktop connector, disable it before enabling the new one.
4. In the Buffy thread, ask “Use the `buffy-desktop` connector to report its version and tell me the active window title.”

**Press Ctrl+Alt+F11 to pause or resume desktop access.** The `desktop_status` tool reports whether the shortcut registered.

## What it can do

- Inspect the active window and act on a fresh screenshot. Mouse movement eases in and out, slows near small targets, and stops if you move the pointer away.
- Click named controls, drag, scroll, type Unicode text, and run short keyboard sequences such as **Ctrl+L → type → Enter**. A sequence checks that the observed window stays active.
- Read Windows accessibility labels or use Windows OCR when an image does not reach Buffy. Compact screenshot previews stay within 720 × 480 pixels and 18 KiB.
- Find apps through Windows Start search and use the visible Firefox address bar to open a website.

Try asking Buffy to open Calculator through Start search, calculate 48 × 17, and verify the result on screen.

## Desktop access

The MCP tools run in your signed-in Windows session. When Buffy calls a capture or text tool, screenshots, window titles, or recognized text can be returned to Freebuff. Use the connector on screens you are comfortable sharing with Buffy. Disable the integration in Freebuff to revoke access.

## Development

After setup, run the Windows test suite from the repository:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_connector
```

To also test live screenshot capture in an unlocked desktop session:

```powershell
$env:BUFFY_LIVE_TEST = '1'
.\.venv\Scripts\python.exe -m unittest -v test_connector
Remove-Item Env:BUFFY_LIVE_TEST
```

The tests do not print desktop text or image contents. The local environment and generated connector config stay out of Git.

### Optional HTTP transport

`serve_http.py` serves the same MCP tools on `127.0.0.1:8765/mcp`. It prompts for a bearer token or reads `BUFFY_DESKTOP_TOKEN`. Use a random token of at least 32 characters. A remote client needs an HTTPS reverse proxy that forwards the `Authorization` header. Stop the server with **Ctrl+C** when finished.
