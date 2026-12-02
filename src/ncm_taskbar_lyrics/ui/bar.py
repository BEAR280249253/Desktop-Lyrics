"""The frosted lyric bar.

Default state is a single centered line. Hovering grows the card upward
(the controller keeps the taskbar edge anchored) and reveals the fields
the user turned on in settings.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QMenu, QWidget

from ..chip_layout import (
    PAD_X,
    chip_ink_rgba,
    chip_line_rects,
    fit_chip_layout,
    should_show_next,
)
from ..models import ViewModel
from ..win_shell import apply_window_effects, clear_window_effects, system_uses_light_theme
from .lens import lens_font
from .theme import color, make_font, ui_font

SHADOW = 16


@dataclass
class Frame:
    card: QRectF
    lyric: QRectF
    translation: QRectF | None
    next_line: QRectF | None
    note: QRectF | None
    cover: QRectF | None
    title: QRectF | None
    subtitle: QRectF | None
    progress: QRectF | None
    center_lyric: bool
    subtitle_text: str
    header_opacity: float


class LyricBar(QWidget):
    layout_changed = Signal()
    dragged = Signal()
    reset_offset = Signal()
    request_settings = Signal()
    request_search = Signal()
    request_rematch = Signal()
    request_hide = Signal()
    request_quit = Signal()
    hovered = Signal(bool)

    def __init__(self, settings) -> None:
        super().__init__(None)
        self.settings = settings
        self.view = ViewModel(shown=False, primary="未在播放", primary_dim=True)
        self._reveal = 0.0
        self._hover = False
        self._dragging = False
        self._drag_anchor = QPoint()
        self._drag_origin = QPoint()
        self._marquee = 0.0
        self._marquee_hold = 0.8
        self._marquee_key = ""
        self._covers: dict[str, QPixmap] = {}
        self._cover_order: list[str] = []
        self.frame = Frame(
            QRectF(),
            QRectF(),
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            True,
            "",
            0,
        )
        self.embedded = False
        self.taskbar_height = 48
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self._menu = QMenu(self)
        self._menu.setFont(ui_font(13))
        self._build_menu()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(210)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_reveal)
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(40)
        self._hover_timer.timeout.connect(self._poll_hover)
        self._hover_timer.start()
        self.resize(*self.desired_size())

    @property
    def dragging(self) -> bool:
        return self._dragging

    def set_view(self, view: ViewModel) -> None:
        previous = self._marquee_key
        self.view = view
        self._marquee_key = f"{view.primary}|{view.translation}"
        if self._marquee_key != previous:
            self._marquee = 0.0
            self._marquee_hold = 0.9
        self.layout_changed.emit()
        self.update()

    def set_cover_bytes(self, key: str, data: bytes | None) -> None:
        if not key:
            return
        if not data:
            return
        image = QImage.fromData(data)
        if image.isNull():
            return
        self._covers[key] = QPixmap.fromImage(image)
        self._cover_order.append(key)
        while len(self._cover_order) > 6:
            old = self._cover_order.pop(0)
            if old not in self._cover_order:
                self._covers.pop(old, None)
        self.update()

    def apply_effects(self) -> None:
        if self.embedded:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
            hwnd = int(self.winId()) if self.isVisible() and self.winId() else 0
            if hwnd:
                clear_window_effects(hwnd)
            self.layout_changed.emit()
            self.update()
            return
        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            bool(self.settings.click_through),
        )
        apply_window_effects(
            int(self.winId()) if self.isVisible() else 0,
            click_through=bool(self.settings.click_through),
            blur=self.settings.blur,
            tint_hex=self.settings.background_color,
            opacity=float(self.settings.background_opacity),
        )
        self.layout_changed.emit()
        self.update()

    def set_embedded(self, embedded: bool, taskbar_height: int = 0) -> None:
        was_embedded = self.embedded
        self.embedded = bool(embedded)
        if taskbar_height:
            self.taskbar_height = max(24, int(taskbar_height))
        if was_embedded == self.embedded and (self.isVisible() or was_embedded):
            self.update()
            return
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if not self.embedded:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    def desired_size(self) -> tuple[int, int]:
        frame = self._build_frame()
        self.frame = frame
        inset = 0 if self.embedded else SHADOW * 2
        return (
            max(1, int(round(frame.card.width() + inset))),
            max(1, int(round(frame.card.height() + inset))),
        )

    def advance(self, seconds: float) -> None:
        frame = self.frame
        if not self.settings.marquee or frame.lyric.isNull():
            return
        font = self._embedded_font() if self.embedded else make_font(self.settings)
        width = QFontMetrics(font).horizontalAdvance(self.view.primary or "")
        room = frame.lyric.width()
        if width <= room + 1:
            if self._marquee:
                self._marquee = 0.0
                self.update()
            return
        if self._marquee_hold > 0:
            self._marquee_hold = max(0.0, self._marquee_hold - seconds)
            return
        self._marquee += seconds * 34
        limit = width - room + 28
        if self._marquee > limit:
            self._marquee = 0.0
            self._marquee_hold = 1.2
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        self.apply_effects()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        frame = self._build_frame()
        self.frame = frame
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if self.embedded:
            self._paint_embedded(painter, frame)
            painter.end()
            return
        self._paint_shadow(painter, frame.card)
        self._paint_card(painter, frame.card)
        self._paint_header(painter, frame)
        self._paint_lyric(painter, frame)
        if frame.translation is not None:
            self._paint_secondary(
                painter,
                frame.translation,
                self.view.translation,
                0.95,
                self.settings.accent_color,
            )
        if frame.next_line is not None:
            self._paint_secondary(
                painter,
                frame.next_line,
                self.view.next_line,
                0.45 + 0.4 * frame.header_opacity,
            )
        if frame.note is not None and self.view.note:
            self._paint_secondary(painter, frame.note, self.view.note, frame.header_opacity)
        if frame.progress is not None and self.view.progress is not None:
            self._paint_progress(painter, frame.progress, self.view.progress, frame.header_opacity)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.settings.click_through:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if self.embedded:
                return
            self._dragging = True
            self._drag_anchor = event.globalPosition().toPoint()
            self._drag_origin = self.pos()
        elif event.button() == Qt.MouseButton.RightButton:
            self._menu.popup(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if not self._dragging or self.settings.click_through:
            return
        delta = event.globalPosition().toPoint() - self._drag_anchor
        self.move(self._drag_origin + delta)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.dragged.emit()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.button() == Qt.MouseButton.LeftButton and not self.settings.click_through:
            self.reset_offset.emit()

    def _build_menu(self) -> None:
        self._menu.addAction("设置…", self.request_settings.emit)
        self._menu.addAction("手动搜索歌词…", self.request_search.emit)
        self._menu.addAction("重新匹配歌词", self.request_rematch.emit)
        self._menu.addSeparator()
        self._menu.addAction("隐藏歌词条", self.request_hide.emit)
        self._menu.addAction("退出", self.request_quit.emit)

    def _poll_hover(self) -> None:
        if not self.isVisible() or self._menu.isVisible():
            return
        inside = self._card_global_rect().contains(QCursor.pos())
        if inside == self._hover:
            return
        self._hover = inside
        self.hovered.emit(inside)
        if not self.embedded:
            self._animate_to(1.0 if inside else 0.0)

    def _animate_to(self, target: float) -> None:
        if abs(self._reveal - target) < 0.01 and self._anim.state() != QVariantAnimation.State.Running:
            return
        self._anim.stop()
        self._anim.setStartValue(float(self._reveal))
        self._anim.setEndValue(float(target))
        self._anim.start()

    def _set_reveal(self, value) -> None:
        self._reveal = float(value)
        self.layout_changed.emit()
        self.update()

    def _card_global_rect(self) -> QRect:
        origin = self.mapToGlobal(self.frame.card.topLeft().toPoint())
        return QRect(origin, self.frame.card.size().toSize())

    def _build_frame(self) -> Frame:
        settings = self.settings
        view = self.view
        reveal = self._reveal
        lyric_font = make_font(settings)
        small_font = make_font(settings, max(11, settings.font_size - 3), "normal")
        metrics_l = QFontMetrics(lyric_font)
        metrics_s = QFontMetrics(small_font)
        primary = view.primary or " "
        primary_w = metrics_l.horizontalAdvance(primary)
        if self.embedded:
            return self._embedded_frame()
        show_translation_always = bool(settings.always_show_translation and view.translation)
        show_translation_hover = bool(settings.hover_translation and view.translation and not settings.always_show_translation)
        translation_w = metrics_s.horizontalAdvance(view.translation) if view.translation else 0
        inner_cap = max(80, settings.max_width - settings.padding_x * 2)
        collapsed_text_w = min(max(primary_w, translation_w if show_translation_always else 0), inner_cap)
        collapsed_w = float(collapsed_text_w + settings.padding_x * 2)
        collapsed_h = float(settings.padding_y * 2 + metrics_l.height())
        if show_translation_always:
            collapsed_h += 3 + metrics_s.height()

        subtitle = _join_meta(
            view.artist if settings.hover_artist else "",
            view.album if settings.hover_album else "",
        )
        header_text_h = 0
        if settings.hover_title and view.title:
            header_text_h += metrics_l.height()
        if subtitle:
            header_text_h += (4 if header_text_h else 0) + metrics_s.height()
        if view.note and (settings.hover_title or settings.hover_artist or settings.hover_album or settings.hover_cover):
            header_text_h += (4 if header_text_h else 0) + metrics_s.height()
        cover_side = 56 if settings.hover_cover else 0
        header_h = max(cover_side, header_text_h)
        has_header = header_h > 0
        next_h = metrics_s.height() if settings.hover_next_line and view.next_line else 0
        hover_trans_h = metrics_s.height() if show_translation_hover else 0
        progress_block = 18 if settings.hover_progress and view.progress is not None else 0
        note_outside = bool(view.note) and not has_header
        pad_x = 16
        pad_y = 14
        title_w = metrics_l.horizontalAdvance(view.title) if settings.hover_title and view.title else 0
        sub_w = metrics_s.horizontalAdvance(subtitle) if subtitle else 0
        note_w = metrics_s.horizontalAdvance(view.note) if view.note else 0
        next_w = metrics_s.horizontalAdvance(view.next_line) if next_h else 0
        column_w = max(title_w, sub_w, note_w, 160 if has_header else 0)
        gap = 12 if cover_side and column_w else 0
        header_w = cover_side + gap + (column_w if (settings.hover_title or subtitle or view.note) else 0)
        lyric_w = max(primary_w, translation_w if (show_translation_always or show_translation_hover) else 0, next_w)
        expanded_inner = min(max(header_w, lyric_w, 280 if has_header else 0), settings.max_width - pad_x * 2)
        expanded_w = float(expanded_inner + pad_x * 2)
        expanded_h = float(pad_y)
        if has_header:
            expanded_h += header_h + 12
        expanded_h += metrics_l.height()
        if show_translation_always:
            expanded_h += 3 + metrics_s.height()
        if hover_trans_h:
            expanded_h += 4 + hover_trans_h
        if next_h:
            expanded_h += 4 + next_h
        if note_outside:
            expanded_h += 4 + metrics_s.height()
        if progress_block:
            expanded_h += progress_block
        expanded_h += pad_y
        if not (has_header or next_h or hover_trans_h or progress_block or note_outside):
            expanded_w, expanded_h = collapsed_w, collapsed_h

        card_w = collapsed_w + (expanded_w - collapsed_w) * reveal
        card_h = collapsed_h + (expanded_h - collapsed_h) * reveal
        card = QRectF(SHADOW, SHADOW, card_w, card_h)
        left = card.x() + settings.padding_x * (1 - reveal) + pad_x * reveal
        content_w = max(20.0, card_w - (settings.padding_x * (1 - reveal) + pad_x * reveal) * 2)

        collapsed_block = metrics_l.height() + (3 + metrics_s.height() if show_translation_always else 0)
        collapsed_lyric_y = card.y() + (collapsed_h - collapsed_block) / 2
        expanded_lyric_y = card.y() + pad_y + (header_h + 12 if has_header else 0)
        lyric_y = collapsed_lyric_y + (expanded_lyric_y - collapsed_lyric_y) * reveal
        lyric = QRectF(left, lyric_y, content_w, metrics_l.height())

        translation = None
        cursor = lyric.bottom()
        if show_translation_always or (show_translation_hover and reveal > 0.05):
            translation = QRectF(left, cursor + 3, content_w, metrics_s.height())
            cursor = translation.bottom()
        next_rect = None
        if next_h and reveal > 0.05:
            next_rect = QRectF(left, cursor + 4, content_w, metrics_s.height())
            cursor = next_rect.bottom()
        note_rect = None
        if note_outside and reveal > 0.05:
            note_rect = QRectF(left, cursor + 4, content_w, metrics_s.height())

        cover = title = subtitle_rect = None
        if has_header and reveal > 0.02:
            top = card.y() + pad_y
            text_left = left
            if cover_side:
                cover = QRectF(left, top, cover_side, cover_side)
                text_left = left + cover_side + gap
            text_w = max(10.0, card.right() - pad_x - text_left)
            text_top = top
            if cover_side and header_text_h < cover_side:
                text_top = top + (cover_side - header_text_h) / 2
            if settings.hover_title and view.title:
                title = QRectF(text_left, text_top, text_w, metrics_l.height())
                text_top = title.bottom() + 4
            if subtitle:
                subtitle_rect = QRectF(text_left, text_top, text_w, metrics_s.height())
                text_top = subtitle_rect.bottom() + 4
            if view.note and not note_outside:
                note_rect = QRectF(text_left, text_top, text_w, metrics_s.height())

        progress = None
        if progress_block and reveal > 0.2:
            progress = QRectF(card.x() + pad_x, card.bottom() - pad_y - 3, card_w - pad_x * 2, 3)

        return Frame(
            card=card,
            lyric=lyric,
            translation=translation,
            next_line=next_rect,
            note=note_rect,
            cover=cover,
            title=title,
            subtitle=subtitle_rect,
            progress=progress,
            center_lyric=reveal < 0.45,
            subtitle_text=subtitle,
            header_opacity=reveal,
        )

    def _paint_shadow(self, painter: QPainter, card: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(8, 0, -1):
            alpha = 7 + (8 - index)
            shade = QColor(48, 68, 84, alpha)
            spread = QRectF(card).adjusted(-index * 0.55, index * 0.15, index * 0.55, index * 0.7)
            painter.setBrush(shade)
            radius = self.settings.corner_radius + index
            painter.drawRoundedRect(spread, radius, radius)

    def _paint_card(self, painter: QPainter, card: QRectF) -> None:
        radius = float(self.settings.corner_radius)
        path = QPainterPath()
        path.addRoundedRect(card, radius, radius)
        fill = color(self.settings.background_color, self.settings.background_opacity)
        painter.fillPath(path, fill)
        sheen = QLinearGradient(card.topLeft(), card.bottomLeft())
        sheen.setColorAt(0.0, QColor(255, 255, 255, 150))
        sheen.setColorAt(0.42, QColor(255, 255, 255, 20))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, sheen)
        border = QColor(255, 255, 255, int(255 * self.settings.border_opacity))
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        hairline = QColor(150, 172, 186, 50)
        painter.setPen(QPen(hairline, 1.0))
        painter.drawRoundedRect(card.adjusted(1.4, 1.4, -1.4, -1.4), max(0, radius - 1), max(0, radius - 1))

    def _paint_header(self, painter: QPainter, frame: Frame) -> None:
        opacity = frame.header_opacity
        if opacity <= 0.02:
            return
        painter.save()
        painter.setOpacity(opacity)
        if frame.cover is not None:
            cover = self._cover_pixmap(frame.cover)
            painter.drawPixmap(frame.cover.topLeft(), cover)
        if frame.title is not None:
            painter.setFont(make_font(self.settings, weight="semibold"))
            painter.setPen(color(self.settings.text_color))
            painter.drawText(
                frame.title,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                _elide(painter.font(), self.view.title, frame.title.width()),
            )
        if frame.subtitle is not None and frame.subtitle_text:
            painter.setFont(make_font(self.settings, max(11, self.settings.font_size - 3), "normal"))
            painter.setPen(color(self.settings.secondary_color))
            painter.drawText(
                frame.subtitle,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                _elide(painter.font(), frame.subtitle_text, frame.subtitle.width()),
            )
        painter.restore()

    def _paint_lyric(self, painter: QPainter, frame: Frame, color_override=None) -> None:
        text = self.view.primary or ""
        if not text:
            return
        font = make_font(self.settings)
        metrics_l = QFontMetrics(font)
        painter.save()
        painter.setFont(font)
        painter.setClipRect(frame.lyric.adjusted(-2, -4, 2, 4))
        ink = color_override or color(self.settings.secondary_color if self.view.primary_dim else self.settings.text_color)
        painter.setPen(ink)
        text_w = metrics_l.horizontalAdvance(text)
        if text_w <= frame.lyric.width():
            if frame.center_lyric:
                x = frame.lyric.x() + (frame.lyric.width() - text_w) / 2
            else:
                x = frame.lyric.x()
        else:
            x = frame.lyric.x() - self._marquee
        baseline = frame.lyric.y() + metrics_l.ascent()
        painter.drawText(QPointF(x, baseline), text)
        painter.restore()

    def _paint_secondary(
        self,
        painter: QPainter,
        rect: QRectF,
        text: str,
        opacity: float,
        ink: str | None = None,
    ) -> None:
        if not text or opacity <= 0.02:
            return
        painter.save()
        painter.setOpacity(max(0.0, min(1.0, opacity)))
        font = make_font(self.settings, max(11, self.settings.font_size - 3), "normal")
        painter.setFont(font)
        painter.setPen(color(ink or self.settings.secondary_color))
        painter.drawText(
            rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            _elide(font, text, rect.width()),
        )
        painter.restore()

    def _paint_progress(self, painter: QPainter, rect: QRectF, progress: float, opacity: float) -> None:
        painter.save()
        painter.setOpacity(max(0.0, min(1.0, opacity)))
        painter.setPen(Qt.PenStyle.NoPen)
        track = color(self.settings.text_color, 0.10)
        painter.setBrush(track)
        painter.drawRoundedRect(rect, 1.5, 1.5)
        fill = QRectF(rect)
        fill.setWidth(max(0.0, rect.width() * max(0.0, min(1.0, progress))))
        painter.setBrush(color(self.settings.accent_color))
        painter.drawRoundedRect(fill, 1.5, 1.5)
        painter.restore()

    def cover_pixmap(self) -> QPixmap:
        key = self.view.cover_key or self.view.cover_url or ""
        return self._covers.get(key, QPixmap())

    def has_cover(self, key: str | None = None) -> bool:
        token = key or self.view.cover_key or self.view.cover_url or ""
        pixmap = self._covers.get(token)
        return pixmap is not None and not pixmap.isNull()

    def _cover_pixmap(self, rect: QRectF) -> QPixmap:

        size = max(1, int(rect.width()))
        source = self._covers.get(self.view.cover_key)
        letter = (self.view.title or self.view.primary or "乐")[:1]
        dpr = self.devicePixelRatioF()
        pixels = max(1, int(round(size * dpr)))
        canvas = QPixmap(pixels, pixels)
        canvas.setDevicePixelRatio(dpr)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size, size), 8, 8)
        painter.setClipPath(path)
        if source is not None and not source.isNull():
            scaled = source.scaled(
                pixels,
                pixels,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(dpr)
            painter.drawPixmap(
                int((size - scaled.width() / dpr) / 2),
                int((size - scaled.height() / dpr) / 2),
                scaled,
            )
        else:
            gradient = QLinearGradient(0, 0, size, size)
            gradient.setColorAt(0.0, QColor("#D7E7F3"))
            gradient.setColorAt(1.0, QColor("#F6E6D6"))
            painter.fillRect(0, 0, size, size, gradient)
            painter.setPen(color(self.settings.text_color))
            painter.setFont(make_font(self.settings, 20, "semibold"))
            painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, letter)
        painter.end()
        return canvas


    def _embedded_two_lines(self) -> bool:
        return should_show_next(self.view.primary, self.view.next_line)

    def _embedded_font(self, size: int | None = None) -> QFont:
        # Same family and DemiBold as before; pixel size comes from the
        # user's 字号, then shrinks if it would overflow the taskbar.
        preferred = size if size is not None else int(self.settings.font_size)
        return lens_font(preferred, QFont.Weight.DemiBold, self.settings.font_family)

    def _fitted_embedded_metrics(self) -> tuple[QFont, int]:
        height = max(24, int(self.taskbar_height))
        two = self._embedded_two_lines()

        def line_height(size: int) -> int:
            return int(QFontMetrics(self._embedded_font(size)).height())

        size, gap = fit_chip_layout(
            height,
            two,
            line_height,
            preferred_size=int(self.settings.font_size),
            preferred_gap=int(self.settings.line_spacing),
        )
        return self._embedded_font(size), gap

    def _fitted_embedded_font(self) -> QFont:
        font, _gap = self._fitted_embedded_metrics()
        return font

    def _embedded_frame(self) -> Frame:
        # Never grow taller than the taskbar itself.
        height = max(24, int(self.taskbar_height))
        two = self._embedded_two_lines()
        font, gap = self._fitted_embedded_metrics()
        metrics = QFontMetrics(font)
        line_h = int(metrics.height())
        primary = self.view.primary or " "
        next_text = (self.view.next_line or "").strip() if two else ""
        text_w = metrics.horizontalAdvance(primary)
        if next_text:
            text_w = max(text_w, metrics.horizontalAdvance(next_text))
        width = min(max(80, self.settings.max_width), text_w + PAD_X * 2)
        card = QRectF(0, 0, float(width), float(height))
        lyric_box, next_box = chip_line_rects(width, height, line_h, two, gap=gap)
        lyric = QRectF(*lyric_box)
        next_line = QRectF(*next_box) if next_box else None
        return Frame(
            card=card,
            lyric=lyric,
            translation=None,
            next_line=next_line,
            note=None,
            cover=None,
            title=None,
            subtitle=None,
            progress=None,
            center_lyric=False,
            subtitle_text="",
            header_opacity=0,
        )

    def _paint_embedded(self, painter: QPainter, frame: Frame) -> None:
        primary, upcoming = chip_ink_rgba(
            bool(self.settings.text_color_auto),
            self.settings.text_color,
            system_uses_light_theme(),
        )
        text_color = QColor(*primary)
        next_color = QColor(*upcoming)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 0))
        painter.drawRect(self.rect())
        font = self._fitted_embedded_font()
        self._paint_embedded_line(
            painter,
            font,
            frame.lyric,
            self.view.primary or "",
            text_color,
            marquee=True,
        )
        if frame.next_line is not None:
            self._paint_embedded_line(
                painter,
                font,
                frame.next_line,
                self.view.next_line or "",
                next_color,
                marquee=False,
            )

    def _paint_embedded_line(
        self,
        painter: QPainter,
        font: QFont,
        rect: QRectF,
        text: str,
        ink: QColor,
        *,
        marquee: bool,
    ) -> None:
        if not text or rect.isNull():
            return
        metrics = QFontMetrics(font)
        painter.save()
        painter.setFont(font)
        painter.setPen(ink)
        # Clip sideways for the marquee, but never crop caps or descenders;
        # those may use the gap between lines and the padding in the bar.
        painter.setClipRect(QRectF(rect.x() - 2, 0, rect.width() + 4, self.height()))
        text_w = metrics.horizontalAdvance(text)
        if text_w <= rect.width() or not marquee or not self.settings.marquee:
            drawn = text if text_w <= rect.width() else metrics.elidedText(
                text, Qt.TextElideMode.ElideRight, max(8, int(rect.width()))
            )
            x = rect.x()
        else:
            drawn = text
            x = rect.x() - self._marquee
        baseline = rect.y() + metrics.ascent()
        painter.drawText(QPointF(x, baseline), drawn)
        painter.restore()


def _join_meta(artist: str, album: str) -> str:
    parts = [part for part in (artist.strip(), album.strip()) if part]
    return " · ".join(parts)


def _elide(font, text: str, width: float) -> str:
    return QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, max(8, int(width)))
