"""Numeric subset of RS274/NGC. Input is compacted, upper-case block text."""

import math
import operator
import re


class Unsupported(ValueError):
    """Cannot determine the path without more context."""


OPS = [
    {
        "AND": lambda a, b: bool(a) and bool(b),
        "OR": lambda a, b: bool(a) or bool(b),
        "XOR": lambda a, b: bool(a) != bool(b),
    },
    {
        "EQ": lambda a, b: abs(a - b) < 1e-6,
        "NE": lambda a, b: abs(a - b) >= 1e-6,
        "GT": operator.gt,
        "GE": operator.ge,
        "LT": operator.lt,
        "LE": operator.le,
    },
    {"+": operator.add, "-": operator.sub},
    {"*": operator.mul, "/": operator.truediv, "MOD": lambda a, b: a % abs(b)},
    {"**": math.pow},
]
FUNCTIONS = {
    "FIX": math.floor,
    "FUP": math.ceil,
    "ABS": abs,
    "SQRT": math.sqrt,
    "ROUND": lambda x: math.copysign(math.floor(abs(x) + 0.5), x),
    "SIN": lambda x: math.sin(math.radians(x)),
    "COS": lambda x: math.cos(math.radians(x)),
    "TAN": lambda x: math.tan(math.radians(x)),
    "EXP": math.exp,
    "LN": math.log,
    "ASIN": lambda x: math.degrees(math.asin(x)),
    "ACOS": lambda x: math.degrees(math.acos(x)),
}
NUMBER = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)")
PARAM = re.compile(r"#(\d+|<[^<>]+>)")


def finite(value):
    if not math.isfinite(value) or abs(value) > 1e12:
        raise ValueError("Value outside preview range")
    return float(value)


class Reader:
    def __init__(self, text, params):
        self.text = text
        self.params = params
        self.i = 0

    def take(self, token):
        if self.text.startswith(token, self.i):
            self.i += len(token)
            return True
        return False

    def parameter(self):
        match = PARAM.match(self.text, self.i)
        if not match:
            raise Unsupported("Expected #number or #<name>")
        self.i = match.end()
        key = match[1]
        return int(key) if key.isdigit() else key[1:-1]

    def value(self):
        if self.take("-"):
            return -self.value()
        if self.take("+"):
            return self.value()
        if self.take("["):
            result = self.expression(0)
            if not self.take("]"):
                raise ValueError("Expected ']' or an operator")
            return result
        if self.text.startswith("#", self.i):
            key = self.parameter()
            if key not in self.params:
                raise Unsupported(f"No preview value for #{key}")
            return self.params[key]
        match = NUMBER.match(self.text, self.i)
        if match:
            self.i = match.end()
            return finite(float(match[0]))
        for name, func in FUNCTIONS.items():
            if self.take(name):
                if not self.text.startswith("[", self.i):
                    raise ValueError(f"Expected [argument] after {name}")
                return finite(func(self.value()))
        raise ValueError("Expected a number, parameter or [expression]")

    def expression(self, level):
        if level == len(OPS):
            return self.value()
        left = self.expression(level + 1)
        while True:
            for token, op in OPS[level].items():
                if self.take(token):
                    left = finite(op(left, self.expression(level + 1)))
                    break
            else:
                return left
