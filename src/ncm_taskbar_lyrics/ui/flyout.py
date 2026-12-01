from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QToolTip, QWidget

from ..controls import CONTROL_SIZE, control_row_rects
from ..models import ViewModel
from ..store import Settings
from .flyout_layout import (
    CONTROL_TOP_GAP,
    COVER_SIDE,
    GAP,
    PAD,
    PIN_SIZE,
    PROGRESS_GAP,
    PROGRESS_H,
    cover_column_width,
    flyout_content_size,
    pin_button_rect,
)
from .lens import (
    ACCENT,
    FONT_BODY,
    FONT_CAPTION,
    FONT_CONTROL,
    MUTED,
    RADIUS_CHROME,
    RADIUS_PANEL,
    SHADOW_BOTTOM,
    SHADOW_LEFT,
    SHADOW_RIGHT,
    SHADOW_TOP,
    TEXT,
    lens_font,
    paint_lens_panel,
    qcolor,
)

LINE_GAP = 6
LYRIC_GAP = 10
CARD_GAP = 10
CONTROL_TIPS = {
    "prev": "上一首",
    "play_pause": "播放/暂停",
    "next": "下一首",
    "like": "收藏",
}
HEART_LIKED = "#e35d6b"


class HoverFlyout(QWidget):
    hovered = Signal(bool)
    command = Signal(str)
    pinned_changed = Signal(bool)

    def __init__(self, settings: Settings) -> None:
        super().__init__(None)
        self.settings = settings
        self.view = ViewModel(shown=False)
        self.cover = QPixmap()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAutoFillBackground(False)
        self.setWindowTitle("NeteaseTaskbarLyricsFlyout")
        self.setMouseTracking(True)
        self._hiding = False
        self._hot: str | None = None
        self._pressed: str | None = None
        self._pin_hot = False
        self._pin_pressed = False
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.finished.connect(self._on_fade_finished)

    def set_content(self, view: ViewModel, cover: QPixmap | None = None) -> None:
        self.view = view
        self.cover = cover if cover is not None else QPixmap()
        width, height = self.desired_size()
        if self.width() != width or self.height() != height:
            self.resize(width, height)
        self.update()

    def _fonts(self) -> tuple[QFont, QFont, QFont, QFont]:
        family = self.settings.font_family
        title = lens_font(FONT_CONTROL, QFont.Weight.DemiBold, family)
        meta = lens_font(FONT_CAPTION, QFont.Weight.Normal, family)
        lyric = lens_font(FONT_BODY, QFont.Weight.Medium, family)
        next_font = lens_font(FONT_CAPTION, QFont.Weight.Normal, family)
        return title, meta, lyric, next_font

    def _lines(self) -> list[tuple[QFont, str, str, int]]:
        """Return (font, text, role, gap_after) rows to measure and paint."""
        settings = self.settings
        view = self.view
        title_font, meta_font, lyric_font, next_font = self._fonts()
        rows: list[tuple[QFont, str, str, int]] = []
        if settings.hover_title and view.title:
            rows.append((title_font, view.title, "title", LINE_GAP))
        subtitle = " · ".join(
            part
            for part in (
                view.artist if settings.hover_artist else "",
                view.album if settings.hover_album else "",
            )
            if part
        )
        if subtitle:
            rows.append((meta_font, subtitle, "meta", LYRIC_GAP if view.primary else LINE_GAP))
        if view.primary:
            rows.append((lyric_font, view.primary, "lyric", LINE_GAP))
        if settings.hover_translation and view.translation:
            rows.append((next_font, view.translation, "muted", LINE_GAP))
        if settings.hover_next_line and view.next_line:
            rows.append((next_font, view.next_line, "muted", LINE_GAP))
        if view.note:
            rows.append((meta_font, view.note, "muted", LINE_GAP))
        return rows

    def _progress_space(self) -> int:
        if self.settings.hover_progress and self.view.progress is not None:
            return PROGRESS_GAP + PROGRESS_H
        return 0

    def desired_size(self) -> tuple[int, int]:
        settings = self.settings
        view = self.view
        lines = self._lines()
        cover_side = cover_column_width(settings.hover_cover)
        cover_gap = GAP if cover_side else 0
        text_budget = max(160, settings.max_width - PAD * 2 - cover_side - cover_gap)
        text_w = 220
        text_h = 0
        for font, text, _role, gap in lines or [(self._fonts()[2], " ", "lyric", LINE_GAP)]:
            metrics = QFontMetrics(font)
            text_w = max(text_w, min(text_budget, metrics.horizontalAdvance(text) + 4))
            text_h += metrics.height() + gap
        if text_h:
            text_h -= LINE_GAP
        inner_w, inner_h = flyout_content_size(
            hover_cover=settings.hover_cover,
            text_w=text_w,
            text_h=text_h,
            show_progress=bool(self._progress_space()),
            max_width=settings.max_width,
        )
        return inner_w + SHADOW_LEFT + SHADOW_RIGHT, inner_h + SHADOW_TOP + SHADOW_BOTTOM

    def card_rect(self, width: int | None = None, height: int | None = None) -> QRectF:
        width = self.width() if width is None else width
        height = self.height() if height is None else height
        return QRectF(
            SHADOW_LEFT,
            SHADOW_TOP,
            max(0, width - SHADOW_LEFT - SHADOW_RIGHT),
            max(0, height - SHADOW_TOP - SHADOW_BOTTOM),
        )

    def _control_boxes(self, card: QRectF | None = None) -> dict[str, tuple[float, float, float, float]]:
        card = self.card_rect() if card is None else card
        top = card.bottom() - PAD - self._progress_space() - CONTROL_SIZE
        return control_row_rects(card.x() + PAD, card.right() - PAD, top)

    def _hit_control(self, pos: QPoint) -> str | None:
        x, y = pos.x(), pos.y()
        for action, (bx, by, bw, bh) in self._control_boxes().items():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return action
        return None

    def _pin_rect(self, card: QRectF | None = None) -> QRectF:
        card = self.card_rect() if card is None else card
        return QRectF(*pin_button_rect(card.x(), card.y(), card.width()))

    def _hit_pin(self, pos: QPoint) -> bool:
        return self._pin_rect().contains(float(pos.x()), float(pos.y()))

    def _toggle_pin(self) -> None:
        self.settings.flyout_pinned = not bool(self.settings.flyout_pinned)
        self.pinned_changed.emit(bool(self.settings.flyout_pinned))
        self.update()

    def place_above(self, global_left, global_top, anchor_width: int) -> None:
        width, height = self.desired_size()
        x = int(global_left) + int(anchor_width) - width
        y = int(global_top) - height + SHADOW_BOTTOM - CARD_GAP
        screen = self.screen()
        if screen is not None:
            area = screen.availableGeometry()
            x = min(max(area.x() + 8 - SHADOW_LEFT, x), area.x() + area.width() - width + SHADOW_RIGHT - 8)
            if y + SHADOW_TOP < area.y() + 8:
                y = int(global_top) + 8 - SHADOW_TOP
        self.setGeometry(x, y, width, height)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hovered.emit(False)
        self._hot = None
        self._pressed = None
        self._pin_hot = False
        self._pin_pressed = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        QToolTip.hideText()
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position().toPoint()
        action = self._hit_control(pos)
        pin_hot = self._hit_pin(pos)
        if action != self._hot or pin_hot != self._pin_hot:
            self._hot = action
            self._pin_hot = pin_hot
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if action or pin_hot
                else Qt.CursorShape.ArrowCursor
            )
            if pin_hot:
                tip = "取消钉住" if self.settings.flyout_pinned else "钉住浮层"
                QToolTip.showText(event.globalPosition().toPoint(), tip, self)
            elif action:
                QToolTip.showText(event.globalPosition().toPoint(), CONTROL_TIPS[action], self)
            else:
                QToolTip.hideText()
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._hit_pin(pos):
                self._pin_pressed = True
                self.update()
                event.accept()
                return
            action = self._hit_control(pos)
            if action:
                self._pressed = action
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and (self._pressed or self._pin_pressed):
            pos = event.position().toPoint()
            if self._pin_pressed:
                self._pin_pressed = False
                self.update()
                if self._hit_pin(pos):
                    self._toggle_pin()
                event.accept()
                return
            action = self._hit_control(pos)
            pressed = self._pressed
            self._pressed = None
            self.update()
            if action == pressed:
                self.command.emit(action)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._hiding:
            return
        self._fade.stop()
        self.setWindowOpacity(0.0)
        self._fade.setDuration(240)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        curve = QEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.setEasingCurve(curve)
        self._fade.start()

    def hide(self) -> None:  # noqa: A003
        if not self.isVisible() or self._hiding:
            self._hiding = False
            super().hide()
            return
        self._hiding = True
        self._fade.stop()
        self._fade.setDuration(160)
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve(QEasingCurve.Type.InCubic))
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if self._hiding:
            self._hiding = False
            super().hide()
            self.setWindowOpacity(1.0)

    def show(self) -> None:  # noqa: A003
        if self._hiding:
            self._fade.stop()
            self._hiding = False
            self.setWindowOpacity(1.0)
        super().show()

    def paintEvent(self, event) -> None:  # noqa: N802
        del event
        width, height = self.desired_size()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        card = self.card_rect(width, height)
        paint_lens_panel(painter, card, RADIUS_PANEL, translucent=True)

        x = card.x() + PAD
        y = card.y() + PAD
        cover_side = cover_column_width(self.settings.hover_cover)
        if cover_side:
            self._paint_cover(painter, x, y, cover_side)
            x += cover_side + GAP

        text_right = card.right() - PAD - PIN_SIZE - 4
        self._paint_pin(painter, card)
        cursor = y
        ink = {
            "title": qcolor(TEXT),
            "meta": qcolor(MUTED),
            "lyric": qcolor(TEXT),
            "muted": qcolor(MUTED),
        }

        def draw_line(font: QFont, text: str, color: QColor, gap: int) -> None:
            nonlocal cursor
            if not text:
                return
            metrics = QFontMetrics(font)
            painter.setFont(font)
            painter.setPen(color)
            elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(text_right - x))
            painter.drawText(QPoint(int(x), int(cursor + metrics.ascent())), elided)
            cursor += metrics.height() + gap

        for font, text, role, gap in self._lines():
            draw_line(font, text, ink[role], gap)

        self._paint_controls(painter, card)

        if self.settings.hover_progress and self.view.progress is not None:
            bar = QRectF(
                card.x() + PAD,
                card.bottom() - PAD - PROGRESS_H,
                card.width() - PAD * 2,
                PROGRESS_H,
            )
            radius = bar.height() / 2
            track_path = QPainterPath()
            track_path.addRoundedRect(bar, radius, radius)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor(MUTED, 0.18))
            painter.drawPath(track_path)
            ratio = max(0.0, min(1.0, float(self.view.progress)))
            if ratio > 0:
                painter.save()
                painter.setClipPath(track_path)
                fill_w = max(bar.height(), bar.width() * ratio)
                fill = QRectF(bar.x(), bar.y(), min(fill_w, bar.width()), bar.height())
                painter.setBrush(qcolor(ACCENT))
                painter.drawRoundedRect(fill, radius, radius)
                painter.restore()
        painter.end()

    def _paint_pin(self, painter: QPainter, card: QRectF) -> None:
        rect = self._pin_rect(card)
        pinned = bool(self.settings.flyout_pinned)
        active = self._pin_hot or self._pin_pressed
        if active:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor(MUTED, 0.22 if self._pin_pressed else 0.12))
            painter.drawRoundedRect(rect, 10, 10)
        cx, cy = rect.center().x(), rect.center().y()
        color = qcolor(ACCENT) if pinned else qcolor(TEXT if active else MUTED)
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(0 if pinned else -32)
        # Thumbtack: a round head, a short collar, and a needle.
        head = QPainterPath()
        head.addEllipse(QRectF(-5.2, -8.2, 10.4, 10.4))
        collar = QRectF(-3.6, 1.2, 7.2, 2.4)
        needle = QPainterPath()
        needle.moveTo(-1.15, 3.4)
        needle.lineTo(1.15, 3.4)
        needle.lineTo(0, 10.2)
        needle.closeSubpath()
        if pinned:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawPath(head)
            painter.drawRoundedRect(collar, 1.0, 1.0)
            painter.drawPath(needle)
        else:
            painter.setPen(QPen(color, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(head)
            painter.drawRoundedRect(collar, 1.0, 1.0)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(needle)
        painter.restore()

    def _paint_cover(self, painter: QPainter, x: float, y: float, side: int) -> None:
        rect = QRectF(x, y, side, side)
        clip = QPainterPath()
        clip.addRoundedRect(rect, RADIUS_CHROME, RADIUS_CHROME)
        painter.save()
        painter.setClipPath(clip)
        if not self.cover.isNull():
            scaled = self.cover.scaled(
                side,
                side,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            px = int(x) + (side - scaled.width()) // 2
            py = int(y) + (side - scaled.height()) // 2
            painter.drawPixmap(px, py, scaled)
        else:
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, QColor("#D7E7F3"))
            gradient.setColorAt(1.0, QColor("#F6E6D6"))
            painter.fillRect(rect, gradient)
            painter.setPen(qcolor(MUTED))
            painter.setFont(lens_font(FONT_CAPTION, QFont.Weight.Medium, self.settings.font_family))
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "封面")
        painter.restore()
        painter.setPen(QColor(255, 255, 255, 70))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(clip)

    def _paint_controls(self, painter: QPainter, card: QRectF) -> None:

        boxes = self._control_boxes(card)
        playing = bool(self.view.playing)
        liked = self.view.liked
        for action, (bx, by, bw, bh) in boxes.items():
            rect = QRectF(bx, by, bw, bh)
            hovered = action == self._hot
            pressed = action == self._pressed
            if hovered or pressed:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(qcolor(MUTED, 0.22 if pressed else 0.12))
                painter.drawRoundedRect(rect, 10, 10)
            self._paint_control_icon(painter, action, rect, playing=playing, liked=liked, active=hovered or pressed)

    def _paint_control_icon(
        self,
        painter: QPainter,
        action: str,
        rect: QRectF,
        *,
        playing: bool,
        liked: bool | None,
        active: bool,
    ) -> None:
        cx, cy = rect.center().x(), rect.center().y()
        color = qcolor(TEXT if active else MUTED)
        painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(color)
        if action == "prev":
            self._paint_skip(painter, cx, cy, facing=-1)
        elif action == "next":
            self._paint_skip(painter, cx, cy, facing=1)
        elif action == "play_pause":
            if playing:
                self._paint_pause(painter, cx, cy, color)
            else:
                self._paint_play(painter, cx, cy, color)
        elif action == "like":
            self._paint_heart(painter, cx, cy, filled=bool(liked), color=color)

    def _paint_play(self, painter: QPainter, cx: float, cy: float, color: QColor) -> None:
        path = QPainterPath()
        path.moveTo(cx - 5, cy - 8)
        path.lineTo(cx + 9, cy)
        path.lineTo(cx - 5, cy + 8)
        path.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)

    def _paint_pause(self, painter: QPainter, cx: float, cy: float, color: QColor) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(cx - 7, cy - 8, 5, 16), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(cx + 2, cy - 8, 5, 16), 1.5, 1.5)

    def _paint_skip(self, painter: QPainter, cx: float, cy: float, facing: int) -> None:
        path = QPainterPath()
        if facing < 0:
            path.moveTo(cx + 5, cy - 7)
            path.lineTo(cx - 5, cy)
            path.lineTo(cx + 5, cy + 7)
        else:
            path.moveTo(cx - 5, cy - 7)
            path.lineTo(cx + 5, cy)
            path.lineTo(cx - 5, cy + 7)
        path.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(path)
        bar_x = cx - 8 if facing < 0 else cx + 6
        painter.drawRoundedRect(QRectF(bar_x, cy - 7, 2.4, 14), 1, 1)

    def _paint_heart(self, painter: QPainter, cx: float, cy: float, *, filled: bool, color: QColor) -> None:
        r = 8.0
        path = QPainterPath()
        path.moveTo(cx, cy + r * 0.55)
        path.cubicTo(cx - r * 1.25, cy - r * 0.15, cx - r * 0.7, cy - r * 1.2, cx, cy - r * 0.35)
        path.cubicTo(cx + r * 0.7, cy - r * 1.2, cx + r * 1.25, cy - r * 0.15, cx, cy + r * 0.55)
        path.closeSubpath()
        if filled:
            ink = qcolor(HEART_LIKED)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
        else:
            painter.setPen(QPen(color, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
