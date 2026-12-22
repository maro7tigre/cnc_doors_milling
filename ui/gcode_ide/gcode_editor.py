"""
G-Code Editor

LinuxCNC-aware G-code editor with syntax highlighting, line numbers,
error indication, and Python template variable support ({var:default}, {$var}).
"""

from PySide6.QtWidgets import (QPlainTextEdit, QWidget, QApplication, QFileDialog, QMessageBox, QTextEdit, QToolTip, QToolButton, QHBoxLayout, QMenu, QSizePolicy)
from PySide6.QtGui import QShortcut, QKeySequence, QColor, QFont, QSyntaxHighlighter, QTextCursor, QPainter, QPalette, QTextCharFormat, QTextFormat
from PySide6.QtCore import QSize, Qt, Signal, QTimer, QObject, QRunnable, QThreadPool
import re
from . import machine_config
from .program import Program, simulate
from .simulator import Simulator


# ── LinuxCNC G-code reference tables ──────────────────────────────────────────

# Motion group
_G_RAPID       = {'0'}
_G_LINEAR      = {'1'}
_G_ARC         = {'2', '3'}

# Threading / probing / splines
_G_SPECIAL     = {'5', '5.1', '5.2', '5.3',
                  '33', '33.1',
                  '38.2', '38.3', '38.4', '38.5',
                  '73', '76'}

# Canned cycles (drilling / boring / tapping)
_G_CANNED      = {'80', '81', '82', '83', '84', '85',
                  '86', '87', '88', '89', '74'}

# Tool compensation / length offsets
_G_TOOL_COMP   = {'40', '41', '41.1', '42', '42.1',
                  '43', '43.1', '43.2', '49', '70', '71',
                  '71.1', '71.2', '72', '72.1', '72.2'}

# Coordinate systems and offsets
_G_COORD       = {'10', '52', '53', '54', '55', '56', '57', '58', '59',
                  '59.1', '59.2', '59.3',
                  '28', '28.1', '30', '30.1',
                  '92', '92.1', '92.2', '92.3'}

# Modal: plane, units, distance mode, feed mode, spindle mode, path mode, dwell
_G_MODAL       = {'17', '17.1', '18', '18.1', '19', '19.1',
                  '20', '21',
                  '61', '61.1', '64',
                  '7', '8',
                  '90', '90.1', '91', '91.1',
                  '93', '94', '95', '96', '97', '98', '99',
                  '4'}

# M-code groups
_M_STOP        = {'0', '1', '2', '30', '60'}
_M_SPINDLE     = {'3', '4', '5', '19'}
_M_COOLANT     = {'7', '8', '9'}
_M_TOOL        = {'6', '61'}
_M_IO          = {'62', '63', '64', '65', '66', '67', '68'}
_M_OVERRIDE    = {'48', '49', '50', '51', '52', '53'}
_M_SAVE        = {'70', '71', '72', '73'}
_M_SUBPROGRAM  = {'98', '99'}
_M_USER        = {'100', '101', '102', '110'}

# O-word keywords (flow control and subroutines)
_O_KEYWORDS    = {'sub', 'endsub', 'call', 'return',
                  'if', 'else', 'elseif', 'endif',
                  'while', 'endwhile', 'do', 'break', 'continue',
                  'repeat', 'endrepeat'}

# LinuxCNC math functions (valid inside [...] expressions)
_FUNCTIONS     = {'abs', 'acos', 'asin', 'atan', 'cos', 'exp',
                  'fix', 'fup', 'ln', 'round', 'sin', 'sqrt', 'tan',
                  'exists'}

# LinuxCNC expression operators (keyword form, case-insensitive)
_OPERATORS     = {'mod', 'and', 'or', 'xor', 'not',
                  'eq', 'ne', 'lt', 'le', 'gt', 'ge'}

# Pre-compiled — whole-word, case-insensitive
_FUNC_RE = re.compile(r'\b(' + '|'.join(_FUNCTIONS) + r')\b', re.IGNORECASE)
_OP_RE   = re.compile(r'\b(' + '|'.join(_OPERATORS) + r')\b', re.IGNORECASE)


