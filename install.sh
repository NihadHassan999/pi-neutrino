#!/usr/bin/env bash
# Install the dotfiles from this repo into ~/.pi/agent and ~/muse.
# Does NOT install pi / muse-inference / model weights — see README.md.
set -euo pipefail
cd "$(dirname "$0")"

mkdir -p ~/.pi/agent/extensions ~/muse ~/.local/bin
cp pi/agent/settings.json ~/.pi/agent/settings.json
cp pi/agent/extensions/tok-per-sec.ts ~/.pi/agent/extensions/tok-per-sec.ts
[ -e ~/.pi/agent/models.json ] && cp ~/.pi/agent/models.json ~/.pi/agent/models.json.bak
cp pi/agent/models.json ~/.pi/agent/models.json
cp pi/agent/extensions/websearch.ts ~/.pi/agent/extensions/websearch.ts
cp bin/aioharness ~/.local/bin/aioharness && chmod +x ~/.local/bin/aioharness
cp muse/nano_serve.py muse/nano_worker.py ~/muse/

echo "Installed:"
echo "  ~/.pi/agent/settings.json"
echo "  ~/.pi/agent/extensions/tok-per-sec.ts"
echo "  ~/muse/nano_serve.py, ~/muse/nano_worker.py"
echo "  ~/.pi/agent/models.json (old one saved as .bak), websearch.ts, ~/.local/bin/aioharness"
echo "Also needed: Neutrino-2 (fermion) and a built native-kit bnk (BNK_BIN) — see README."
echo "Next: pi install git:github.com/Oyaxira/pi-visionizer  (if not already done)"
echo "Then: /login -> Google in pi, and start the server per README.md section 3."
