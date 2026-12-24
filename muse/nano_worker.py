#!/Users/nihad.hassan/muse/.venv/bin/python
"""Stand-in worker: speaks muse-inference's multiplexed JSONL worker protocol,
but runs each generation through nano-glimmer (nanoattention) instead of the
ExecuTorch worker.  One nano-glimmer process per request; sequential.

Limits: greedy decoding only (temperature/top_p ignored), no images, output is
produced when the process finishes (then replayed as token chunks)."""
import json, os, re, subprocess, sys, tempfile, threading, time
from pathlib import Path
from tokenizers import Tokenizer

HOME = Path.home()
NANO = os.environ.get("NANO_BIN", str(HOME / "src/nanoattention/build/glimmer/nano-glimmer"))
MODEL = os.environ.get("NANO_MODEL", str(HOME / ".cache/muse-glimmer-1.5-30b-int4"))
DRAFT = os.environ.get("NANO_DRAFT", str(HOME / ".cache/muse-glimmer-1.5-30b-int4-assistant"))
PREFIX = os.environ.get("NANO_PREFIX_CACHE", str(HOME / ".cache/nano-prefix-cache"))
NO_DRAFT = os.environ.get("NANO_NO_DRAFT") == "1"
USE_PREFIX = os.environ.get("NANO_PREFIX", "1") == "1"
LOG = open(os.environ.get("NANO_WORKER_LOG", str(HOME / "muse/nano-worker.log")), "a", buffering=1)

args = {}
for a in sys.argv[1:]:
    if a.startswith("--") and "=" in a:
        k, v = a[2:].split("=", 1)
        args[k] = v
BOS = int(args.get("bos_id", 200000))
EOS = int(args.get("eos_id", 200001))
MAXCTX = int(args.get("max_session_tokens", 131072))
tok = Tokenizer.from_file(str(Path(args["tokenizer"]) / "tokenizer.json"))
Path(PREFIX).mkdir(parents=True, exist_ok=True)

out_lock = threading.Lock()
def send(obj):
    with out_lock:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

procs = {}      # request_id -> Popen
cancelled = set()
sessions = set()

def run(req):
    rid = req["request_id"]
    prompt = req.get("prompt")
    if prompt is None:
        segs = req.get("prompt_segments") or []
        if any(not isinstance(s, str) for s in segs):
            send({"request_id": rid, "error": "images unsupported by nano worker", "code": "unsupported"})
            return
        prompt = "".join(segs)
    ids = [BOS] + tok.encode(prompt, add_special_tokens=False).ids
    mx = req.get("max_new_tokens", -1)
    if not isinstance(mx, int) or mx <= 0:
        mx = 8192
    mx = max(1, min(mx, MAXCTX - len(ids) - 8))
    if len(ids) + 8 >= MAXCTX:
        send({"request_id": rid, "error": "context too long", "code": "context_length_exceeded",
              "context_overflow": {"prompt_tokens": len(ids), "context_length": MAXCTX, "completion_tokens": 0}})
        return
    cmd = [NANO, "--model", MODEL, "--raw", "--prompt-tokens", ",".join(map(str, ids)),
           "--max-tokens", str(mx), "--max-ctx", str(min(MAXCTX, len(ids) + mx + 64))]
    if NO_DRAFT:
        cmd.append("--no-draft")
    else:
        cmd += ["--draft", DRAFT]
    if USE_PREFIX:
        cmd += ["--prefix-cache", PREFIX]
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         cwd=str(HOME / "src/nanoattention"))
    procs[rid] = p
    so, se = p.communicate()
    procs.pop(rid, None)
    total_ms = (time.time() - t0) * 1000
    if rid in cancelled:
        cancelled.discard(rid)
        send({"request_id": rid, "done": True, "finish_reason": "stop", "matched_stop": "", "cancelled": True})
        return
    gen, stats = [], {}
    for line in so.splitlines():
        if line.startswith("GEN_TOKENS "):
            s = line[11:].strip()
            gen = [int(x) for x in s.split(",") if x]
    for line in se.splitlines():
        if line.startswith("STATS "):
            stats = dict(kv.split("=", 1) for kv in line[6:].split() if "=" in kv)
    LOG.write(f"rid={rid} prompt={len(ids)} gen={len(gen)} wall_ms={total_ms:.0f} stats={stats}\n")
    if p.returncode != 0 and not gen:
        LOG.write(se[-2000:] + "\n")
        send({"request_id": rid, "error": f"nano-glimmer failed rc={p.returncode}", "code": "worker_failed"})
        return
    hit_eos = bool(gen) and gen[-1] == EOS
    if hit_eos:
        gen = gen[:-1]
    # stop strings: cut at the earliest match in the decoded text
    stops = [s for s in (req.get("stop") or []) if s]
    pieces, text_so_far, matched, finish = [], "", None, "stop" if hit_eos else "length"
    prev = ""
    for i in range(len(gen)):
        cur = tok.decode(gen[: i + 1], skip_special_tokens=False)
        if cur.endswith("\ufffd"):
            continue
        delta = cur[len(prev):] if cur.startswith(prev) else cur
        prev = cur
        text_so_far += delta
        hit = [(text_so_far.find(s), s) for s in stops if s in text_so_far]
        if hit:
            pos, s = min(hit)
            keep = text_so_far[: pos]
            already = len(text_so_far) - len(delta)
            if len(keep) > already:
                pieces.append(keep[already:])
            matched, finish = s, "stop"
            break
        pieces.append(delta)
    else:
        tail = tok.decode(gen, skip_special_tokens=False)[len(prev):] if gen else ""
        if tail:
            pieces.append(tail)
    for pc in pieces:
        if pc:
            send({"request_id": rid, "token": pc})
    done = {"request_id": rid, "done": True, "finish_reason": finish,
            "prompt_tokens": len(ids), "completion_tokens": len(gen),
            "reused_prompt_tokens": 0, "prefilled_prompt_tokens": len(ids),
            "total_ms": total_ms}
    if matched is not None:
        done["matched_stop"] = matched
    for k_in, k_out in (("decode_tok_s", "decode_tok_s"), ("prefill_tok_s", "prefill_tok_s")):
        try:
            done[k_out] = float(stats[k_in])
        except Exception:
            pass
    send(done)

gen_lock = threading.Lock()   # one nano-glimmer at a time (memory)
def run_locked(req):
    with gen_lock:
        try:
            run(req)
        except Exception as e:  # noqa
            LOG.write(f"exception: {e!r}\n")
            send({"request_id": req["request_id"], "error": f"nano worker error: {e}", "code": "worker_failed"})

send({"ready": True, "multiplexed": True, "max_named_sessions": 4, "supports_ignore_eos": False,
      "supports_image": False, "supports_video": False, "max_inflight_requests": 4})

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    op, rid = req.get("op"), req.get("request_id")
    if op == "generate":
        threading.Thread(target=run_locked, args=(req,), daemon=True).start()
    elif op == "open":
        existed = req["session_id"] in sessions
        sessions.add(req["session_id"]); send({"request_id": rid, "opened": True})
    elif op == "reset":
        send({"request_id": rid, "reset": True})
    elif op == "close":
        existed = req["session_id"] in sessions
        sessions.discard(req["session_id"]); send({"request_id": rid, "closed": True, "existed": existed})
    elif op == "cancel":
        t = req.get("target_request_id")
        cancelled.add(t)
        p = procs.get(t)
        if p:
            p.kill()
        send({"request_id": rid, "cancelled": True})
    else:
        send({"request_id": rid, "error": f"unknown op {op}", "code": "bad_request"})
for p in list(procs.values()):
    p.kill()