class GCodeSyntaxHighlighter(QSyntaxHighlighter):
    """LinuxCNC G-code syntax highlighter with Python template variable validation."""

    def __init__(self, document, dollar_variables_info=None):
        super().__init__(document)
        self.dollar_variables_info = dollar_variables_info or {}



        def _fmt(color, bg=None):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bg:
                f.setBackground(QColor(bg))
            return f

        # Base format applied to every line so unrecognised chars share the font
        self.base_format = _fmt('#bec3c9')

        # Template variables  {var_name:default}  and  {$variable}
        self.variable_format       = _fmt('#ff8c00')              # orange
        self.valid_dollar_format   = _fmt('#23c87b')              # green – valid $var
        self.invalid_dollar_format = _fmt('#ff4a7c', '#2d1f1f')   # red + dark-red bg

        # Motion G-codes
        self.g_rapid_format   = _fmt('#f5aa73')   # red-orange  – G0
        self.g_linear_format  = _fmt('#64d8bf')   # dark green  – G1
        self.g_arc_format     = _fmt('#00b4c8')   # cyan        – G2 / G3

        # Other G-code categories
        self.g_special_format  = _fmt('#bb9af7')  # lavender    – threading, probing, splines
        self.g_canned_format   = _fmt('#e0af68')  # amber       – canned cycles
        self.g_tool_format     = _fmt('#9ece6a')  # lime        – tool comp / length
        self.g_coord_format    = _fmt('#7dcfff')  # sky blue    – coord systems
        self.g_modal_format    = _fmt('#a0ce89')  # mid green   – modal words
        self.g_unknown_format  = _fmt('#bec3c9')  # default     – unrecognised G

        # M-code categories
        self.m_stop_format     = _fmt('#f7768e')  # red         – stop / end
        self.m_spindle_format  = _fmt('#ff9e64')  # orange      – spindle
        self.m_coolant_format  = _fmt('#2ac3de')  # teal        – coolant
        self.m_tool_format     = _fmt('#9ece6a')  # lime        – tool change
        self.m_io_format       = _fmt('#bb9af7')  # lavender    – I/O
        self.m_override_format = _fmt('#7dcfff')  # sky blue    – overrides
        self.m_save_format     = _fmt('#c0caf5')  # light blue  – save/restore modal
        self.m_sub_format      = _fmt('#e0af68')  # amber       – M98/M99
        self.m_user_format     = _fmt('#a9b1d6')  # muted blue  – user M-codes
        self.m_unknown_format  = _fmt('#bec3c9')

        # Axis words
        self.x_format = _fmt('#c8b723')  # yellow
        self.y_format = _fmt('#009ccb')  # blue
        self.z_format = _fmt('#ff4a7c')  # pink
        self.a_format = _fmt('#f5a623')  # amber  – rotary A
        self.b_format = _fmt('#e8834a')  # coral  – rotary B
        self.c_format = _fmt('#d4694f')  # brick  – rotary C
        self.u_format = _fmt('#5bc8af')  # mint   – secondary U
        self.v_format = _fmt('#4db8c8')  # teal   – secondary V
        self.w_format = _fmt('#3aa8b8')  # steel  – secondary W

        # Feed / speed / tool / misc words
        self.f_format = _fmt('#e66c00')  # orange  – F feed
        self.s_format = _fmt('#e66c00')  # orange  – S spindle speed
        self.t_format = _fmt('#bb9af7')  # lavender – T tool number
        self.d_format = _fmt('#9ece6a')  # lime    – D tool radius offset
        self.h_format = _fmt('#7dcfff')  # sky     – H tool length offset
        self.p_format = _fmt('#a9b1d6')  # muted   – P parameter
        self.q_format = _fmt('#a9b1d6')  # muted   – Q parameter
        self.k_format = _fmt('#059669')  # emerald – K arc offset
        self.i_format = _fmt('#ff9696')  # red     – I arc offset
        self.j_format = _fmt('#059669')  # emerald – J arc offset
        self.r_format = _fmt('#d2a1ff')  # purple  – R radius
        self.l_format = _fmt('#BB86FC')  # violet  – L repeat count
        self.n_format = _fmt('#8A817C')  # gray    – N line number
        self.e_format = _fmt('#a9b1d6')  # muted   – E thread pitch

        # LinuxCNC-specific
        self.hash_param_format = _fmt("#b975d4")  # light blue – #5 / #<name>
        self.o_word_format     = _fmt('#ff9e64')  # orange     – o100 sub/call/if…

        # Expression syntax
        self.func_format = _fmt('#56b6c2')  # cyan-teal – ABS, SIN, SQRT, EXISTS …
        self.op_format   = _fmt("#e6c11d")  # purple    – AND, OR, MOD, EQ, LT …

        # Comments and delimiters
        self.comment_format = _fmt('#929bb0')   # dim gray – (…) and ;
        self.percent_format = _fmt('#929bb0')   # dim gray – % program delimiter

    # ── Public API ────────────────────────────────────────────────────────────

    def update_dollar_variables(self, dollar_variables_info):
        """Refresh the set of known $variables and re-highlight."""
        self.dollar_variables_info = dollar_variables_info
        self.rehighlight()

    # ── Core highlighting ─────────────────────────────────────────────────────

    def highlightBlock(self, text):
        """Parse and highlight one line of LinuxCNC G-code."""
        length = len(text)

        # Stamp the base format across the whole line first so every character –
        # including unrecognised ones – shares the same font size.
        self.setFormat(0, length, self.base_format)

        i = 0
        while i < length:
            ch = text[i]

            # ── Whitespace ────────────────────────────────────────────────
            if ch.isspace():
                i += 1
                continue

            # ── Percent delimiter (program start/end) ─────────────────────
            if ch == '%':
                self.setFormat(i, 1, self.percent_format)
                i += 1
                continue

            # ── Parenthesis comment  ( … ) ────────────────────────────────
            if ch == '(':
                end = text.find(')', i)
                span = (end - i + 1) if end != -1 else (length - i)
                self.setFormat(i, span, self.comment_format)
                i += span
                continue

            # ── Semicolon comment  ; … ────────────────────────────────────
            if ch == ';':
                self.setFormat(i, length - i, self.comment_format)
                break

            # ── Python template variables  { … } ─────────────────────────
            if ch == '{':
                start = i
                i += 1
                var_content = ''
                while i < length and text[i] != '}':
                    var_content += text[i]
                    i += 1
                if i < length:
                    i += 1  # consume '}'
                var_name = var_content.split(':')[0].strip()
                if var_name.startswith('$'):
                    dollar_key = var_name[1:]
                    if dollar_key in self.dollar_variables_info:
                        self.setFormat(start, i - start, self.valid_dollar_format)
                    else:
                        self.setFormat(start, i - start, self.invalid_dollar_format)
                else:
                    self.setFormat(start, i - start, self.variable_format)
                continue

            # ── LinuxCNC named parameters  #5  #<name>  #[expr] ──────────
            if ch == '#':
                start = i
                i += 1
                if i < length and text[i] == '<':
                    i += 1
                    while i < length and text[i] != '>':
                        i += 1
                    if i < length:
                        i += 1
                elif i < length and text[i] == '[':
                    depth = 0
                    while i < length:
                        if text[i] == '[':
                            depth += 1
                        elif text[i] == ']':
                            depth -= 1
                            if depth == 0:
                                i += 1
                                break
                        i += 1
                else:
                    while i < length and text[i].isdigit():
                        i += 1
                self.setFormat(start, i - start, self.hash_param_format)
                continue

            # ── O-words  o100 sub  /  o<n> call ──────────────────────────
            if ch in 'oO':
                start = i
                i += 1
                if i < length and text[i] == '<':
                    while i < length and text[i] != '>':
                        i += 1
                    if i < length:
                        i += 1
                else:
                    while i < length and text[i].isdigit():
                        i += 1
                # Skip whitespace then read keyword
                while i < length and text[i].isspace():
                    i += 1
                kw_start = i
                while i < length and text[i].isalpha():
                    i += 1
                keyword = text[kw_start:i].lower()
                if keyword in _O_KEYWORDS:
                    self.setFormat(start, i - start, self.o_word_format)
                else:
                    # Unknown o-word – highlight only the o+number part
                    self.setFormat(start, kw_start - start, self.o_word_format)
                    i = kw_start  # re-parse the non-keyword text
                continue

            # ── Letter words ──────────────────────────────────────────────
            if ch.isalpha():
                letter_start = i
                letter = ch.upper()
                i += 1

                # Skip whitespace between letter and value
                while i < length and text[i].isspace():
                    i += 1

                # L only takes plain integers (L1, L24)
                if letter == 'L':
                    value_start = i
                    while i < length and text[i].isdigit():
                        i += 1
                    if i > value_start:
                        self.setFormat(letter_start, i - letter_start, self.l_format)
                    continue

                # All other words: collect a complex value expression
                value_start = i
                i = self._consume_value(text, i)
                total = i - letter_start

                if total > 1:
                    fmt = self._word_format(letter, text[value_start:i].strip())
                    if fmt:
                        self.setFormat(letter_start, total, fmt)
                continue

            # ── Skip anything else ────────────────────────────────────────
            i += 1

        # ── Functions and operators inside [...] expressions ──────────────
        # Second pass so these always win over base_format. Comment ranges
        # are re-derived here to avoid coloring inside ( ) or ; text.
        self._highlight_expr_keywords(text)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _highlight_expr_keywords(self, text):
        """Highlight function names and keyword operators, skipping comments."""
        comment_ranges = []
        i = 0
        length = len(text)
        while i < length:
            if text[i] == '(':
                end = text.find(')', i)
                stop = end + 1 if end != -1 else length
                comment_ranges.append((i, stop))
                i = stop
            elif text[i] == ';':
                comment_ranges.append((i, length))
                break
            else:
                i += 1

        def in_comment(start, end):
            return any(cs <= start and end <= ce for cs, ce in comment_ranges)

        # Parameters and templates retain their own colors inside axis values.
        for m in re.finditer(r'#(?:<[^>]+>|[0-9]+)|\{([^{}]+)\}|\$[0-9]+|[\[\]]', text):
            if in_comment(m.start(),m.end()):
                continue
            fmt = self.hash_param_format
            if m[1]:
                fmt = self.variable_format
                if m[1].startswith('$'):
                    fmt = (self.valid_dollar_format if m[1][1:] in self.dollar_variables_info
                           else self.invalid_dollar_format)
            elif m[0] in '[]':
                fmt = self.op_format
            self.setFormat(m.start(),len(m[0]),fmt)

        for m in _FUNC_RE.finditer(text):
            if not in_comment(m.start(), m.end()):
                self.setFormat(m.start(), m.end() - m.start(), self.func_format)

        for m in _OP_RE.finditer(text):
            if not in_comment(m.start(), m.end()):
                self.setFormat(m.start(), m.end() - m.start(), self.op_format)

    def _consume_value(self, text, i):
        """Advance i past a word's value: number, expression, or parameter ref."""
        length = len(text)
        while i < length:
            c = text[i]
            if c.isdigit() or c in '+-*/.':
                i += 1
            elif c == '[':
                # LinuxCNC expression block [...]
                depth = 0
                while i < length:
                    if text[i] == '[':
                        depth += 1
                    elif text[i] == ']':
                        depth -= 1
                        if depth == 0:
                            i += 1
                            break
                    i += 1
            elif c == '{':
                # Embedded template variable
                close = self._find_closing_brace(text, i)
                i = (close + 1) if close != -1 else (i + 1)
            elif c == '#':
                # Embedded parameter reference
                i += 1
                if i < length and text[i] == '<':
                    while i < length and text[i] != '>':
                        i += 1
                    if i < length:
                        i += 1
                else:
                    while i < length and text[i].isdigit():
                        i += 1
            else:
                break
        return i

    def _word_format(self, letter, value_str):
        """Return the QTextCharFormat for a given word letter and its value."""
        if letter == 'G':
            return self._g_format(value_str)
        if letter == 'M':
            return self._m_format(value_str)
        return {
            'X': self.x_format, 'Y': self.y_format, 'Z': self.z_format,
            'A': self.a_format, 'B': self.b_format, 'C': self.c_format,
            'U': self.u_format, 'V': self.v_format, 'W': self.w_format,
            'I': self.i_format, 'J': self.j_format, 'K': self.k_format,
            'R': self.r_format, 'F': self.f_format, 'S': self.s_format,
            'T': self.t_format, 'D': self.d_format, 'H': self.h_format,
            'P': self.p_format, 'Q': self.q_format, 'E': self.e_format,
            'N': self.n_format,
        }.get(letter)

    def _g_format(self, value_str):
        """Pick a colour based on the numeric G-code value."""
        v = value_str.lstrip('0') or '0'
        if v in _G_RAPID:      return self.g_rapid_format
        if v in _G_LINEAR:     return self.g_linear_format
        if v in _G_ARC:        return self.g_arc_format
        if v in _G_SPECIAL:    return self.g_special_format
        if v in _G_CANNED:     return self.g_canned_format
        if v in _G_TOOL_COMP:  return self.g_tool_format
        if v in _G_COORD:      return self.g_coord_format
        if v in _G_MODAL:      return self.g_modal_format
        return self.g_unknown_format

    def _m_format(self, value_str):
        """Pick a colour based on the numeric M-code value."""
        v = value_str.lstrip('0') or '0'
        if v in _M_STOP:       return self.m_stop_format
        if v in _M_SPINDLE:    return self.m_spindle_format
        if v in _M_COOLANT:    return self.m_coolant_format
        if v in _M_TOOL:       return self.m_tool_format
        if v in _M_IO:         return self.m_io_format
        if v in _M_OVERRIDE:   return self.m_override_format
        if v in _M_SAVE:       return self.m_save_format
        if v in _M_SUBPROGRAM: return self.m_sub_format
        if v in _M_USER or re.fullmatch(r'1[0-9]{2}', v):       return self.m_user_format
        return self.m_unknown_format

    def _find_closing_brace(self, text, start):
        """Return the index of the '}' matching the '{' at start, or -1."""
        i = start + 1
        while i < len(text):
            if text[i] == '}':
                return i
            i += 1
        return -1


