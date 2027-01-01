"""Window sizes that fit the screen, down to 1024x768 with a desktop bar."""

from PySide6.QtCore import Qt

FRAME_WIDTH = 16  # borders the window manager adds
TITLE_BAR = 44
DESKTOP_BAR = 40


def resize_to_screen(window, width, height):
    """Open `window` at this size, or smaller when the screen has no room for it."""
    screen = (window.parentWidget() or window).screen()
    area = screen.availableGeometry()
    room = area.height() - TITLE_BAR
    # Wayland and multi-monitor X11 do not report the desktop bar
    if area.height() == screen.geometry().height():
        room -= DESKTOP_BAR
    window.resize(min(width, area.width() - FRAME_WIDTH), min(height, room))


def maximize_if_too_big(window):
    """A size saved on a larger screen would put the bottom buttons out of reach."""
    area = window.screen().availableGeometry()
    if window.width() > area.width() - FRAME_WIDTH or window.height() > area.height() - TITLE_BAR:
        window.setWindowState(window.windowState() | Qt.WindowMaximized)
