"""Check the saved UCCI results and exercise attack-table lifetimes in one UCI session."""
import csv
from pathlib import Path
import subprocess

from depth10 import HERE, search, send, setup


def verify_search(engine):
    positions = (HERE / "xiangqi-100.fen").read_text().splitlines()
    with (HERE / "baseline" / "results.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 100 or positions != [row["fen"] for row in rows]:
        raise ValueError("FENs differ from the recorded baseline")

    setup(engine)
    for i in (0, 30, 70):
        search(engine, positions[i])
    for i, row in enumerate(rows, 1):
        result = search(engine, row["fen"])
        result["bestmove"] = result["best"]
        # trace also checks intermediate depths, seldepth, MultiPV, WDL and tbhits.
        for key in ("depth", "nodes", "bestmove", "score", "pv", "trace"):
            if result[key] != row[key]:
                raise ValueError(f"FEN {i}, {key}: {result[key]} != {row[key]}")
    print(f"{len(rows)} depth-10 searches matched the saved baseline")


def verify_switches(engine):
    # Perft counts from tests/perft.sh. Revisit every optional table after release.
    cases = [
        ("xiangqi", 4, 3290240),
        ("nightrider", 4, 419019),
        ("grasshopper", 4, 635298),
        ("janggi", 4, 1065277),
        ("shogi", 4, 719731),
        ("capablanca", 4, 805128),
        ("chess", 5, 4865609),
    ]
    send(engine, "uci", "uciok")
    for variant, depth, nodes in cases * 2 + cases[:1]:
        send(engine, f"setoption name UCI_Variant value {variant}\nposition startpos\nisready",
             "readyok")
        actual = send(engine, f"go perft {depth}", "Nodes searched:")[-1]
        if actual != f"Nodes searched: {nodes}":
            raise ValueError(f"{variant} depth {depth}: {actual}")

    # Interrupt a live reader and use the new variant without an explicit position.
    send(engine, "setoption name UCI_Variant value nightrider\nposition startpos\ngo infinite",
         "info depth 4 ")
    output = send(engine, "setoption name UCI_Variant value grasshopper\nisready", "readyok")
    if not any(line.startswith("bestmove ") for line in output):
        raise ValueError("Search did not finish before switching variants")
    if send(engine, "go perft 4", "Nodes searched:")[-1] != "Nodes searched: 635298":
        raise ValueError("Wrong position after interrupting search")
    print("Variant switches and search interruption passed")


if __name__ == "__main__":
    for verify in (verify_search, verify_switches):
        with subprocess.Popen([Path("stockfish").resolve()], text=True, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as process:
            try:
                verify(process)
                print("quit", file=process.stdin, flush=True)
                if process.wait(timeout=10):
                    raise RuntimeError("Engine exited abnormally")
            finally:
                if process.poll() is None:
                    process.kill()
