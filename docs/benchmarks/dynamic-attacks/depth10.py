"""Paired UCCI depth-10 benchmark, run from src with the specified NNUE file."""
import argparse
import csv
import hashlib
from pathlib import Path
import random
import re
import statistics as stats
import subprocess
import time

NET = "xiangqi-c07e94a5c7cb.nnue"
HERE = Path(__file__).resolve().parent


def send(engine, command, end):
    print(command, file=engine.stdin, flush=True)
    output = []
    for line in engine.stdout:
        if line.startswith(("No such option", "ERROR")):
            raise ValueError(line)
        output.append(line.strip())
        if line.startswith(end):
            return output
    raise RuntimeError(command, output[-3:])


def setup(engine):
    settings = send(engine, "ucci", "ucciok")
    for key, value in (("Threads", 1), ("Hash", 16), ("MultiPV", 1)):
        if not any(line.startswith(f"option {key} type spin default {value} ") for line in settings):
            raise ValueError(key)
    send(engine, "setoption EvalFile " + NET + "\nisready", "readyok")


def search(engine, fen):
    send(engine, "uccinewgame\nposition fen " + fen + "\nisready", "readyok")
    start = time.perf_counter_ns()
    output = send(engine, "go depth 10", "bestmove")
    ns = time.perf_counter_ns() - start
    if not any("NNUE evaluation using " + NET + " enabled" in line for line in output):
        raise RuntimeError("NNUE missing")
    info = [line for line in output if line.startswith("info depth ")]
    last = info[-1].split()
    trace = "\n".join(re.sub(r" (time|nps|hashfull) \d+", "", s) for s in info + [output[-1]])
    peak = re.search(r"VmHWM:\s+(\d+)", Path(f"/proc/{engine.pid}/status").read_text())[1]
    score = last.index("score")
    return dict(ns=ns, engine_ms=last[last.index("time")+1], depth=last[2],
                nodes=last[last.index("nodes")+1], best=output[-1].split()[1],
                score=" ".join(last[score+1:score+3]), pv=" ".join(last[last.index("pv")+1:]),
                trace=hashlib.sha256(trace.encode()).hexdigest(), hwm_kib=peak)


def run(args):
    positions = (HERE / "xiangqi-100.fen").read_text().splitlines()
    if len(set(positions)) != 100 or not Path(NET).is_file():
        raise ValueError("Expected 100 distinct FENs and " + NET)
    engines = [subprocess.Popen([str(binary.resolve())], text=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE) for binary in (args.base, args.dynamic)]
    try:
        for engine in engines:
            setup(engine)
            for i in (0, 30, 70):
                search(engine, positions[i])
        with args.csv.open("x", newline="") as stream:
            keys = "round id version ns engine_ms depth nodes best score pv trace hwm_kib".split()
            writer = csv.DictWriter(stream, keys, lineterminator="\n")
            writer.writeheader()
            rng = random.Random(20261224)
            order = list(range(100))
            for r in range(args.rounds):
                if r % 2 == 0:
                    rng.shuffle(order)
                total = [0, 0]
                same = 0
                for j, idx in enumerate(order):
                    first = (j + r) % 2
                    results = []
                    for k in (first, 1-first):
                        data = search(engines[k], positions[idx])
                        total[k] += data["ns"]
                        results.append(data["trace"])
                        writer.writerow(dict(round=r+1, id=idx+1, version=k, **data))
                    same += results[0] == results[1]
                stream.flush()
                print(r+1, "seconds", [x/1e9 for x in total], "matched", same, flush=True)
    finally:
        for proc in engines:
            if proc.poll() is None:
                print("quit", file=proc.stdin, flush=True)
            proc.wait()


def summarize(path, summary):
    with path.open() as f:
        rows = list(csv.DictReader(f))
    pairs = {(int(r["round"]), int(r["id"]), int(r["version"])): r for r in rows}
    rounds = max(r[0] for r in pairs)
    if len(pairs) != len(rows) or len(rows) != rounds * 200:
        raise ValueError("Incomplete benchmark")
    for key in ("depth", "nodes", "best", "score", "pv", "trace"):
        print(key, "matching pairs", sum(pairs[r, i, 0][key] == pairs[r, i, 1][key]
                                         for r in range(1, rounds+1) for i in range(1, 101)))
    for v in (0, 1):
        times = [int(p["ns"])/1e6 for p in rows if int(p["version"]) == v]
        seconds = sum(times) / 1000
        n = sum(int(p["nodes"]) for p in rows if int(p["version"]) == v)
        peak = max(int(p["hwm_kib"]) for p in rows if int(p["version"]) == v)
        totals = [sum(int(pairs[r, i, v]["ns"]) for i in range(1, 101)) / 1e9
                  for r in range(1, rounds+1)]
        print(v, "median seconds/100", stats.median(totals))
        print(v, "mean seconds/100", seconds/rounds, "mean ms", stats.mean(times),
              "median ms", stats.median(times), "p95 ms", stats.quantiles(times, n=20,
              method="inclusive")[18], "NPS", n/seconds, "peak MiB", peak/1024)

    if summary:
        # Share the moves and scores only when all repetitions give the same result.
        fields = ("depth", "nodes", "best", "score", "pv", "trace")
        records = []
        for i in range(1, 101):
            paired = [[pairs[r, i, v] for r in range(1, rounds+1)] for v in (0, 1)]
            results = {tuple(p[k] for k in fields) for group in paired for p in group}
            if len(results) != 1 or paired[0][0]["depth"] != "10":
                raise ValueError(f"Inspect raw data for position {i}")
            times = [[int(p["ns"]) for p in group] for group in paired]
            medians = [stats.median(group)/1e6 for group in times]
            peaks = [max(int(p["hwm_kib"]) for p in group) for group in paired]
            records.append([i, *medians, *results.pop(), *peaks, *times[0], *times[1]])
        with summary.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["id", "base_median_ms", "dynamic_median_ms", *fields,
                             "base_peak_kib", "dynamic_peak_kib"] +
                            [f"{name}_ns_{r}" for name in ("base", "dynamic")
                             for r in range(1, rounds+1)])
            writer.writerows(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--dynamic", type=Path)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--summary", type=Path, help="Write one row per matched position")
    args = parser.parse_args()
    if args.base or args.dynamic:
        if not (args.base and args.dynamic) or args.rounds < 1:
            parser.error("Supply both binaries and a positive round count")
        run(args)
    summarize(args.csv, args.summary)
