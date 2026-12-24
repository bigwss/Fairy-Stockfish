"""Compare the two benchmark builds. See stockfish-peak-memory.md for setup."""
import argparse
import csv
import re
import subprocess
import time
from pathlib import Path
from statistics import median

# Start positions, chess depth 5 and other variants depth 4 (tests/perft.sh).
CASES = {"xiangqi": 3290240, "chess": 4865609, "shogi": 719731, "janggi": 1065277,
         "capablanca": 805128, "nightrider": 419019, "grasshopper": 635298}
NET = "xiangqi-c07e94a5c7cb.nnue"
FIELDS = "variant round version lists moves gen_ns leaves perft_ns nodes search_ns hwm_kib best score depth"


def send(proc, command, end):
    print(command, file=proc.stdin, flush=True)
    lines = []
    for line in proc.stdout:
        lines.append(line.strip())
        if line.startswith(end):
            return lines
    raise RuntimeError(command, proc.wait(), lines[-3:])


def launch(binary, *args):
    return subprocess.Popen([binary, *args], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True)


def stop(processes):
    for proc in processes:
        if proc.poll() is None:
            print("quit", file=proc.stdin, flush=True)
        if proc.wait() != 0:
            raise RuntimeError(proc.args, proc.returncode)


def movegen(binaries, directory, rounds):
    corpus = [directory / f"corpus{i}.txt" for i in range(2)]
    processes = [launch(b, "--movegen-bench", f) for b, f in zip(binaries, corpus)]
    rows = {}
    try:
        for variant, expected in CASES.items():
            ready = [send(p, variant, "ready ")[-1].split() for p in processes]
            if ready[0] != ready[1] or int(ready[0][3]) != expected:
                raise ValueError("Perft or move count mismatch", ready)
            if corpus[0].read_bytes() != corpus[1].read_bytes():
                raise ValueError("Positions or ordered legal moves differ", variant)
            for r in range(rounds):
                for i in (r % 2, 1 - r % 2):
                    _, gen, perft = send(processes[i], "run", "timed ")[-1].split()
                    rows[variant, r, i] = [512 * 256, int(ready[0][2]) * 256, gen, expected, perft]
            for p in processes:
                print("next", file=p.stdin, flush=True)
    finally:
        stop(processes)
    return rows


def search(binaries, rows, output, rounds):
    with output.open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS.split())
        for v in CASES:
            processes = [launch(b) for b in binaries]
            try:
                setup = ("ucci\nsetoption EvalFile " + NET if v == "xiangqi"
                         else "uci\nsetoption name UCI_Variant value " + v)
                for p in processes:
                    lines = send(p, setup + "\nisready", "readyok")
                    if any("No such option" in line for line in lines):
                        raise ValueError(lines)
                for r in range(-1, rounds):  # warm up once
                    reports = []
                    for i in (r % 2, 1 - r % 2):
                        p = processes[i]
                        reset = "uccinewgame" if v == "xiangqi" else "ucinewgame"
                        send(p, reset + "\nposition startpos\nisready", "readyok")
                        start = time.perf_counter_ns()
                        lines = send(p, "go nodes 200000", "bestmove")
                        elapsed = time.perf_counter_ns() - start
                        if v == "xiangqi" and not any("NNUE evaluation using " + NET + " enabled"
                                                      in line for line in lines):
                            raise ValueError("NNUE not enabled")
                        reports.append([re.sub(r" (time|nps|hashfull) \d+", "", line)
                                        for line in lines if line.startswith(("info depth ", "bestmove "))])
                        last = reports[-1][-2].split()
                        status = Path(f"/proc/{p.pid}/status").read_text()
                        peak = re.search(r"VmHWM:\s+(\d+)", status)[1]
                        if r >= 0:
                            writer.writerow([v, r, i, *rows[v, r, i], last[last.index("nodes") + 1],
                                             elapsed, peak, lines[-1].split()[1],
                                             last[last.index("score") + 2], last[2]])
                    if reports[0] != reports[1]:
                        raise ValueError("Search reports differ", v, r, reports)
                    stream.flush()
            finally:
                stop(processes)


def summarize(path):
    with path.open() as stream:
        data = list(csv.DictReader(stream))
    for count, ns in [("lists", "gen_ns"), ("leaves", "perft_ns"), ("nodes", "search_ns")]:
        print(count + "/s", "baseline", "compressed", "change")
        for v in CASES:
            a, b = [median(int(row[count]) * 1e9 / int(row[ns]) for row in data
                           if row["variant"] == v and row["version"] == version)
                    for version in ("0", "1")]
            print(f"{v:14s} {a:10.0f} {b:10.0f} {b / a - 1:+.2%}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="build directory, or an existing CSV to summarize")
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    root = args.path.resolve()
    if root.is_file():
        summarize(root)
    else:
        if not Path(NET).is_file() or args.rounds < 1:
            parser.error("Run in src with the NNUE file and a positive number of rounds")
        engines = [root / name / "src" / "stockfish" for name in ("base", "packed")]
        result = root / "results.csv"
        if result.exists():
            parser.error(f"{result} exists, choose a fresh build directory")
        search(engines, movegen(engines, root, args.rounds), result, args.rounds)
        summarize(result)
