"""G-code templates in the shape the door programs expect.

The program works from the point where the door template leaves the tool, 20 mm off the surface,
and comes back to it. Sizes are parameters, so one type serves every profile size, and the
interpreter does the arithmetic. Left doors mirror X through `#<_x_sign>`.
"""

import hashlib
import unicodedata

from .design import THROUGH

APPROACH = 20  # the door templates stop this far from the surface
NEAR = 2  # rapids end this far from the surface
O_WORDS = {"hinge": 1000, "lock": 2000, "barrel": 3000}
LABELS = {"feed": "cut feed", "plunge": "plunge feed", "step": "depth per pass", "tool": "tool diameter"}


def fingerprint(source):
    return hashlib.sha256("\n".join(source.split()).encode()).hexdigest()


def number(value):
    return f"{value:.4f}".rstrip("0").rstrip(".") if value else "0"


def comment(text):
    """Text that every G-code reader accepts, so accents go."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def generate(design):
    """The template of a design without errors."""
    if design.errors():
        raise ValueError(design.errors()[0][1])
    edge = design.kind != "barrel"
    into = -1 if design.kind in ("lock", "barrel") else 1
    # Side axis, depth axis. Mirroring both plane axes for left doors turns the path by half
    # a circle, so it keeps its direction and the cutter climbs on both hands.
    q, d = ("Z", "Y") if edge else ("Y", "Z")
    out = [
        "(--- made with the G-code generator, edit the drawing there ---)",
        "(--- sizes ---)",
    ]

    def variable(parameter, label, owner, key):
        value, name = number(getattr(owner, key)), owner.names.get(key)
        # The profile editor shows the comment next to the variable.
        out.append(f"#<{parameter}> = {f'{{{name}:{value}}}' if name else value} ({comment(label)})")

    positions = {}
    for n, cut in enumerate(design.cuts, 1):
        name = cut.name
        if cut.shape == "hole":
            variable(f"l{n}", f"{name} diameter", cut, "length")
        else:
            variable(f"l{n}", f"{name} length", cut, "length")
            variable(f"w{n}", f"{name} width", cut, "width")
        if cut.shape == "pocket":
            variable(f"r{n}", f"{name} corner radius", cut, "radius")
        if cut.through:
            out.append(f"#<d{n}> = [{{$door_depth}} + {number(THROUGH)}]")
        else:
            variable(f"d{n}", f"{name} depth", cut, "depth")
        shift = []
        for key in ("along", "across"):
            used = getattr(cut, key) or key in cut.names
            if used:
                variable(f"{key}{n}", f"{name} {key}", cut, key)
            shift.append(f" + #<{key}{n}>" if used else "")
        w = f"#<l{n}>" if cut.shape == "hole" else f"#<w{n}>"
        host = design.cut(cut.inside) if cut.inside else None
        if host:
            a, b = positions[host.name]
        else:
            a = f"#<l{n}>/2" if cut.from_top else "0"
            b = f"{w}/2" if cut.from_edge else "0"
        positions[name] = (a + shift[0], b + shift[1])

    out.append("(--- machining ---)")
    for key, label in LABELS.items():
        variable(key, label, design, key)
    out += [
        "#<rt> = [#<tool>/2]",
        "#<over> = [#<tool>*0.45]",
        "(--- start point left by the door program ---)",
        f"G90 G91.1 G{18 if edge else 17} G40",
        "#<s> = #<_x_sign>",
        "#<x0> = #<_x>",
        "#<y0> = #<_y>",
        "#<z0> = #<_z>",
        f"#<top> = [#<{d.lower()}0> {'+' if into > 0 else '-'} {APPROACH}]",
        "(an error here means the depth per pass is not more than 0)",
        "#<ok> = SQRT[#<step> - 0.01]",
    ]

    def deep(expression):
        return f"{d}[#<top> {'+' if into > 0 else '-'} {expression}]"

    clear = f"{d}[#<top> {'-' if into > 0 else '+'} {NEAR}]"
    away = f"{d}#<{d.lower()}0>"
    # Counterclockwise as seen from the tool is climb milling with a clockwise spindle.
    flip = "-" if design.kind == "lock" else ""
    turn = {"hinge": "G2", "lock": "G3", "barrel": "G3"}[design.kind]
    corner = {"X": "I", "Y": "J", "Z": "K"}[q]

    def at(a, b):
        return f"X[#<cx> + #<s>*[{a}]] {q}[#<cq> {'-' if flip else '+'} #<s>*[{b}]]"

    for n, cut in enumerate(design.cuts, 1):
        o = O_WORDS[design.kind] + n * 10
        a, b = positions[cut.name]
        w = f"#<l{n}>" if cut.shape == "hole" else f"#<w{n}>"
        down = "-" if edge else "+"
        out += [
            "",
            f"(--- {n}. {comment(cut.name)}, {cut.shape} ---)",
            f"#<l> = #<l{n}>",
            f"#<w> = {w}",
            f"#<cx> = [#<x0> + #<s>*[{a}]]",
            f"#<cq> = [#<{q.lower()}0> {down} [{b}]]",
            "#<m> = [#<w>/2]",
        ]
        if cut.shape == "pocket":
            out += [f"o{o} if [#<l> LT #<w>]", "  #<m> = [#<l>/2]", f"o{o} endif"]
            out += [f"#<rc> = #<r{n}>", f"o{o + 9} if [#<rc> GT #<m>]", "  #<rc> = #<m>", f"o{o + 9} endif"]
        elif cut.shape == "slot":
            out += ["(an error here means the slot is wider than it is long)", "#<ok> = SQRT[#<l> - #<w> + 0.001]"]
        out += [
            "(an error here means the tool is too big for this cut)",
            "#<ok> = SQRT[#<m> - #<rt> + 0.001]",
            "#<la> = [#<l>/2 - #<m>]",
            "#<lb> = [#<w>/2 - #<m>]",
            "#<n> = FIX[[#<m> - #<rt> - 0.05] / #<over>]",
        ]
        if cut.drill:
            out += [
                "(drill along the middle first)",
                "#<holes> = FUP[2*[#<la> + #<lb>] / [#<tool>*0.9]]",
                "#<i> = 0",
                f"o{o + 1} while [#<i> LE #<holes>]",
                "  #<t> = 0",
                f"  o{o + 2} if [#<holes> GT 0]",
                "    #<t> = [2*#<i>/#<holes> - 1]",
                f"  o{o + 2} endif",
                f"  G0 {at('#<t>*#<la>', '#<t>*#<lb>')}",
                f"  G0 {clear}",
                "  #<z> = 0",
                f"  o{o + 3} while [#<z> LT #<d{n}> - 0.001]",
                "    #<z> = [#<z> + #<tool>]",
                f"    o{o + 4} if [#<z> GT #<d{n}>]",
                f"      #<z> = #<d{n}>",
                f"    o{o + 4} endif",
                f"    G1 {deep('#<z>')} F#<plunge>",
                f"    G0 {clear}",
                f"  o{o + 3} endwhile",
                "  #<i> = [#<i> + 1]",
                f"o{o + 1} endwhile",
            ]
        radius = "#<rc>" if cut.shape == "pocket" else "#<m>"
        out += [
            f"G0 {at('-#<la>', '-#<lb>')}",
            f"G0 {clear}",
            "#<z> = 0",
            f"G1 {deep('0')} F#<plunge>",
            f"o{o + 5} while [#<z> LT #<d{n}> - 0.001]",
            "  #<z> = [#<z> + #<step>]",
            f"  o{o + 6} if [#<z> GT #<d{n}>]",
            f"    #<z> = #<d{n}>",
            f"  o{o + 6} endif",
            f"  G1 {at('-#<la>', '-#<lb>')} F#<feed>",
            f"  G1 {at('#<la>', '#<lb>')} {deep('#<z>')} F#<plunge>",
            f"  G1 {at('-#<la>', '-#<lb>')} F#<feed>",
            "  #<k> = #<n>",
            f"  o{o + 7} while [#<k> GE 0]",
            "    #<in> = [#<rt> + #<k>*#<over>]",
            "    #<a> = [#<l>/2 - #<in>]",
            "    #<b> = [#<w>/2 - #<in>]",
            f"    #<r> = [{radius} - #<in>]",
            f"    o{o + 8} if [#<r> LT 0.05]",
            "      #<r> = 0.05",
            f"    o{o + 8} endif",
            f"    G1 {at('0', '-#<b>')}",
            f"    G1 {at('#<a> - #<r>', '-#<b>')}",
            f"    {turn} {at('#<a>', '#<r> - #<b>')} I0 {corner}[{flip}#<s>*#<r>]",
            f"    G1 {at('#<a>', '#<b> - #<r>')}",
            f"    {turn} {at('#<a> - #<r>', '#<b>')} I[-#<s>*#<r>] {corner}0",
            f"    G1 {at('#<r> - #<a>', '#<b>')}",
            f"    {turn} {at('-#<a>', '#<b> - #<r>')} I0 {corner}[{'' if flip else '-'}#<s>*#<r>]",
            f"    G1 {at('-#<a>', '#<r> - #<b>')}",
            f"    {turn} {at('#<r> - #<a>', '-#<b>')} I[#<s>*#<r>] {corner}0",
            f"    G1 {at('0', '-#<b>')}",
            "    #<k> = [#<k> - 1]",
            f"  o{o + 7} endwhile",
            f"o{o + 5} endwhile",
            f"G0 {away}",
        ]
    out += ["", "(--- back to the start point ---)", f"G0 X#<x0> {q}#<{q.lower()}0>", "G90 G17", ""]
    return "\n".join(out)