class LineNumberArea(QWidget):
    """Line number gutter with click-to-show error tooltips."""

    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor
        self.setMouseTracking(True)
        self.clickedLineNumber = None

    def sizeHint(self):
        return QSize(self.editor.lineNumberAreaWidth(), 0)

    def paintEvent(self, event):
        self.editor.lineNumberAreaPaintEvent(event)

    def mousePressEvent(self, event):
        """Show error tooltip when clicking on a flagged line number."""
        if event.button() != Qt.LeftButton:
            return

        block = self.editor.firstVisibleBlock()
        blockNumber = block.blockNumber()
        top = self.editor.blockBoundingGeometry(block).translated(self.editor.contentOffset()).top()
        bottom = top + self.editor.blockBoundingRect(block).height()

        while block.isValid() and top <= event.pos().y():
            if block.isVisible() and bottom >= event.pos().y():
                lineNumber = blockNumber + 1
                self.editor.reveal(lineNumber)
                if lineNumber in self.editor.errors:
                    if self.clickedLineNumber == lineNumber:
                        self.clickedLineNumber = None
                        QToolTip.hideText()
                    else:
                        self.clickedLineNumber = lineNumber
                        errors = self.editor.errors[lineNumber]
                        tooltip_text = "\n".join(
                            [f"- {trigger} : {message}" for message, trigger, _ in errors]
                        )
                        QToolTip.showText(event.globalPos(), tooltip_text, self)
                else:
                    self.clickedLineNumber = None
                    QToolTip.hideText()
                break

            block = block.next()
            top = bottom
            bottom = top + self.editor.blockBoundingRect(block).height()
            blockNumber += 1


