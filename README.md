# pi + Muse Glimmer 1.5 setup

Run [pi](https://github.com/earendil-works/pi-coding-agent) (the coding agent)
against **Meta's Muse Glimmer 1.5 30B** locally, via
[muse-inference](https://dev.meta.ai/products/muse-code) — no cloud model
for the main agent. Images are handled by a separate free-tier vision model
(see [Vision](#vision)).

Verified on: macOS (Apple Silicon), pi **1.10.0**, muse-inference **0.1.0rc7**.

> This repo contains **no secrets, sessions, logs, or model weights**.
> `auth.json`, `models-store.json`, and `sessions/` are deliberately excluded.

## Architecture

```
pi (text-only model) ──OpenAI-compatible──▶ muse-inference serve :8000
                                              └─ ExecuTorch worker (metal-int4-text)
                                                 Muse-Glimmer-1.5-30B-ExecuTorch

images ──▶ pi-visionizer ──▶ Google Gemini 3.1 Flash Lite (free tier)
         (describe_image tool / context hook)   ~$0.0012/image at list prices
```

The main model is text-only (`input: ["text"]`), so pi-visionizer describes
images with Gemini and feeds the text back to glimmer.

## 1. Install pi

```bash
npm install -g @earendil-works/pi-coding-agent
pi --version   # 1.10.0
```

## 2. Install muse-inference and pull Glimmer 1.5

```bash
# Python 3.12 venv, e.g. ~/muse/.venv
python3.12 -m venv ~/muse/.venv
~/muse/.venv/bin/pip install muse-inference==0.1.0rc7

~/muse/.venv/bin/muse-inference pull glimmer
# Downloads meta-models/Muse-Glimmer-1.5-30B-ExecuTorch (metal-int4-text)
# to ~/.cache/huggingface/ — several GB, ~23 min on a slow link.
```

## 3. Start the server

```bash
~/muse/.venv/bin/muse-inference serve --host 127.0.0.1 --port 8000 &
curl -s http://127.0.0.1:8000/v1/models
# {"data":[{"id":"glimmer_1_5","context_length":131072, ...}]}
```

Server config (from the running process): `model_id: glimmer_1_5`,
`context: 131072`, `default_max_tokens: 16384`, `concurrency: 4`,
`tool_parser: atem`, `reasoning_efforts: [low, medium, high, xhigh]`,
`dflash: true`.

## 4. Launch pi against it

`muse-inference serve pi` does this for you: it starts the server, registers
the `muse-inference` pi extension (`~/.pi/agent/extensions/muse-inference.js`,
a symlink to `muse_inference/pi.mjs`), sets `MUSE_INFERENCE_PI_MODEL`, and
runs `pi --extension … --provider muse-inference --model glimmer_1_5`.

The equivalent env var (what the launcher sets):

```bash
export MUSE_INFERENCE_PI_MODEL='{"baseUrl":"http://127.0.0.1:8000/v1","id":"glimmer_1_5","contextWindow":131072,"maxTokens":32768,"reasoningEfforts":["low","medium","high"],"input":["text"]}'
pi --provider muse-inference --model glimmer_1_5
```

## 5. Dotfiles in this repo

Copy into place (or run `./install.sh`):

| Repo path | Installs to | What it is |
|---|---|---|
| `pi/agent/settings.json` | `~/.pi/agent/settings.json` | Registers the pi-visionizer package |
| `pi/agent/extensions/tok-per-sec.ts` | `~/.pi/agent/extensions/tok-per-sec.ts` | Footer `⚡ tok/s` live rate + `/toks` command |
| `muse/nano_serve.py`, `muse/nano_worker.py` | `~/muse/` | **Experimental** nanoattention worker (see below) |

## Vision

```bash
pi install git:github.com/Oyaxira/pi-visionizer
```

Then authenticate Google (free tier, no card):

```bash
gh auth login --hostname github.com --git-protocol https --web   # unrelated; for GitHub
# In pi: /login → Google → paste a free key from https://aistudio.google.com/apikey
# (stored in ~/.pi/agent/auth.json, mode 0600 — never commit it)
```

pi-visionizer's default vision model is `google/gemini-3.1-flash-lite`
($0.25/1M input, $1.50/1M output, capped at 1024 output tokens).
Verified: 5 parallel `describe_image` calls all succeeded on the free tier.
`/visionizer-status` should show it available; `/reload` after installing.

## Experimental: nanoattention worker

`muse/nano_serve.py` + `muse/nano_worker.py` swap muse-inference's native
ExecuTorch worker for a [nanoattention](https://github.com/justrach/nanoattention)
`nano-glimmer` binary (Zig, `~/src/nanoattention/build/glimmer/nano-glimmer`),
with a 30B int4 safetensors model in `~/.cache/muse-glimmer-1.5-30b-int4`
and a draft model for speculative decoding. It speaks muse-inference's
multiplexed JSONL worker protocol, one process per request, sequential.

**This is not what is currently running** — the live server uses the native
ExecuTorch worker. The nano path is greedy-only, no images, and slower to
start per request. Kept here for reference / benchmarking.

## Troubleshooting

- `pi -p` from a bare shell says "No models available" — the
  `muse-inference` provider only exists when launched via
  `muse-inference serve pi` (or with the extension + env var above).
- Vision calls failing: check `/visionizer-status`, then the key in
  `~/.pi/agent/auth.json` (AI Studio → API Keys; watch for "Account inactive").
- Server not responding: `curl http://127.0.0.1:8000/v1/models` and check
  `~/muse/glimmer-server.log`.
