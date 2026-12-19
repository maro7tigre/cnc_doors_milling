"""Bounded offline preview of LinuxCNC blocks and Door Wizard templates."""

from dataclasses import dataclass, field
import re

from .expressions import Reader, Unsupported
from .motion import Machine, Move, G_GROUP, M_GROUP


@dataclass(frozen=True)
class Issue:
    line: int
    message: str
    warning: bool = False
    column: int = 0
    length: int = 0


@dataclass
class Program:
    moves: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    complete: bool = True
    engine: str = "Estimate"


@dataclass
class Block:
    line: int
    text: str
    label: str = ""
    action: str = ""
    target: int = -1
    literal: tuple = ()


FLOW = re.compile(r"O(\d+|<[^>]+>)([A-Z]+)(.*)")
TEMPLATE = re.compile(r"\{([^{}]+)\}")
CLOSERS = {"ENDIF": "IF", "ENDWHILE": "WHILE", "ENDREPEAT": "REPEAT", "ENDSUB": "SUB"}


def expand(source, variables):
    """Map even multiline profile substitutions to the invoking template line."""
    size = 0
    if len(source) > 3000000:
        raise Unsupported("Document exceeds preview size limit")
    for line, original in enumerate(source.split("\n"), 1):
        if len(original) > 4096:
            raise Unsupported(f"Line {line} exceeds preview length limit")
        remaining = 3000000 - size

        def replace(match):
            nonlocal remaining
            name, sep, default = match[1].partition(":")
            if name.startswith("$"):
                value = variables.get(name[1:])
                if value is not None:
                    value = str(value)
                    remaining -= len(value)
                    if remaining < 0:
                        raise Unsupported(f"Expansion exceeds preview limit at line {line}")
                    return value
            elif sep:
                return default
            return match[0]

        # Profile text can contain its own defaults. Never recursively
        # expand arbitrary references or self-referential variables.
        text = TEMPLATE.sub(replace, original)
        text = re.sub(r"\{[^{}:$]+:([^{}]*)\}", r"\1", text)
        size += len(text) + 1
        if size > 3000000:
            raise Unsupported("Expanded document exceeds preview limit")
        for part in text.split("\n"):
            yield line, part