class _AnalysisSignals(QObject):
    finished = Signal(int, object)


class _Analysis(QRunnable):
    def __init__(self, revision, source, variables, diameter, fragment):
        super().__init__()
        self.revision = revision
        self.source = source
        self.fragment = fragment
        self.diameter = diameter
        self.variables = variables
        self.signals = _AnalysisSignals()

    def run(self):
        sign = -1 if self.variables.get("orientation") == "left" else 1
        result = simulate(
            self.source, self.variables, sign=sign, diameter=self.diameter, fragment=self.fragment
        )
        self.signals.finished.emit(self.revision, result)


class GCodeEditor(QPlainTextEdit):
    """
    LinuxCNC G-code editor.

    Highlights:
      - G/M-codes grouped by function (motion, canned cycles, coord systems …)
      - All 9 axes: X Y Z A B C U V W
      - LinuxCNC parameters: #5, #<name>, #[expr]
      - O-words: o100 sub / call / if / while …
      - Math functions: ABS, SIN, SQRT, EXISTS … (cyan-teal)
      - Keyword operators: AND, OR, MOD, EQ, LT … (purple)
      - Python template variables: {VAR:default}, {$variable}
      - Both comment styles: (…) and ;
    """

    variables_changed = Signal(list)
    program_changed = Signal(object)

    def __init__(self, parent=None, *, fragment=False):
        """`fragment` names the kind of profile, hinge, lock or barrel, that has no door around it."""
        super().__init__(parent)
        self.module = parent
        self.lineNumberArea = LineNumberArea(self)
        self.errors = {}
        self.variables = []
        self.selected_text = ""
        self.selection_timer = QTimer(self)
        self.selection_timer.setSingleShot(True)
        self.selection_timer.timeout.connect(self.highlightSelections)
        self.dollar_variables_info = {}

        # Appearance
        palette = self.palette()
        palette.setColor(QPalette.Base, QColor("#1d1f28"))
        palette.setColor(QPalette.Text, QColor("#bec3c9"))
        self.setPalette(palette)
        self.setFrameShape(QPlainTextEdit.NoFrame)
        self.document().setDocumentMargin(6)
        self.setStyleSheet("""
            QScrollBar {background:#1d1f28;}
            QScrollBar:vertical {width:10px;}
            QScrollBar:horizontal {height:10px;}
            QScrollBar::handle {background:#49546a;border-radius:4px;min-width:16px;min-height:16px;}
            QScrollBar::handle:hover {background:#697893;}
            QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0;}
            QScrollBar::add-page,QScrollBar::sub-page {background:transparent;}
            QAbstractScrollArea::corner {background:#1d1f28;}
        """)

        font = QFont("Consolas", 13)
        font.setStyleHint(QFont.Monospace)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.fragment = fragment
        self.door_variables = {}
        self.tool_diameters = {}
        self.program = Program()
        self.revision_id = 0
        self.analysis_timer = QTimer(self)
        self.analysis_timer.setSingleShot(True)
        self.analysis_timer.timeout.connect(self.analyze)
        self._seeking = False
        self.warning_lines = set()
        self.create_toolbar()
        self.analysis_timer.start(160)
        self.sim_shortcut = QShortcut(QKeySequence("Ctrl+Shift+P"), self)
        self.sim_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.sim_shortcut.activated.connect(self.sim_button.toggle)
        self.sim_tabs = None
        self.simulator = Simulator(self)
        self.simulator.hide()
        self.setLineWrapMode(QPlainTextEdit.NoWrap)

        # Highlighter
        self.highlighter = GCodeSyntaxHighlighter(self.document(), self.dollar_variables_info)

        # Signals
        self.blockCountChanged.connect(self.updateLineNumberAreaWidth)
        self.updateRequest.connect(self.updateLineNumberArea)
        self.cursorPositionChanged.connect(self.onCursorPositionChanged)
        self.textChanged.connect(self.onTextChanged)
        self.selectionChanged.connect(self.onSelectionChanged)

        self.updateLineNumberAreaWidth(0)
        self.setMinimumSize(235, 145)
        self.highlightCurrentLine()

    def create_toolbar(self):
        self.toolbar = QWidget(self)
        self.toolbar.setStyleSheet("""
            QWidget {color:#ccd6eb; background:#242a39; font:12px sans-serif;}
            QToolButton {border:0; border-radius:5px; padding:6px 9px;}
            QToolButton:hover {background:#343e54; color:white;}
            QToolButton:checked {background:#254940; color:#86ead4;}
            QToolButton::menu-indicator {image:none;}
            QMenu {background:#252b3a; padding:5px; border:1px solid #46516a;}
            QMenu::item {padding:7px 16px;}
            QMenu::item:selected {background:#38465e;}
        """)
        layout = QHBoxLayout(self.toolbar)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(3)
        self.sim_button = QToolButton()
        self.sim_button.setText("Simulator")
        self.sim_button.setToolTip("Show or hide the programmed toolpath (Ctrl+Shift+P)")
        self.sim_button.setCheckable(True)
        self.sim_button.toggled.connect(self.toggle_simulator)
        layout.addWidget(self.sim_button)
        self.help_button = QToolButton()
        self.help_button.setText("Variables")
        self.help_button.clicked.connect(self.show_dollar_variables_help)
        self.help_button.setToolTip("Show available $ variables")
        layout.addWidget(self.help_button)
        layout.addStretch()
        self.backend = QToolButton()
        self.backend.setAccessibleName("Preview engine and machine settings")
        self.backend.setText("Preview ▾")
        self.backend.setPopupMode(QToolButton.InstantPopup)
        self.machine_menu = QMenu(self.backend)
        self.backend.setMenu(self.machine_menu)
        self.machine_menu.aboutToShow.connect(self.machine_actions)
        self.backend.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout.addWidget(self.backend)
        self.problems = QToolButton()
        self.problems.setPopupMode(QToolButton.InstantPopup)
        self.issue_menu = QMenu(self.problems)
        self.problems.setMenu(self.issue_menu)
        self.problems.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout.addWidget(self.problems)
        self.problems.hide()

    def add_file_menu(self, open_file, save_file):
        button = QToolButton(self.toolbar)
        button.setText("File ▾")
        button.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(button)
        menu.addAction("Open G-code…", open_file)
        menu.addAction("Save to file…", save_file)
        button.setMenu(menu)
        self.toolbar.layout().insertWidget(0, button)
        self.setMinimumWidth(320)

    def attach_simulation_tab(self, tabs):
        """Let a tab host the same simulator without reserving editor space."""
        self.sim_tabs = tabs
        self.sim_button.hide()
        index = tabs.addTab(self.simulator, "Simulation")
        tabs.setTabToolTip(index, self.sim_button.toolTip())
        tabs.currentChanged.connect(
            lambda current: self.sim_button.setChecked(current == index)
        )
        self.sim_shortcut.setContext(Qt.WindowShortcut)

    def go_to_issue(self, index):
        issue = self.program.issues[index-1] if 0 < index <= len(self.program.issues) else None
        if issue:
            self.reveal(issue.line)
            QToolTip.showText(
                self.viewport().mapToGlobal(self.cursorRect().bottomLeft()), issue.message, self
            )

    def reveal(self, line, playback=False):
        block = self.document().findBlockByNumber(line - 1)
        if block.isValid():
            self._seeking = playback
            self.setTextCursor(QTextCursor(block))
            self.ensureCursorVisible()
            self._seeking = False
            if not playback:
                self.setFocus()

    def toggle_simulator(self, visible):
        if self.sim_tabs is not None:
            self.sim_tabs.setCurrentIndex(self.sim_tabs.indexOf(self.simulator) if visible else 0)
        else:
            self.setMinimumHeight(360 if visible else 145)
            self.simulator.setVisible(visible)
        if visible:
            self.simulator.load(self.program.moves)
        else:
            self.simulator.play.setChecked(False)
        self.layout_panels()

    def layout_panels(self):
        cr = self.contentsRect()
        height = 42
        compact = cr.width() < 410
        self.help_button.setText("$" if compact else "Variables")
        self.problems.setMaximumWidth(max(64, cr.width()-175))
        self.help_button.setVisible(not self.isReadOnly() or bool(self.dollar_variables_info))
        right = bottom = 0
        if self.sim_tabs is None and self.sim_button.isChecked():
            if cr.width() >= 740:
                right = int(cr.width() * 0.45)
            else:
                bottom = max(195, (cr.height() - height) // 2)
        self.setViewportMargins(self.lineNumberAreaWidth(), height, right, bottom)
        vp = self.viewport().geometry()
        self.toolbar.setGeometry(cr.left(), cr.top(), vp.right() + right + 1 - cr.left(), height)
        if right:
            self.simulator.setGeometry(vp.right() + 1, vp.top(), right, vp.height())
        elif bottom:
            self.simulator.setGeometry(
                cr.left(), vp.bottom() + 1, vp.right() + 1 - cr.left(), bottom
            )
        self.lineNumberArea.setGeometry(
            cr.left(), vp.top(), self.lineNumberAreaWidth(), vp.height()
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.layout_panels()
        if self.program.engine != "Estimate" or self.program.issues or self.program.moves:
            self.update_backend()

    def update_backend(self):
        engine = self.program.engine
        if self.width() < 520:
            engine = engine.split(" · ")[-1]
        self.backend.setText(engine + (" *" if machine_config.current.name else "") + " ▾")

    def machine_actions(self):
        menu = self.machine_menu
        menu.clear()
        menu.addAction(self.program.engine).setEnabled(False)
        if self.program.engine == "Estimate":
            menu.addAction("No compatible LinuxCNC installation or bundle").setEnabled(False)
            return
        machine = machine_config.current
        menu.addAction(machine.name or "Simulated machine").setEnabled(False)
        menu.addAction(f"{machine.axes} · {machine.units} · {machine.spindles} spindle(s)").setEnabled(False)
        menu.addAction(f"{len(machine.tools)} imported tools · {len(machine.subs)} subroutines").setEnabled(False)
        menu.addSeparator()
        menu.addAction("Load machine INI…", self.load_machine)
        if machine.name:
            menu.addAction("Reset to simulated machine", lambda: self.set_machine(machine_config.DEFAULT))

    def load_machine(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Load trusted LinuxCNC preview settings", "", "LinuxCNC configuration (*.ini)"
        )
        if path:
            try:
                machine = machine_config.load(path)
            except (ValueError, OSError, RuntimeError) as exc:
                QMessageBox.warning(self, "Cannot load machine", str(exc))
                return
            self.set_machine(machine)

    @staticmethod
    def set_machine(machine):
        from .snapshots import _cached_program, update_card
        from ..door.widgets.frame_preview import FramePreview

        machine_config.current = machine
        _cached_program.cache_clear()
        for widget in QApplication.allWidgets():
            if isinstance(widget, GCodeEditor):
                widget.schedule_analysis()
            elif hasattr(widget, "_preview_card_data"):
                update_card(widget, *widget._preview_card_data)
            elif isinstance(widget, FramePreview):
                widget.refresh_machine()

    def schedule_analysis(self):
        self.revision_id += 1
        self.backend.setText("Checking…")
        self.backend.setEnabled(False)
        self.analysis_timer.start(160)
        if self.program.moves or self.program.issues:
            self.program = Program()
            self.setErrors({})
            self.simulator.load([])
        self.issue_menu.clear()
        self.problems.hide()
        self.highlightCurrentLine()

    def analyze(self):
        task = _Analysis(self.revision_id, self.toPlainText(), dict(self.dollar_variables_info),
                         self.simulator.diameter.value(), bool(self.fragment))
        task.signals.finished.connect(self.apply_program, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(task)

    def apply_program(self, revision, result):
        if revision != self.revision_id:
            return
        self.program = result
        self.backend.setEnabled(True)
        estimate = result.engine == "Estimate"
        self.update_backend()
        color = "#efbe79" if estimate else "#85d9ac" if "System" in result.engine else "#94c6ff"
        self.backend.setStyleSheet(f"color:{color}")
        self.backend.setToolTip(
            "Limited Python estimate. No compatible LinuxCNC preview found."
            if estimate else f"{result.engine} · {machine_config.current.name or 'Simulated machine'}"
        )
        self.program_changed.emit(result)
        errors = {}
        self.warning_lines = {i.line for i in result.issues if i.warning}
        self.warning_lines.difference_update(i.line for i in result.issues if not i.warning)
        self.issue_menu.clear()
        count = sum(not i.warning for i in result.issues)
        warnings = len(result.issues) - count
        summary = " · ".join(
            f"{n} {label}{'s' if n != 1 else ''}"
            for n, label in ((count, "error"), (warnings, "warning")) if n
        )
        if not result.complete:
            summary = "Partial · " + summary
        self.problems.setText(summary + " ▾")
        self.problems.setStyleSheet("color: #ff8999;" if count else "color: #efbe79;")
        self.problems.setVisible(bool(result.issues))
        for index, issue in enumerate(result.issues, 1):
            level = "Warning" if issue.warning else "Error"
            errors.setdefault(issue.line, []).append((issue.message, level, issue.column))
            if index <= 300:
                message = issue.message.replace("&", "&&")
                action = self.issue_menu.addAction(f"L{issue.line}   {level} — {message}")
                action.triggered.connect(lambda checked=False, n=index: self.go_to_issue(n))
        self.problems.setToolTip(summary + " — select an issue to jump to its line")
        self.setErrors(errors)
        self.highlightCurrentLine()
        if self.sim_button.isChecked():
            self.simulator.load(result.moves)

    # ── $ variable management ─────────────────────────────────────────────────

    def set_dollar_variables_info(self, variables_info):
        """Update the set of recognised $variables."""
        self.dollar_variables_info = variables_info
        self.highlighter.update_dollar_variables(variables_info)
        self.schedule_analysis()

    def set_door(self, main_window):
        """Door size and tools behind the 3D view of a whole door program."""
        if main_window:
            self.door_variables = main_window.get_dollar_variable()
            self.tool_diameters = main_window.get_tool_diameters()

    def show_dollar_variables_help(self):
        from ..dialogs.dollar_variables_dialog import DollarVariablesDialog
        dialog = DollarVariablesDialog(self.dollar_variables_info, self)
        dialog.variable_selected.connect(self.insert_variable)
        dialog.exec_()

    def insert_variable(self, variable_text):
        if not self.isReadOnly():
            self.textCursor().insertText(variable_text)

    # ── Line numbers ──────────────────────────────────────────────────────────

    def lineNumberAreaWidth(self):
        digits = 1
        max_num = max(1, self.blockCount())
        while max_num >= 10:
            max_num /= 10
            digits += 1
        return 22 + self.fontMetrics().horizontalAdvance('9') * digits

    def updateLineNumberAreaWidth(self, _):
        self.layout_panels()

    def updateLineNumberArea(self, rect, dy):
        if dy:
            self.lineNumberArea.scroll(0, dy)
        else:
            self.lineNumberArea.update(0, rect.y(), self.lineNumberArea.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.updateLineNumberAreaWidth(0)

    def lineNumberAreaPaintEvent(self, event):
        painter = QPainter(self.lineNumberArea)
        block = self.firstVisibleBlock()
        blockNumber = block.blockNumber()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        bottom = top + self.blockBoundingRect(block).height()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(blockNumber + 1)
                if (blockNumber + 1) in self.errors:
                    color = QColor('#efbe79' if blockNumber+1 in self.warning_lines else '#ff788e')
                    painter.fillRect(0, top, self.lineNumberArea.width(), bottom-top, QColor('#1d1f28'))
                    painter.fillRect(0, top+2, 3, bottom-top-4, color)
                    painter.setPen(color)
                else:
                    painter.fillRect(0, top, self.lineNumberArea.width(), bottom - top, QColor('#1d1f28'))
                    painter.setPen(QColor('#8b95c0'))
                painter.drawText(
                    0, top, self.lineNumberArea.width() - 9,
                    self.fontMetrics().height(), Qt.AlignRight, number
                )
            block = block.next()
            top = bottom
            bottom = top + self.blockBoundingRect(block).height()
            blockNumber += 1

    # ── Line / selection highlighting ─────────────────────────────────────────

    def onCursorPositionChanged(self):
        if self.sim_button.isChecked():
            if not self._seeking:
                self.simulator.play.setChecked(False)
                self.simulator.slider.blockSignals(True)
                self.simulator.slider.setValue(len(self.simulator.canvas.moves))
                self.simulator.slider.blockSignals(False)
                self.simulator.canvas.limit = len(self.simulator.canvas.moves)
            self.simulator.sync()
        self.highlightCurrentLine()
        if hasattr(self.module, "updatePreviewColors"):
            self.module.updatePreviewColors()

    def highlightCurrentLine(self):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor("#30394e"))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel] + self.issue_selections())

    def issue_selections(self):
        selections = []
        for issue in self.program.issues[:300]:
            if issue.warning and not issue.length:
                continue
            block = self.document().findBlockByNumber(issue.line - 1)
            if not block.isValid():
                continue
            mark = QTextEdit.ExtraSelection()
            mark.cursor = QTextCursor(block)
            mark.cursor.movePosition(QTextCursor.Right, QTextCursor.MoveAnchor, issue.column)
            if issue.length:
                mark.cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, issue.length)
            else:
                mark.cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            mark.format.setUnderlineStyle(QTextCharFormat.WaveUnderline)
            mark.format.setUnderlineColor(QColor("#e9ae56" if issue.warning else "#ff6886"))
            selections.append(mark)
        return selections

    def onSelectionChanged(self):
        if self.sim_button.isChecked():
            self.simulator.sync()
        cursor = self.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText().strip()
            if len(selected) > 1 and selected != self.selected_text:
                self.selected_text = selected
                self.selection_timer.start(300)
        else:
            self.selected_text = ""
            self.highlightCurrentLine()

    def highlightSelections(self):
        if not self.selected_text or len(self.selected_text) > 128:
            self.highlightCurrentLine()
            return

        extraSelections = []

        lineColor = QColor("#00c4fe")
        lineColor.setAlpha(15)
        cursor = self.textCursor()
        if not cursor.hasSelection():
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(lineColor)
            sel.format.setProperty(QTextFormat.FullWidthSelection, True)
            sel.cursor = cursor
            sel.cursor.clearSelection()
            extraSelections.append(sel)

        selectionColor = QColor('#1e3a8a')
        selectionColor.setAlpha(120)
        doc_cursor = QTextCursor(self.document())
        while len(extraSelections)<500:
            doc_cursor = self.document().find(self.selected_text, doc_cursor)
            if doc_cursor.isNull():
                break
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(selectionColor)
            sel.cursor = doc_cursor
            extraSelections.append(sel)

        self.setExtraSelections(extraSelections+self.issue_selections())

    def getHighlightedLines(self):
        cursor = self.textCursor()
        if cursor.hasSelection():
            start = cursor.selectionStart()
            end = cursor.selectionEnd()
            startLine = self.document().findBlock(start).blockNumber() + 1
            endLine   = self.document().findBlock(max(start,end-1)).blockNumber() + 1
            return list(range(startLine, endLine + 1))
        return [cursor.blockNumber() + 1]

    # ── Template variable extraction ──────────────────────────────────────────

    def onTextChanged(self):
        """Extract {VAR:default} template variables for the variables panel."""
        self.schedule_analysis()
        text = self.toPlainText()
        # Match {LETTER+DIGITS} with optional :default — the template convention
        pattern = r'\{([A-Z]\d+)(?::([0-9.]+))?\}'
        matches = re.findall(pattern, text)

        new_variables = []
        seen = set()
        for var_name, default in matches:
            if var_name not in seen:
                new_variables.append((var_name, default))
                seen.add(var_name)
        new_variables.sort(key=lambda x: x[0])

        if new_variables != self.variables:
            self.variables = new_variables
            self.variables_changed.emit(self.variables)

    def getVariables(self):
        return self.variables.copy()

    def insertVariable(self, variable_name, default_value=None):
        cursor = self.textCursor()
        if default_value:
            cursor.insertText(f'{{{variable_name}:{default_value}}}')
        else:
            cursor.insertText(f'{{{variable_name}}}')

    # ── Utilities ─────────────────────────────────────────────────────────────

    def setErrors(self, errors):
        self.errors = errors
        self.lineNumberArea.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if hasattr(self.lineNumberArea, 'clickedLineNumber'):
            self.lineNumberArea.clickedLineNumber = None
            QToolTip.hideText()
