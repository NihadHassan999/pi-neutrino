"""Run muse-inference's own server, but with the native worker swapped for nano_worker.py.
Nothing in site-packages is modified; we patch server_options in-process."""
import sys
from pathlib import Path
from muse_inference import glimmer

WORKER = str(Path.home() / "muse/nano_worker.py")
_orig = glimmer.server_options

def patched(model, settings):
    opts = _orig(model, settings)
    i = opts.index("--worker-bin")
    opts[i + 1] = WORKER
    return opts

glimmer.server_options = patched
from muse_inference.cli import main
sys.exit(main(sys.argv[1:]))
