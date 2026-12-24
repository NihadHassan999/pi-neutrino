#!/usr/bin/env bash
# Install the dotfiles from this repo into ~/.pi/agent and ~/muse.
# Does NOT install pi / muse-inference / model weights — see README.md.
set -euo pipefail
cd "$(dirname "$0")"

mkdir -p ~/.pi/agent/extensions ~/muse
cp pi/agent/settings.json ~/.pi/agent/settings.json
cp pi/agent/extensions/tok-per-sec.ts ~/.pi/agent/extensions/tok-per-sec.ts
cp muse/nano_serve.py muse/nano_worker.py ~/muse/

echo "Installed:"
echo "  ~/.pi/agent/settings.json"
echo "  ~/.pi/agent/extensions/tok-per-sec.ts"
echo "  ~/muse/nano_serve.py, ~/muse/nano_worker.py"
echo "Next: pi install git:github.com/Oyaxira/pi-visionizer  (if not already done)"
echo "Then: /login -> Google in pi, and start the server per README.md section 3."
