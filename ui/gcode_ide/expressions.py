"""Numeric subset of RS274/NGC. Input is compacted, upper-case block text."""

import math
import operator
import re
from .linuxcnc_reference import ERROR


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
        "GE": lambda a, b: a >= b or abs(a - b) < 1e-6,
        "LT": operator.lt,
        "LE": lambda a, b: a <= b or abs(a - b) < 1e-6,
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
        if self.text.startswith(("#[", "##"), self.i):
            self.i += 1
            value = self.value()
            if abs(value - round(value)) > 1e-4 or not 1 <= round(value) <= 5602:
                raise ValueError(ERROR["PARAMETER_NUMBER_OUT_OF_RANGE"])
            return round(value)
        match = PARAM.match(self.text, self.i)
        if not match:
            raise Unsupported("Expected #number or #<name>")
        self.i = match.end()
        key = match[1]
        if key.isdigit():
            if not 1 <= int(key) <= 5602:
                raise ValueError(ERROR["PARAMETER_NUMBER_OUT_OF_RANGE"])
            return int(key)
        return key[1:-1]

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
                if isinstance(key, int) and 1 <= key < 5399:
                    return 0
                if isinstance(key, str):
                    raise ValueError(f"Named parameter #<{key.lower()}> not defined")
                raise Unsupported(f"No preview value for #{key}")
            return self.params[key]
        if self.take("EXISTS["):
            key = self.parameter()
            if not isinstance(key, str) or not self.take("]"):
                raise ValueError("EXISTS needs a named parameter")
            return float(key in self.params)
        if self.take("ATAN"):
            y = self.value()
            if not self.take("/") or not self.text.startswith("[", self.i):
                raise ValueError("Expected ATAN[y]/[x]")
            return math.degrees(math.atan2(y, self.value()))
        match = NUMBER.match(self.text, self.i)
        if match:
            self.i = match.end()
            return finite(float(match[0]))
        for name, func in FUNCTIONS.items():
            if self.take(name):
                if not self.text.startswith("[", self.i):
                    raise ValueError(f"Expected [argument] after {name}")
                arg = self.value()
                if name == "SQRT" and arg < 0:
                    raise ValueError(ERROR["NEGATIVE_ARGUMENT_TO_SQRT"])
                if name == "LN" and arg <= 0:
                    raise ValueError(ERROR["ZERO_OR_NEGATIVE_ARGUMENT_TO_LN"])
                if name in ("ACOS", "ASIN") and abs(arg) > 1:
                    raise ValueError(ERROR[f"ARGUMENT_TO_{name}_OUT_OF_RANGE"])
                return finite(func(arg))
        raise ValueError(
            "No characters found in reading real value"
            if self.i == len(self.text)
            else ERROR["BAD_NUMBER_FORMAT"]
        )

    def expression(self, level):
        if level == len(OPS):
            return self.value()
        left = self.expression(level + 1)
        while True:
            for token, op in OPS[level].items():
                if self.take(token):
                    right = self.expression(level + 1)
                    if token == "/" and right == 0:
                        raise ValueError(ERROR["ATTEMPT_TO_DIVIDE_BY_ZERO"])
                    left = finite(op(left, right))
                    break
            else:
                return left
