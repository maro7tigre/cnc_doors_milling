"""Bounded offline preview of LinuxCNC blocks and Door Wizard templates."""

from dataclasses import dataclass, field
import re

from .expressions import Reader, Unsupported
from . import machine_config
from .motion import Machine, Move
from .timing import timed
from .linuxcnc_reference import ERROR, G_GROUP, M_GROUP, WORD_RULES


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
    end: int = -1
    last: int = -1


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
            error(
                ERROR[
                    (
                        "NESTED_COMMENT_FOUND"
                        if raw.count("(") > raw.count(")") and ")" in raw
                        else "UNCLOSED_COMMENT_FOUND"
                    )
                ]
            )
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
            error("Unclosed expression" if depth > 0 else "Unmatched expression bracket")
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
        elif b.action in CLOSERS or b.action in ("ELSE", "ELSEIF"):
            expected = CLOSERS.get(b.action, "IF")
            if not stack:
                error(f"Unexpected {b.action}")
                continue
            top = blocks[stack[-1]]
            if top.label != b.label or top.action != expected:
                error(f"Expected closing word for O{top.label} {top.action}")
                continue
            if b.action in ("ELSE", "ELSEIF"):
                branch = blocks[top.last] if top.target != -1 else top
                if branch.action == "ELSE":
                    error("Duplicate ELSE")
                branch.target = index
                if top.target == -1:
                    top.target = index
                top.last = index
            else:
                b.target = stack.pop()
                if top.target >= 0:
                    branch = top.target
                    blocks[top.last].target = index
                    while branch != index:
                        blocks[branch].end = index
                        branch = blocks[branch].target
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
        if letter not in "GMXYZABCUVWIJKRFSTPQDLHE$@^":
            raise ValueError(f"Unexpected character {letter!r}")
        reader.i += 1
        value = reader.value()
        if letter in "GM":
            groups, seen = (G_GROUP, codes) if letter == "G" else (M_GROUP, ms)
            if value < 0:
                raise ValueError(ERROR[f"NEGATIVE_{letter}_CODE_USED"])
            if letter == "M" and value == 98:
                raise Unsupported("M98 requires native subroutine handling")
            if value not in groups:
                if letter == "G":
                    raise ValueError(
                        ERROR["G_CODE_OUT_OF_RANGE" if value >= 100 else "UNKNOWN_G_CODE_USED"]
                    )
                raise ValueError(
                    ERROR["M_CODE_GREATER_THAN_199" if value > 199 else "UNKNOWN_M_CODE_USED"]
                    % value
                )
            group = groups[value]
            if group in seen:
                raise ValueError(ERROR[f"TWO_{letter}_CODES_USED_FROM_SAME_MODAL_GROUP"])
            seen[group] = value
        elif letter in values:
            raise ValueError(
                ERROR.get(f"MULTIPLE_{letter}_WORDS_ON_ONE_LINE", f"Duplicate {letter} word")
            )
        else:
            values[letter] = value
    reader.params.update(assignments)
    return codes, tuple(ms.values()), values


DEFAULT_DIAMETER = 15.0


