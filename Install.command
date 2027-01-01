#!/bin/bash
# One-step setup for the ready-to-run macOS download. No Python install is needed.

cd "$(dirname "$0")" || exit 1
PY="runtime/python/bin/python3"

# macOS marks every file from a downloaded ZIP as quarantined. Clear it for
# the whole folder before the bundled Python starts. Without this, macOS asks
# for approval again for python3 and for each bundled library it loads.
/usr/bin/xattr -dr com.apple.quarantine "$PWD" >/dev/null 2>&1 || true

fail() {
  echo
  echo "$1"
  echo
  read -r -n 1 -p "Press any key to close." _
  echo
  exit 1
}

[ -x "$PY" ] || fail "The bundled Python runtime is missing. Download the release again and keep the whole folder together."
"$PY" -c "import mcp, PIL, Quartz, Vision, ApplicationServices, AppKit" >/dev/null 2>&1 \
  || fail "The bundled Python runtime cannot start on this Mac. Download the release for the right chip (Apple Silicon or Intel)."

OUT=$("$PY" setup_local.py --command) || fail "Setup failed. See the message above."

COPIED=""
if printf '%s\n' "$OUT" | pbcopy 2>/dev/null; then
  COPIED=" (copied to your clipboard)"
fi

echo "Buffy Desktop for macOS is ready."
echo
echo "Command$COPIED:"
echo "$OUT"
echo
echo "Next steps:"
echo " 1. Open System Settings -> Privacy & Security -> Accessibility and turn on Freebuff Desktop."
echo " 2. Open System Settings -> Privacy & Security -> Screen Recording and turn on Freebuff Desktop."
echo " 3. Quit and reopen Freebuff Desktop."
echo " 4. In Freebuff Desktop, open Integrations -> Custom MCP -> This computer."
echo "    Name: buffy-desktop"
echo "    Command: paste the command above."
echo " 5. Select Add, enable the tools, and send this message in your Buffy thread:"
echo "    Use buffy-desktop to tell me your connector version and my active window title."
echo
echo "Keep this folder where it is. Freebuff starts the connector from this folder."
echo
read -r -n 1 -p "Press any key to close." _
echo
