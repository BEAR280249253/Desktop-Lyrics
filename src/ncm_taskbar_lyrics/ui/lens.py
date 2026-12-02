from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget, QVBoxLayout

from .theme import resolve_family

# Semantic tokens from lab/design-system/tokens.json (Lens v1.1).
TEXT = "#22252b"
MUTED = "#6b7079"
ACCENT = "#2875ed"
FOCUS = "#2576e8"
PAGE = "#f7f8fa"
SUCCESS = "#236442"
SURFACE_SOLID = "#eef2f8"
SURFACE_FALLBACK = "rgba(245,250,255,.30)"

FONT_BODY = 16
FONT_CONTROL = 14
FONT_CAPTION = 12

SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 16
SPACE_LG = 24
SPACE_XL = 32

RADIUS_CHROME = 14
RADIUS_PANEL = 34
RADIUS_PILL = 999

# Room around a painted panel so the drop shadow is not clipped.
# Approximates 0 12px 24px -12px #2135524d plus a little padding.
SHADOW_LEFT = 12
SHADOW_TOP = 8
SHADOW_RIGHT = 12
SHADOW_BOTTOM = 18

SHADOW_COLOR = QColor(33, 53, 82)  # #213552
CHECK_ICON = Path(__file__).with_name("assets") / "check.svg"


def qcolor(value: str, alpha: float | None = None) -> QColor:
    parsed = QColor(value)
    if not parsed.isValid():
        parsed = QColor(TEXT)
    if alpha is not None:
        parsed.setAlphaF(max(0.0, min(1.0, alpha)))
    return parsed


def lens_font(
    size: int = FONT_CONTROL,
    weight: QFont.Weight = QFont.Weight.Normal,
    family: str | None = None,
) -> QFont:
    font = QFont(resolve_family(family or "Microsoft YaHei UI"))
    font.setPixelSize(int(size))
    font.setWeight(weight)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    # Fractional display scales (e.g. 150%) plus vertical hinting can
    # flatten caps and descenders so letters look cropped.
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def paint_lens_shadow(painter: QPainter, rect: QRectF, radius: float) -> None:
    """Approximate the Lens surface shadow: 0 12px 24px -12px #2135524d."""
    core = rect.adjusted(12, 24, -12, 0)
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    for inflate, alpha in ((24, 8), (16, 12), (10, 16), (5, 20), (1, 18)):
        layer = QRectF(core).adjusted(-inflate, -inflate, inflate, inflate)
        color = QColor(SHADOW_COLOR)
        color.setAlpha(alpha)
        painter.setBrush(color)
        painter.drawRoundedRect(layer, radius, radius)
    painter.restore()


def paint_lens_panel(
    painter: QPainter,
    rect: QRectF,
    radius: float = RADIUS_PANEL,
    *,
    translucent: bool = False,
    backdrop: bool = False,
    wash: int = 80,
    shadow: bool | None = None,
) -> None:
    """Lens panel chrome: directional highlight, optional wash, optional shadow.

    When backdrop=True the fill is a light wash so a DWM Mica/Acrylic
    backdrop can show through. Otherwise this paints a frosted (or solid)
    stand-in for platforms without a system backdrop.
    """
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    if shadow if shadow is not None else not backdrop:
        paint_lens_shadow(painter, rect, radius)

    painter.save()
    if backdrop:
        fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        alpha = max(24, min(200, int(wash)))
        fill.setColorAt(0.0, QColor(245, 250, 255, alpha))
        fill.setColorAt(0.5, QColor(238, 242, 248, max(16, alpha - 18)))
        fill.setColorAt(1.0, QColor(230, 237, 246, alpha))
        painter.setBrush(fill)
    elif translucent:
        fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        fill.setColorAt(0.0, QColor(245, 250, 255, 235))
        fill.setColorAt(0.42, QColor(238, 242, 248, 216))
        fill.setColorAt(1.0, QColor(230, 237, 246, 230))
        painter.setBrush(fill)
    else:
        painter.setBrush(qcolor(SURFACE_SOLID))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPath(path)

    # Pastel cyan / peach may tint the glass, never status colors.
    painter.setClipPath(path)
    tint = QLinearGradient(rect.topLeft(), rect.bottomRight())
    if backdrop:
        tint.setColorAt(0.0, QColor(144, 232, 250, 22))
        tint.setColorAt(0.4, QColor(255, 255, 255, 0))
        tint.setColorAt(1.0, QColor(242, 196, 168, 16))
    else:
        tint.setColorAt(0.0, QColor(144, 232, 250, 26 if translucent else 16))
        tint.setColorAt(0.4, QColor(255, 255, 255, 0))
        tint.setColorAt(1.0, QColor(242, 196, 168, 20 if translucent else 12))
    painter.setBrush(tint)
    painter.drawPath(path)

    # Directional highlight (top / left), fading before it becomes a ring.
    edge = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.bottom())
    edge.setColorAt(0.0, QColor(255, 255, 255, 170))
    edge.setColorAt(0.18, QColor(255, 255, 255, 80))
    edge.setColorAt(0.48, QColor(255, 255, 255, 0))
    edge.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QBrush(edge), 1.15))
    inset = 0.7
    painter.drawRoundedRect(
        rect.adjusted(inset, inset, -inset, -inset),
        max(0.0, radius - inset),
        max(0.0, radius - inset),
    )
    painter.restore()


class LensShadowHost(QWidget):
    """Wraps a settings section so the Lens panel shadow can paint around it."""

    def __init__(self, child: QWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SHADOW_LEFT, SHADOW_TOP, SHADOW_RIGHT, SHADOW_BOTTOM)
        layout.setSpacing(0)
        child.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        child.setAutoFillBackground(False)
        layout.addWidget(child)
        self._child = child

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paint_lens_panel(painter, QRectF(self._child.geometry()), RADIUS_PANEL, translucent=False)
        painter.end()
