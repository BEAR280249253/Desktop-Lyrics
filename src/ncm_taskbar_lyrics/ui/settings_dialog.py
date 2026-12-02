from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..chip_layout import MAX_GAP, MIN_GAP
from ..store import Settings, floating_controls_visible
from .lens import FONT_BODY, FONT_CAPTION, FONT_CONTROL, LensShadowHost, lens_font
from .settings_widgets import SettingsComboBox, SettingsFontComboBox, SettingsSlider, SettingsSpinBox
from .theme import SETTINGS_QSS, resolve_family


class SettingsDialog(QDialog):
    changed = Signal()
    quit_requested = Signal()

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self._ready = False
        self.setObjectName("lensSettings")
        self.setWindowTitle("歌词条设置")
        from .tray import build_icon

        self.setWindowIcon(build_icon())
        self.setModal(False)
        self.setMinimumWidth(500)
        self.resize(540, 760)
        self.setStyleSheet(SETTINGS_QSS)
        self.setFont(lens_font(FONT_CONTROL))

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 16)
        root.setSpacing(8)

        heading = QLabel("歌词条")
        heading.setObjectName("heading")
        heading.setFont(lens_font(22, QFont.Weight.DemiBold))
        lede = QLabel("平时只留一句歌词。鼠标移上去，再展开你勾选的信息。改动会立刻生效。")
        lede.setObjectName("lede")
        lede.setFont(lens_font(FONT_CONTROL))
        lede.setWordWrap(True)
        root.addWidget(heading)
        root.addWidget(lede)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll.setMinimumHeight(280)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 4, 12, 4)
        body_layout.setSpacing(4)

        appearance = self._card("外观")
        self.font_box = SettingsFontComboBox()
        self.font_box.setCurrentFont(self.font_box.font())
        self.font_box.setCurrentFont(self._font(settings.font_family))
        self._row(appearance, "字体", self.font_box)
        self.size_slider, self.size_label = self._slider(11, 32, settings.font_size, "字号")
        self._size_row = self._row(appearance, "字号", self._slider_row(self.size_slider, self.size_label))
        self.line_spacing_slider, self.line_spacing_label = self._slider(
            MIN_GAP, MAX_GAP, settings.line_spacing, "行间距"
        )
        self._line_spacing_row = self._row(
            appearance, "行间距", self._slider_row(self.line_spacing_slider, self.line_spacing_label)
        )
        self.custom_chip_color = QCheckBox("自定义颜色")
        self.custom_chip_color.setChecked(not settings.text_color_auto)
        chip_swatch = self._color_button(settings.text_color)
        self.chip_color = chip_swatch.button
        chip_holder = QWidget()
        chip_layout = QHBoxLayout(chip_holder)
        chip_layout.setContentsMargins(0, 0, 0, 0)
        chip_layout.setSpacing(12)
        chip_layout.addWidget(self.custom_chip_color, 1)
        chip_layout.addWidget(chip_swatch)
        self._chip_color_row = self._row(appearance, "歌词颜色", chip_holder)
        self.chip_color_hint = QLabel("关闭后，颜色会跟随系统浅色或深色任务栏。")
        self.chip_color_hint.setObjectName("hint")
        self.chip_color_hint.setWordWrap(True)
        appearance.layout().addWidget(self.chip_color_hint)
        self.weight_box = SettingsComboBox()
        self.weight_box.addItem("常规", "normal")
        self.weight_box.addItem("适中", "medium")
        self.weight_box.addItem("稍粗", "semibold")
        self._select(self.weight_box, settings.font_weight)
        self._weight_row = self._row(appearance, "字重", self.weight_box)
        self.spacing_slider, self.spacing_label = self._slider(-10, 40, int(settings.letter_spacing * 10), "字距")
        self._spacing_row = self._row(appearance, "字距", self._slider_row(self.spacing_slider, self.spacing_label))
        text_swatch = self._color_button(settings.text_color)
        secondary_swatch = self._color_button(settings.secondary_color)
        accent_swatch = self._color_button(settings.accent_color)
        background_swatch = self._color_button(settings.background_color)
        self.text_color = text_swatch.button
        self.secondary_color = secondary_swatch.button
        self.accent_color = accent_swatch.button
        self.background_color = background_swatch.button
        self._text_color_row = self._row(appearance, "歌词颜色", text_swatch)
        self._secondary_color_row = self._row(appearance, "次要文字", secondary_swatch)
        self._accent_color_row = self._row(appearance, "进度颜色", accent_swatch)
        self._background_color_row = self._row(appearance, "背景颜色", background_swatch)
        self.opacity_slider, self.opacity_label = self._slider(
            20, 100, int(settings.background_opacity * 100), "不透明度"
        )
        self._opacity_row = self._row(appearance, "不透明度", self._slider_row(self.opacity_slider, self.opacity_label))
        self.radius_slider, self.radius_label = self._slider(0, 28, settings.corner_radius, "圆角")
        self._radius_row = self._row(appearance, "圆角", self._slider_row(self.radius_slider, self.radius_label))
        self.pad_slider, self.pad_label = self._slider(8, 40, settings.padding_x, "左右边距")
        self._pad_row = self._row(appearance, "左右边距", self._slider_row(self.pad_slider, self.pad_label))
        self.width_slider, self.width_label = self._slider(240, 1000, settings.max_width, "最大宽度")
        self._row(appearance, "最大宽度", self._slider_row(self.width_slider, self.width_label))
        self.blur_box = SettingsComboBox()
        self.blur_box.addItem("亚克力", "acrylic")
        self.blur_box.addItem("云母", "mica")
        self.blur_box.addItem("纯色半透明", "solid")
        self._select(self.blur_box, settings.blur)
        self._blur_row = self._row(appearance, "磨砂", self.blur_box)
        self.blur_hint = QLabel("亚克力和云母只在 Windows 10/11 上生效。其他情况使用半透明底色。")
        self.blur_hint.setObjectName("hint")
        self.blur_hint.setWordWrap(True)
        appearance.layout().addWidget(self.blur_hint)
        body_layout.addWidget(self._wrap(appearance))

        position = self._card("位置")
        self.align_box = SettingsComboBox()
        self.align_box.addItem("居中", "center")
        self.align_box.addItem("靠左", "left")
        self.align_box.addItem("靠右", "right")
        self._select(self.align_box, settings.horizontal_align)
        self._row(position, "对齐", self.align_box)
        self.margin_slider, self.margin_label = self._slider(0, 48, settings.margin, "间距")
        self._margin_row = self._row(position, "与任务栏间距", self._slider_row(self.margin_slider, self.margin_label))
        self.offset_x = self._spin(-4000, 4000, settings.offset_x)
        self.offset_y = self._spin(-4000, 4000, settings.offset_y)
        self._row(position, "水平偏移", self.offset_x)
        self._offset_y_row = self._row(position, "垂直偏移", self.offset_y)
        self.drag_hint = QLabel("也可以直接拖动歌词条。双击歌词条会回到默认位置。")
        self.drag_hint.setObjectName("hint")
        self.drag_hint.setWordWrap(True)
        position.layout().addWidget(self.drag_hint)
        self.click_through = QCheckBox("点击穿透（穿透后不能拖动，用托盘菜单打开设置）")
        self.click_through.setChecked(settings.click_through)
        position.layout().addWidget(self.click_through)
        body_layout.addWidget(self._wrap(position))

        hover = self._card("悬停时显示")
        self.hover_cover = QCheckBox("封面")
        self.hover_title = QCheckBox("歌名")
        self.hover_artist = QCheckBox("歌手")
        self.hover_album = QCheckBox("专辑")
        self.hover_progress = QCheckBox("进度")
        self.hover_next = QCheckBox("浮层里的下一句")
        self.hover_translation = QCheckBox("翻译")
        for box, value in (
            (self.hover_cover, settings.hover_cover),
            (self.hover_title, settings.hover_title),
            (self.hover_artist, settings.hover_artist),
            (self.hover_album, settings.hover_album),
            (self.hover_progress, settings.hover_progress),
            (self.hover_next, settings.hover_next_line),
            (self.hover_translation, settings.hover_translation),
        ):
            box.setChecked(value)
            hover.layout().addWidget(box)
        body_layout.addWidget(self._wrap(hover))

        lyrics = self._card("歌词")
        self.offset_ms = self._spin(-10000, 10000, settings.lyric_offset_ms)
        self.offset_ms.setSingleStep(100)
        self._row(lyrics, "提前毫秒", self.offset_ms)
        offset_hint = QLabel("正数让歌词更早出现，负数让歌词更晚出现。")
        offset_hint.setObjectName("hint")
        offset_hint.setWordWrap(True)
        lyrics.layout().addWidget(offset_hint)
        self.always_translation = QCheckBox("平时也显示翻译")
        self.always_translation.setChecked(settings.always_show_translation)
        self.skip_credits = QCheckBox("跳过作词、作曲这类信息行")
        self.skip_credits.setChecked(settings.skip_credits)
        self.marquee = QCheckBox("一句太长时横向滚动")
        self.marquee.setChecked(settings.marquee)
        self.intro_box = SettingsComboBox()
        self.intro_box.addItem("前奏时显示歌名", "title")
        self.intro_box.addItem("前奏时先隐藏", "hide")
        self._select(self.intro_box, settings.intro_display)
        for widget in (self.always_translation, self.skip_credits, self.marquee):
            lyrics.layout().addWidget(widget)
        self._row(lyrics, "第一句之前", self.intro_box)
        body_layout.addWidget(self._wrap(lyrics))

        behavior = self._card("播放与行为")
        self.idle_box = SettingsComboBox()
        self.idle_box.addItem("隐藏", "hide")
        self.idle_box.addItem("显示「未在播放」", "hint")
        self._select(self.idle_box, settings.idle_behavior)
        self.paused_box = SettingsComboBox()
        self.paused_box.addItem("继续显示当前句", "keep")
        self.paused_box.addItem("隐藏", "hide")
        self._select(self.paused_box, settings.paused_behavior)
        self._row(behavior, "没有播放时", self.idle_box)
        self._row(behavior, "暂停时", self.paused_box)
        self.only_netease = QCheckBox("只跟随网易云音乐")
        self.only_netease.setChecked(settings.only_netease)
        behavior.layout().addWidget(self.only_netease)
        self.patterns = self._line(settings.source_patterns)
        self._row(behavior, "音源关键字", self.patterns)
        pattern_hint = QLabel("用逗号分隔，匹配系统媒体会话的程序名。例如 cloudmusic, netease。")
        pattern_hint.setObjectName("hint")
        pattern_hint.setWordWrap(True)
        behavior.layout().addWidget(pattern_hint)
        self.startup = QCheckBox("登录 Windows 后自动启动")
        self.startup.setChecked(settings.launch_on_startup)
        behavior.layout().addWidget(self.startup)
        self.launch_with_netease = QCheckBox("随网易云音乐一起启动")
        self.launch_with_netease.setChecked(settings.launch_with_netease)
        behavior.layout().addWidget(self.launch_with_netease)
        netease_hint = QLabel("登录后先在后台安静等待，打开网易云后再启动歌词；关掉网易云后歌词会一起退出，下次打开网易云还会再启动。")
        netease_hint.setObjectName("hint")
        netease_hint.setWordWrap(True)
        behavior.layout().addWidget(netease_hint)
        body_layout.addWidget(self._wrap(behavior))
        body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(12, 8, 12, 4)
        buttons.setSpacing(12)
        reset = QPushButton("恢复默认")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.clicked.connect(self._reset)
        leave = QPushButton("退出程序")
        leave.setCursor(Qt.CursorShape.PointingHandCursor)
        leave.clicked.connect(self.quit_requested.emit)
        close = QPushButton("关闭")
        close.setObjectName("primary")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.close)
        buttons.addWidget(reset)
        buttons.addWidget(leave)
        buttons.addStretch(1)
        buttons.addWidget(close)
        root.addLayout(buttons)

        self._wire()
        self._ready = True
        self._refresh_labels()
        self._sync_mode_widgets()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            from ..win_shell import apply_native_icon

            apply_native_icon(self)
        except Exception:
            pass

    def sync_offsets(self) -> None:
        self._ready = False
        self.offset_x.setValue(self.settings.offset_x)
        self.offset_y.setValue(self.settings.offset_y)
        self._ready = True

    def _reset(self) -> None:
        startup = self.settings.launch_on_startup
        with_netease = self.settings.launch_with_netease
        fresh = Settings()
        fresh.launch_on_startup = startup
        fresh.launch_with_netease = with_netease
        self.settings.update(fresh.to_dict())
        self.settings.launch_on_startup = startup
        self.settings.launch_with_netease = with_netease
        self._ready = False
        self._load_widgets()
        self._ready = True
        self.changed.emit()

    def _load_widgets(self) -> None:
        settings = self.settings
        self.font_box.setCurrentFont(self._font(settings.font_family))
        self.size_slider.setValue(settings.font_size)
        self.line_spacing_slider.setValue(settings.line_spacing)
        self._select(self.weight_box, settings.font_weight)
        self.spacing_slider.setValue(int(settings.letter_spacing * 10))
        self._paint_color(self.text_color, settings.text_color)
        self._paint_color(self.chip_color, settings.text_color)
        self.custom_chip_color.setChecked(not settings.text_color_auto)
        self._paint_color(self.secondary_color, settings.secondary_color)
        self._paint_color(self.accent_color, settings.accent_color)
        self._paint_color(self.background_color, settings.background_color)
        self.opacity_slider.setValue(int(settings.background_opacity * 100))
        self.radius_slider.setValue(settings.corner_radius)
        self.pad_slider.setValue(settings.padding_x)
        self.width_slider.setValue(settings.max_width)
        self._select(self.blur_box, settings.blur)
        self._select(self.align_box, settings.horizontal_align)
        self.margin_slider.setValue(settings.margin)
        self.offset_x.setValue(settings.offset_x)
        self.offset_y.setValue(settings.offset_y)
        self.click_through.setChecked(settings.click_through)
        self.hover_cover.setChecked(settings.hover_cover)
        self.hover_title.setChecked(settings.hover_title)
        self.hover_artist.setChecked(settings.hover_artist)
        self.hover_album.setChecked(settings.hover_album)
        self.hover_progress.setChecked(settings.hover_progress)
        self.hover_next.setChecked(settings.hover_next_line)
        self.hover_translation.setChecked(settings.hover_translation)
        self.offset_ms.setValue(settings.lyric_offset_ms)
        self.always_translation.setChecked(settings.always_show_translation)
        self.skip_credits.setChecked(settings.skip_credits)
        self.marquee.setChecked(settings.marquee)
        self._select(self.intro_box, settings.intro_display)
        self._select(self.idle_box, settings.idle_behavior)
        self._select(self.paused_box, settings.paused_behavior)
        self.only_netease.setChecked(settings.only_netease)
        self.patterns.setText(settings.source_patterns)
        self.startup.setChecked(settings.launch_on_startup)
        self.launch_with_netease.setChecked(settings.launch_with_netease)
        self._refresh_labels()
        self._sync_mode_widgets()

    def _wire(self) -> None:
        self.font_box.activated.connect(self._touch_font)
        for slider in (
            self.size_slider,
            self.line_spacing_slider,
            self.spacing_slider,
            self.opacity_slider,
            self.radius_slider,
            self.pad_slider,
            self.width_slider,
            self.margin_slider,
        ):
            slider.valueChanged.connect(lambda _value: self._apply())
        for box in (
            self.weight_box,
            self.blur_box,
            self.align_box,
            self.intro_box,
            self.idle_box,
            self.paused_box,
        ):
            box.currentIndexChanged.connect(lambda _index: self._apply())
        for spin in (self.offset_x, self.offset_y, self.offset_ms):
            spin.valueChanged.connect(lambda _value: self._apply())
        self.patterns.textChanged.connect(lambda _text: self._apply())
        for check in (
            self.click_through,
            self.hover_cover,
            self.hover_title,
            self.hover_artist,
            self.hover_album,
            self.hover_progress,
            self.hover_next,
            self.hover_translation,
            self.always_translation,
            self.skip_credits,
            self.marquee,
            self.only_netease,
            self.startup,
            self.launch_with_netease,
            self.custom_chip_color,
        ):
            check.toggled.connect(lambda _checked: self._apply())

    def _touch_font(self, _index: int = 0) -> None:
        self._font_touched = True
        self._apply()

    def _apply(self) -> None:
        if not self._ready:
            return
        settings = self.settings
        if getattr(self, "_font_touched", False):
            settings.font_family = self.font_box.currentFont().family()
        settings.font_size = self.size_slider.value()
        settings.line_spacing = self.line_spacing_slider.value()
        settings.font_weight = self.weight_box.currentData()
        settings.letter_spacing = self.spacing_slider.value() / 10
        settings.background_opacity = self.opacity_slider.value() / 100
        settings.corner_radius = self.radius_slider.value()
        settings.padding_x = self.pad_slider.value()
        settings.max_width = self.width_slider.value()
        settings.blur = self.blur_box.currentData()
        settings.dock = "taskbar"
        settings.horizontal_align = self.align_box.currentData()
        settings.margin = self.margin_slider.value()
        settings.offset_x = self.offset_x.value()
        settings.offset_y = self.offset_y.value()
        settings.click_through = self.click_through.isChecked()
        settings.hover_cover = self.hover_cover.isChecked()
        settings.hover_title = self.hover_title.isChecked()
        settings.hover_artist = self.hover_artist.isChecked()
        settings.hover_album = self.hover_album.isChecked()
        settings.hover_progress = self.hover_progress.isChecked()
        settings.hover_next_line = self.hover_next.isChecked()
        settings.hover_translation = self.hover_translation.isChecked()
        settings.lyric_offset_ms = self.offset_ms.value()
        settings.always_show_translation = self.always_translation.isChecked()
        settings.skip_credits = self.skip_credits.isChecked()
        settings.marquee = self.marquee.isChecked()
        settings.intro_display = self.intro_box.currentData()
        settings.idle_behavior = self.idle_box.currentData()
        settings.paused_behavior = self.paused_box.currentData()
        settings.only_netease = self.only_netease.isChecked()
        settings.source_patterns = self.patterns.text().strip() or "cloudmusic, netease, 163music"
        settings.launch_on_startup = self.startup.isChecked()
        settings.launch_with_netease = self.launch_with_netease.isChecked()
        settings.text_color_auto = not self.custom_chip_color.isChecked()
        settings.clamped()
        self._refresh_labels()
        self._sync_mode_widgets()
        self.changed.emit()

    def _refresh_labels(self) -> None:
        self.size_label.setText(str(self.size_slider.value()))
        self.line_spacing_label.setText(str(self.line_spacing_slider.value()))
        self.spacing_label.setText(f"{self.spacing_slider.value() / 10:.1f}")
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")
        self.radius_label.setText(str(self.radius_slider.value()))
        self.pad_label.setText(str(self.pad_slider.value()))
        self.width_label.setText(str(self.width_slider.value()))
        self.margin_label.setText(str(self.margin_slider.value()))

    def _card(self, title: str) -> QWidget:
        card = QWidget()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        label = QLabel(title)
        label.setObjectName("section")
        label.setFont(lens_font(FONT_BODY, QFont.Weight.DemiBold))
        layout.addWidget(label)
        return card

    def _wrap(self, card: QWidget) -> QWidget:
        return LensShadowHost(card)

    def _sync_mode_widgets(self) -> None:
        floating = floating_controls_visible(self.settings.dock)
        for widget in self._floating_widgets():
            widget.setVisible(floating)
        self._chip_color_row.setVisible(not floating)
        self.chip_color_hint.setVisible(not floating)
        self._line_spacing_row.setVisible(not floating)
        self._sync_chip_color_enabled()

    def _sync_chip_color_enabled(self) -> None:
        self.chip_color.setEnabled(self.custom_chip_color.isChecked())

    def _floating_widgets(self) -> list[QWidget]:
        return [
            self._weight_row,
            self._spacing_row,
            self._text_color_row,
            self._secondary_color_row,
            self._accent_color_row,
            self._background_color_row,
            self._opacity_row,
            self._radius_row,
            self._pad_row,
            self._blur_row,
            self.blur_hint,
            self._margin_row,
            self._offset_y_row,
            self.drag_hint,
            self.click_through,
            self.always_translation,
        ]

    def _row(self, card: QWidget, label: str, widget: QWidget) -> QWidget:
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        name = QLabel(label)
        name.setMinimumWidth(96)
        name.setFont(lens_font(FONT_CONTROL))
        row.addWidget(name)
        row.addWidget(widget, 1)
        card.layout().addWidget(holder)
        return holder

    def _slider(self, low: int, high: int, value: int, name: str) -> tuple[QSlider, QLabel]:
        slider = SettingsSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setValue(value)
        slider.setAccessibleName(name)
        label = QLabel(str(value))
        label.setMinimumWidth(44)
        label.setFont(lens_font(FONT_CAPTION))
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return slider, label

    def _slider_row(self, slider: QSlider, label: QLabel) -> QWidget:
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(slider, 1)
        layout.addWidget(label)
        return holder

    def _spin(self, low: int, high: int, value: int) -> SettingsSpinBox:
        spin = SettingsSpinBox()
        spin.setRange(low, high)
        spin.setValue(value)
        return spin

    def _line(self, value: str):
        from PySide6.QtWidgets import QLineEdit

        edit = QLineEdit(value)
        return edit

    def _color_button(self, value: str) -> QWidget:
        button = QPushButton()
        button.setFixedSize(56, 32)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._paint_color(button, value)
        button.clicked.connect(lambda _checked=False, btn=button: self._choose_color(btn))
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        layout.addWidget(button)
        holder.button = button  # type: ignore[attr-defined]
        return holder

    def _choose_color(self, button: QPushButton) -> None:
        from PySide6.QtGui import QColor
        from PySide6.QtWidgets import QColorDialog

        current = QColor(button.property("color") or "#2A3138")
        chosen = QColorDialog.getColor(current, self, "选择颜色")
        if not chosen.isValid():
            return
        self._paint_color(button, chosen.name().upper())
        self._apply()

    def _paint_color(self, button: QPushButton, value: str) -> None:
        button.setProperty("color", value)
        button.setStyleSheet(
            "QPushButton {"
            f"background: {value}; border: 1px solid rgba(33,53,82,0.12); border-radius: 14px;"
            "min-height: 32px; min-width: 56px; padding: 0;"
            "}"
        )
        if button is self.text_color if hasattr(self, "text_color") else False:
            self.settings.text_color = value
        mapping = {
            getattr(self, "text_color", None): "text_color",
            getattr(self, "chip_color", None): "text_color",
            getattr(self, "secondary_color", None): "secondary_color",
            getattr(self, "accent_color", None): "accent_color",
            getattr(self, "background_color", None): "background_color",
        }
        key = mapping.get(button)
        if key:
            setattr(self.settings, key, value)
        if key == "text_color":
            for other in (getattr(self, "text_color", None), getattr(self, "chip_color", None)):
                if other is not None and other is not button:
                    other.setProperty("color", value)
                    other.setStyleSheet(button.styleSheet())

    def _select(self, box: QComboBox, value: str) -> None:
        index = box.findData(value)
        if index >= 0:
            box.setCurrentIndex(index)

    def _font(self, family: str):
        from PySide6.QtGui import QFont

        return QFont(resolve_family(family))