def compile_blocks(source, variables, result):
    blocks, stack, subs = [], [], {}
    original_lines = source.split("\n") if len(source) <= 3000000 else []
    delimiter = None
    for line, raw in expand(source, variables):

        def error(message, column=0, length=0):
            result.issues.append(Issue(line, message, False, column, length))

        if len(blocks) >= 100000 or len(result.issues) >= 1000:
            raise Unsupported(f"Preview size or diagnostic limit at line {line}")
        if len(raw) > 4096:
            raise Unsupported(f"Line {line} exceeds preview length limit")
        text = re.sub(r"\([^()]*\)|;.*", lambda m: " " * len(m[0]), raw)
        columns = [i for i, c in enumerate(text) if not c.isspace()]
        if "(" in text or ")" in text:
            error("Check for nested or unmatched comment parentheses")
        text = "".join(text.upper().split())
        if not text:
            continue
        if text == "%":
            if delimiter is not None:
                delimiter = None
                break
            delimiter = line
            continue
        prefix = re.match(r"^/?(?:N\d+)?", text).end()
        text = text[prefix:]
        columns = columns[prefix:]
        if not text:
            continue
        depth = 0
        for c in text:
            depth += (c == "[") - (c == "]")
            if depth < 0:
                break
        if depth:
            error("Unmatched expression bracket")
        if "{" in text or "}" in text:
            error("Unresolved template variable. Supply a value or default")
        index = len(blocks)
        b = Block(line, text)
        blocks.append(b)
        match = FLOW.fullmatch(text)
        if not match:
            # Check independent literal blocks even after an earlier error
            # has stopped execution. Keep columns in the original source.
            if not depth and not set("#{}").intersection(text):
                reader = Reader(text, {})
                try:
                    b.literal = words(reader)
                except (ArithmeticError, ValueError, RecursionError) as exc:
                    start = columns[min(reader.start, len(columns) - 1)]
                    end = columns[min(max(reader.start, reader.i - 1), len(columns) - 1)] + 1
                    if raw != original_lines[line - 1]:
                        start, end = 0, 0
                    error(str(exc), start, end - start)
            continue
        b.label, b.action, b.text = match.groups()
        if b.action == "ELSEIF":
            # An IF that jumps over an unsupported branch must not silently
            # skip a possible motion in that branch.
            first = blocks[stack[-1]].line if stack else line
            result.issues.append(Issue(first, "ELSEIF branches are not simulated", True))
        # A WHILE with the open DO's label tests the loop at the bottom.
        if b.action == "WHILE" and stack:
            top = blocks[stack[-1]]
            if top.action == "DO" and top.label == b.label:
                b.action = "DO_TEST"
                b.target = stack.pop()
                top.target = index
                if not b.text:
                    error("Expected a condition after WHILE")
                continue
        if b.action in ("DO", "BREAK", "CONTINUE") and b.text:
            error("Unexpected text after O-word")
        if b.action in ("BREAK", "CONTINUE"):
            for opener in reversed(stack):
                loop = blocks[opener]
                if loop.action == "SUB":
                    break
                if loop.action in ("DO", "WHILE") and loop.label == b.label:
                    b.target = opener
                    break
            if b.target < 0:
                error(f"O{b.label} {b.action} needs a matching DO or WHILE loop")
            continue
        if b.action in ("ELSE", "ENDIF", "ENDWHILE", "ENDREPEAT", "SUB") and b.text:
            error("Unexpected text after O-word")
        if b.action == "DO" or b.action in CLOSERS.values():
            if b.action == "SUB":
                if b.label in subs:
                    error(f"Duplicate O{b.label} subroutine")
                subs[b.label] = index
            stack.append(index)
        elif b.action in CLOSERS or b.action == "ELSE":
            expected = CLOSERS.get(b.action, "IF")
            if not stack:
                error(f"Unexpected {b.action}")
                continue
            top = blocks[stack[-1]]
            if top.label != b.label or top.action != expected:
                error(f"Expected closing word for O{top.label} {top.action}")
                continue
            if b.action == "ELSE":
                if top.target != -1:
                    error("Duplicate ELSE")
                top.target = index
            else:
                b.target = stack.pop()
                if top.target >= 0:
                    blocks[top.target].target = index
                else:
                    top.target = index
    for index in stack:
        b = blocks[index]
        result.issues.append(Issue(b.line, f"Unclosed O{b.label} {b.action}"))
    if delimiter:
        result.issues.append(Issue(delimiter, "Missing closing %"))
    return blocks, subs


def words(reader):
    """Assignments on this line take effect only after all values are read."""
    codes, ms, values, assignments = {}, {}, {}, {}
    while reader.i < len(reader.text):
        reader.start = reader.i
        letter = reader.text[reader.i]
        if letter == "#":
            key = reader.parameter()
            if not reader.take("="):
                raise ValueError("Expected = after parameter")
            assignments[key] = reader.value()
            continue
        if letter not in "GMXYZABCUVWIJKRFSTPQDLHE$":
            raise ValueError(f"Unexpected character {letter!r}")
        reader.i += 1
        value = reader.value()
        if letter in "GM":
            groups, seen = (G_GROUP, codes) if letter == "G" else (M_GROUP, ms)
            if value not in groups:
                raise ValueError(f"Unknown LinuxCNC code {letter}{value:g}")
            group = groups[value]
            if group in seen:
                raise ValueError(
                    f"{letter}{seen[group]:g} and {letter}{value:g} share a modal group"
                )
            seen[group] = value
        elif letter in values:
            raise ValueError(f"Duplicate {letter} word")
        else:
            values[letter] = value
    reader.params.update(assignments)
    return codes, tuple(ms.values()), values


DEFAULT_DIAMETER = 15.0


