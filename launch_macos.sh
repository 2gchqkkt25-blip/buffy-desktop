#!/bin/bash
# Start the Buffy Desktop connector with the bundled Python runtime.
# macOS marks downloaded files as quarantined. Clear the quarantine for this
# folder here, before the bundled Python starts. This stops Gatekeeper from
# blocking "python3.13" when Freebuff Desktop starts the connector.

HERE="$(cd "$(dirname "$0")" && pwd)"
/usr/bin/xattr -dr com.apple.quarantine "$HERE" >/dev/null 2>&1 || true
exec "$HERE/runtime/python/bin/python3" "$HERE/macos_desktop.py" "$@"
