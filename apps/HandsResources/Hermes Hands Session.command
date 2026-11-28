#!/bin/sh
set -eu
umask 077
app_root="$(/usr/bin/dirname "$0")"
hands_profile="$HOME/.hermes/hands-control/session"
if ! /opt/homebrew/bin/python3 - <<'PY'
from pathlib import Path
import json
import sys
root = Path.home() / '.hermes'
try:
    controller = json.loads((root / 'control-center/state.json').read_text())
    guard = json.loads((root / 'incubator-runtime/server.json').read_text())
    if controller['active'] or not guard.get('ready') or (root / 'control-center/emergency-stop.json').exists():
        sys.exit(1)
except (OSError, KeyError, ValueError):
    sys.exit(1)
PY
then
    printf '%s\n' 'Pause Thinker at a checkpoint with its guarded model service still available. Clear any emergency stop through Thinker before using this session.'
    exit 1
fi
if ! /usr/bin/curl -fsS --max-time 3 http://127.0.0.1:11434/api/version >/dev/null; then
    printf '%s\n' 'The local model service is unavailable.'
    exit 1
fi
/bin/mkdir -p "$hands_profile"
if [ ! -f "$hands_profile/config.yaml" ]; then
    /bin/cp -n "$app_root/HandsSession.yaml" "$hands_profile/config.yaml"
fi
export HERMES_HOME="$hands_profile"
export PLAYWRIGHT_BROWSERS_PATH="$HOME/.hermes/tools"
exec "$HOME/.local/bin/hermes" chat --toolsets web,browser,file,terminal,computer_use --in "$hands_profile"
