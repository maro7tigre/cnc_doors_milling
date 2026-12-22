"""Compare a directory of trusted NGC files with the native interpreter."""

from pathlib import Path
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from doorwizard.linuxcnc.native import runtime
from doorwizard.linuxcnc.program import simulate, simulate_approximate


def difference(native, estimate):
    if not estimate.complete:
        return str(estimate.issues[-1])
    if len(native.moves) != len(estimate.moves):
        return f"move count {len(estimate.moves)} vs {len(native.moves)}"
    for n, (a, b) in enumerate(zip(native.moves, estimate.moves), 1):
        if (a.line, a.mode, a.plane) != (b.line, b.mode, b.plane):
            return f"line, mode or plane at move {n}"
        if math.dist(a.points[-1], b.points[-1]) > 0.001:
            return f"endpoint at move {n} line {a.line}"
    return ""


if __name__ == "__main__":
    if not runtime():
        raise SystemExit("A working AXIS interpreter is required")
    counts = {"matched": 0, "different": 0, "native stopped": 0}
    for path in sorted(Path(sys.argv[1]).glob("*.ngc")):
        source = path.read_text(errors="replace")
        native = simulate(source)
        if not native.complete:
            counts["native stopped"] += 1
            print(path.name, "native stopped", native.issues[-1].message)
            continue
        diff = difference(native, simulate_approximate(source, fragment=False))
        counts["different" if diff else "matched"] += 1
        if diff:
            print(path.name, diff)
    print(runtime()[1], counts)
