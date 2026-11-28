"""Does a different thread count for prefill and decode make a real quiz run faster on the Pi 5?

Records every model call of one summary+quiz run, then replays exactly those calls (greedy, so outputs can be
compared) with 4, 3 or 2 threads, Switching threads inside a generation (4 for prefill, 2 for decode) was tried first and crashed the runtime
with a bus error, so only fixed settings are compared.

    python scripts/pi_thread_split.py passage.txt      # -> results/pi_thread_split.json
"""
import contextlib, io, json, runpy, statistics, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from sakshi.backends import executorch_backend as E  # noqa: E402

CALLS, ORIG = [], E.ExecuTorchBackend.generate
GURU, SUMMARY = ROOT / "models/guru-0.6b-2job", ROOT / "models/qwen3-0.6b-fast"


def record(passage):
    def spy(self, prompt, max_new_tokens=64, temperature=0.0, seed=None, task=None, payload=None, stop_regex=None):
        CALLS.append({"model": self.model_path, "tok": self.tokenizer_path, "prompt": prompt,
                      "max_new_tokens": max_new_tokens, "stop_regex": stop_regex})
        return ORIG(self, prompt, max_new_tokens, temperature, seed, task, payload, stop_regex)
    E.ExecuTorchBackend.generate = spy
    sys.argv = ["backup_quiz.py", "demo", passage, "--quiz", "2job", "--model", str(GURU), "--summary-model", str(SUMMARY)]
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            runpy.run_path(str(ROOT / "scripts/backup_quiz.py"), run_name="__main__")
        except SystemExit:
            pass
    E.ExecuTorchBackend.generate = ORIG


tok = {}


def replay(config):
    from executorch.extension.pybindings.portable_lib import _unsafe_reset_threadpool as pool
    backends = {}
    for c in CALLS:
        if c["model"] not in backends:
            backends[c["model"]] = E.ExecuTorchBackend(c["model"], c["tok"])

    def once():
        tok.update(prompt=0, new=0)
        texts, t = [], time.perf_counter()
        for c in CALLS:
            pool(int(config))
            r = backends[c["model"]].generate(c["prompt"], max_new_tokens=c["max_new_tokens"], stop_regex=c["stop_regex"])
            texts.append(r.text)
            tok["prompt"] += r.prompt_tokens
            tok["new"] += r.new_tokens
        return time.perf_counter() - t, texts
    once()  # warm-up
    return once()


def main():
    load_pool = E.load_kernel_libraries
    load_pool()
    record(sys.argv[1])
    vc = lambda a: subprocess.check_output(["vcgencmd", a], text=True).strip()
    results, outputs = {}, {}
    order = ["4", "3", "2"]
    for rnd in range(3):                       # interleaved rounds, so slow drift hits every setting alike
        for cfg in order[rnd:] + order[:rnd]:
            secs, texts = replay(cfg)
            results.setdefault(cfg, []).append(round(secs, 2))
            outputs.setdefault(cfg, texts)
            print(rnd, cfg, round(secs, 2), vc("measure_temp"), flush=True)
            time.sleep(20)
    out = {"model_calls": len(CALLS), "tokens": dict(tok), "seconds": results,
           "median_s": {k: statistics.median(v) for k, v in results.items()},
           "same_text_as_4_threads": {k: v == outputs["4"] for k, v in outputs.items()},
           "throttled": vc("get_throttled")}
    (ROOT / "results/pi_thread_split.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out))


if __name__ == "__main__":
    main()