def simulate_approximate(
    source, variables=None, *, sign=1, budget=50000, diameter=DEFAULT_DIAMETER, fragment=True
):
    result = Program()
    machine = Machine(diameter, machine_config.current.tolerance)
    params = {5410: diameter, 5400: 1}
    if fragment:
        params["_X_SIGN"] = sign
    calls, repeats = [], {}
    saved = {}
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
            params.update(
                _SELECTED_TOOL=machine.tool,
                _CURRENT_TOOL=params[5400],
                _METRIC=int(machine.unit == 1),
                _IMPERIAL=int(machine.unit != 1),
                _ABSOLUTE=int(machine.modal[3] == 90),
                _INCREMENTAL=int(machine.modal[3] == 91),
                _PLANE=machine.modal[2] * 10,
                _LINE=line,
                _FEED=machine.feed,
            )
            params[5220] = machine.origin_index + 1
            for i, v in enumerate(machine.local):
                params[5211 + i] = v
            for index, origin in enumerate(machine.work):
                for i, v in enumerate(origin):
                    params[5221 + 20 * index + i] = v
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
                    if op == "IF":
                        branch = blocks[b.target]
                        while branch.action == "ELSEIF":
                            cond = Reader(branch.text, params)
                            line = branch.line
                            if cond.value():
                                break
                            nxt = branch.target + 1
                            branch = blocks[branch.target]
            elif op in ("BREAK", "CONTINUE"):
                loop = blocks[b.target]
                if op == "BREAK":
                    nxt = loop.target + 1
                else:
                    nxt = loop.target if loop.action == "DO" else b.target
            elif op in ("ELSE", "ELSEIF"):
                nxt = b.end + 1
            elif op == "SUB":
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
                state = saved.pop(len(calls), None)
                if state and state[0]:
                    machine.modal, machine.feed, machine.unit = state[1:]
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
                if len(ms) > 4:
                    raise ValueError(ERROR["TOO_MANY_M_CODES_ON_LINE"])
                motion = codes.get(1, machine.modal[1])
                for letter, (gs, allowed_ms, message) in WORD_RULES.items():
                    if letter not in values or letter == "$" and "S" in values:
                        continue
                    if not set(gs).intersection((*codes.values(), motion)) and not set(
                        ms
                    ).intersection(allowed_ms):
                        raise ValueError(message)
                if 66 in ms:
                    if "E" in values and "P" in values:
                        raise ValueError(ERROR["BOTH_DIGITAL_AND_ANALOG_INPUT_SELECTED"])
                    if max(values.get("E", -1), values.get("P", -1)) < 0:
                        raise ValueError(ERROR["INVALID_OR_MISSING_P_AND_E_WORDS_FOR_WAIT_INPUT"])
                    if values.get("L", 0):
                        if "E" in values:
                            raise ValueError(ERROR["ANALOG_INPUT_WITH_WAIT_NOT_IMMEDIATE"])
                        if values.get("Q", 0) <= 0:
                            raise ValueError(ERROR["ZERO_TIMEOUT_WITH_WAIT_NOT_IMMEDIATE"])
                    params[5399] = 0
                    warn("M66 uses simulated input. #5399 may differ on the machine.")
                if 3 in ms or 4 in ms:
                    machine.spindle = True
                if 5 in ms:
                    machine.spindle = False
                if 6 in ms:
                    # AXIS re-reads the external position on M6. Only its
                    # straight callbacks update the external XYZ registers.
                    machine.position = machine.last_straight
                    tool = values.get("T", machine.tool)
                    if tool < 0:
                        raise ValueError("M6: no tool prepared")
                    params[5400] = tool
                if "T" in values and values["T"] >= 100:
                    raise ValueError(f"Requested tool {values['T']:g} not found in the tool table")
                if any(m >= 98 for m in ms):
                    raise Unsupported("Custom M-code or program control requires LinuxCNC")
                if 70 in ms or 73 in ms:
                    saved[len(calls)] = (73 in ms, machine.modal.copy(), machine.feed, machine.unit)
                if 71 in ms:
                    saved.pop(len(calls), None)
                if 72 in ms:
                    if len(calls) not in saved:
                        raise ValueError("No saved modal state")
                    _, modal, machine.feed, machine.unit = saved[len(calls)]
                    machine.modal = modal.copy()
                if codes.get(13) == 64:
                    machine.tolerance = values.get("P", 0) * machine.unit
                elif 13 in codes:
                    machine.tolerance = -1
                machine.speed = values.get("S", machine.speed)
                moved = machine.block(codes, values, warn) or ()
                if codes.get(0) == 4:
                    machine.rest = (machine.rest or 0) + values["P"]
                elif 6 in ms:
                    machine.rest = machine.rest or 0
                for mode, path in moved:
                    if machine.trim:
                        machine.trim_previous(result.moves)
                    if mode in (0, 1):
                        machine.last_straight = path[-1]
                    points += len(path)
                    result.moves.append(
                        Move(
                            line,
                            mode,
                            path,
                            tuple(blocks[i].line for i, _, _ in calls),
                            machine.modal[2],
                            **machine.pace(mode, path),
                        )
                    )
                if 2 in ms or 30 in ms:
                    break
            pc = nxt
        else:
            if not fragment and not source.lstrip().startswith("%"):
                raise ValueError("File ended with no percent sign (%) or program end (M2)")
    except (ArithmeticError, ValueError, RecursionError) as exc:
        result.complete = False
        result.issues.append(Issue(line, str(exc), isinstance(exc, Unsupported)))
    result.issues = sorted(set(result.issues), key=lambda i: (i.line, i.column, i.message))
    return result


def simulate(
    source, variables=None, *, sign=1, budget=50000, diameter=DEFAULT_DIAMETER, fragment=False
):
    from .linuxcnc_preview import preview, runtime

    backend = runtime()
    if backend is not None:
        program = preview(backend, source, variables or {}, sign, diameter, budget, fragment)
    else:
        program = simulate_approximate(
            source, variables, sign=sign, budget=budget, diameter=diameter, fragment=fragment
        )
    program.moves = timed(program.moves, machine_config.current)
    return program