def simulate_approximate(
    source, variables=None, *, sign=1, budget=50000, diameter=DEFAULT_DIAMETER
):
    result = Program()
    machine = Machine()
    params = {"_X_SIGN": sign, 5410: diameter}
    calls, repeats = [], {}
    warnings = set()
    sign_set = False
    pc = points = 0
    line = 1

    def warn(message):
        if message not in warnings:
            result.issues.append(Issue(line, message, True))
            warnings.add(message)

    try:
        blocks, subs = compile_blocks(source, variables or {}, result)
        invalid = {issue.line for issue in result.issues}
        while pc < len(blocks):
            b = blocks[pc]
            line = b.line
            if line in invalid:
                result.complete = False
                break
            budget -= 1
            if budget < 0 or points > 150000:
                raise Unsupported("Preview limit reached. Check loop conditions and program size")
            if "_X_SIGN" in b.text and not b.text.startswith("#<_X_SIGN>=") and not sign_set:
                warn("Standalone profile uses assumed X direction")
            if "#5410" in b.text:
                warn(f"Using simulated tool diameter {diameter:g} mm for #5410")
            params["_SELECTED_TOOL"] = machine.tool
            for axis, p, off in zip("XYZ", machine.position, machine.offset):
                params["_" + axis] = (p - off) / machine.unit
            reader = Reader(b.text, params)
            op = b.action
            nxt = pc + 1
            if op in ("IF", "WHILE", "DO_TEST", "REPEAT"):
                value = reader.value()
                if reader.i != len(b.text):
                    raise ValueError("Unexpected text after O-word expression")
                if op == "REPEAT":
                    value = round(value)
                    if value > 0:
                        repeats[pc] = value
                if op == "DO_TEST":
                    if value:
                        nxt = b.target + 1
                elif not value or (op == "REPEAT" and value < 0):
                    nxt = b.target + 1
            elif op in ("BREAK", "CONTINUE"):
                loop = blocks[b.target]
                if op == "BREAK":
                    nxt = loop.target + 1
                else:
                    nxt = loop.target if loop.action == "DO" else b.target
            elif op in ("ELSE", "SUB"):
                nxt = b.target + 1
            elif op == "ENDWHILE":
                nxt = b.target
            elif op == "ENDREPEAT":
                repeats[b.target] -= 1
                if repeats[b.target]:
                    nxt = b.target + 1
            elif op == "CALL":
                if b.label not in subs or len(calls) >= 10:
                    raise Unsupported(f"Cannot resolve O{b.label} call or nesting exceeds 10")
                args = []
                while reader.i < len(b.text):
                    args.append(reader.value())
                if len(args) > 30:
                    raise ValueError("At most 30 subroutine arguments")
                calls.append((pc, params, repeats))
                repeats = {}
                params = {
                    k: v for k, v in params.items() if isinstance(k, int) or k.startswith("_")
                }
                params.update(enumerate(args, 1))
                nxt = subs[b.label] + 1
            elif op in ("ENDSUB", "RETURN"):
                if not calls:
                    raise ValueError("Return outside subroutine")
                caller, outer, repeats = calls.pop()
                outer.update(
                    {
                        k: v
                        for k, v in params.items()
                        if (k > 30 if isinstance(k, int) else k.startswith("_"))
                    }
                )
                params = outer
                nxt = caller + 1
            elif op in ("ENDIF", "DO"):
                pass
            elif op:
                raise Unsupported(f"O-word {op} is not simulated")
            else:
                codes, ms, values = b.literal or words(reader)
                if b.text.startswith("#<_X_SIGN>="):
                    sign_set = True
                if 66 in ms:
                    raise Unsupported(
                        "M66 needs a machine input. Offline preview cannot determine #5399"
                    )
                if any(m >= 98 or m in (72, 73) for m in ms):
                    raise Unsupported("Custom M-code or state restoration is not simulated")
                move = machine.block(codes, values, warn)
                if move:
                    mode, path = move
                    points += len(path)
                    result.moves.append(
                        Move(
                            line,
                            mode,
                            path,
                            tuple(blocks[i].line for i, _, _ in calls),
                            machine.modal[2],
                        )
                    )
                if 2 in ms or 30 in ms:
                    break
            pc = nxt
    except (ArithmeticError, ValueError, RecursionError) as exc:
        result.complete = False
        result.issues.append(Issue(line, str(exc), isinstance(exc, Unsupported)))
    result.issues = sorted(set(result.issues), key=lambda i: (i.line, i.column, i.message))
    return result


def simulate(
    source, variables=None, *, sign=1, budget=50000, diameter=DEFAULT_DIAMETER, fragment=False
):
    from .linuxcnc_preview import preview, runtime

    directory = runtime()
    if directory is not None:
        return preview(directory, source, variables or {}, sign, diameter, budget, fragment)
    return simulate_approximate(source, variables, sign=sign, budget=budget, diameter=diameter)
