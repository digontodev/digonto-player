"""Digonto Player - video and music player. Qt Multimedia (PySide6) only: no other player is installed or started."""
try:
    from digonto_i18n import tr as _t
except ImportError:  # pragma: no cover
    def _t(s):
        return s

import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaMetaData, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QPushButton, QSizePolicy, QSlider, QStackedWidget, QStyle,
                               QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

import digonto_ui as ui

APP_NAME = "Digonto Player"
SLUG = "digonto-player"
VERSION = "1.3.1"
VIDEO = (".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".m2ts", ".3gp", ".ogv", ".vob")
AUDIO = (".mp3", ".flac", ".wav", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".aiff", ".aif", ".wma", ".ape", ".mka", ".weba")
LISTS = (".m3u", ".m3u8")
MEDIA = VIDEO + AUDIO
SPEEDS = [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0]


# ---- shared recent list (read by Digonto Studio)
def base_dir():
    env = (os.environ.get("DIGONTO_BASE") or os.environ.get("PROTTOY_BASE"))
    return env if env else os.path.dirname(os.path.dirname(HERE))


def add_recent(path):
    rp = os.path.join(base_dir(), "recent.json")
    try:
        with open(rp, encoding="utf-8") as f:
            items = [r for r in json.load(f) if isinstance(r, dict)]
    except (OSError, ValueError):
        items = []
    items = [r for r in items if r.get("path") != path]
    items.insert(0, {"app": SLUG, "path": path, "time": time.time()})
    try:
        os.makedirs(base_dir(), exist_ok=True)
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(items[:40], f)
    except OSError:
        pass


def fmt_time(ms):
    s = max(0, int(ms // 1000))
    h, r = divmod(s, 3600)
    m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def is_media(p):
    return p.lower().endswith(MEDIA)


def expand(paths):
    """files and folders -> media files (folders are read in name order, with their sub-folders); .m3u lists are read"""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs.sort(key=str.lower)
                for f in sorted(files, key=str.lower):
                    if is_media(f):
                        out.append(os.path.join(root, f))
        elif p.lower().endswith(LISTS):
            out += read_m3u(p)
        elif os.path.isfile(p) and is_media(p):
            out.append(p)
        elif p.startswith(("http://", "https://")):
            out.append(p)
    return out


def read_m3u(path):
    out = []
    base = os.path.dirname(os.path.abspath(path))
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith(("http://", "https://")):
                    out.append(line)
                else:
                    q = line if os.path.isabs(line) else os.path.join(base, line)
                    if os.path.isfile(q):
                        out.append(q)
    except OSError:
        pass
    return out


def write_m3u(path, items):
    with open(path, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n")
        for p in items:
            f.write(p + "\n")


# ---- icons, drawn here (no icon files, sharp at every size)
def icon(kind, color="#F3EAF7", size=22):
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    s = float(size)

    def poly(pts):
        path = QPainterPath()
        path.moveTo(QPointF(pts[0][0] * s, pts[0][1] * s))
        for x, y in pts[1:]:
            path.lineTo(QPointF(x * s, y * s))
        path.closeSubpath()
        p.drawPath(path)
    if kind == "play":
        poly([(.28, .16), (.28, .84), (.84, .5)])
    elif kind == "pause":
        p.drawRoundedRect(int(s * .22), int(s * .16), int(s * .2), int(s * .68), 2, 2)
        p.drawRoundedRect(int(s * .58), int(s * .16), int(s * .2), int(s * .68), 2, 2)
    elif kind == "stop":
        p.drawRoundedRect(int(s * .22), int(s * .22), int(s * .56), int(s * .56), 3, 3)
    elif kind == "next":
        poly([(.18, .2), (.18, .8), (.62, .5)])
        p.drawRect(int(s * .68), int(s * .2), int(s * .13), int(s * .6))
    elif kind == "prev":
        poly([(.82, .2), (.82, .8), (.38, .5)])
        p.drawRect(int(s * .19), int(s * .2), int(s * .13), int(s * .6))
    elif kind in ("volume", "mute"):
        poly([(.1, .38), (.28, .38), (.5, .18), (.5, .82), (.28, .62), (.1, .62)])
        p.setBrush(Qt.NoBrush)
        pen = QPen(c, s * .075, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        if kind == "volume":
            p.drawArc(int(s * .42), int(s * .3), int(s * .26), int(s * .4), -60 * 16, 120 * 16)
            p.drawArc(int(s * .42), int(s * .17), int(s * .42), int(s * .66), -60 * 16, 120 * 16)
        else:
            p.drawLine(QPointF(s * .62, s * .38), QPointF(s * .9, s * .62))
            p.drawLine(QPointF(s * .9, s * .38), QPointF(s * .62, s * .62))
    elif kind == "list":
        for i in range(3):
            y = s * (.24 + i * .26)
            p.drawRoundedRect(int(s * .1), int(y), int(s * .1), int(s * .1), 1, 1)
            p.drawRoundedRect(int(s * .28), int(y), int(s * .62), int(s * .1), 2, 2)
    elif kind in ("full", "window"):
        p.setBrush(Qt.NoBrush)
        pen = QPen(c, s * .085, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin)
        p.setPen(pen)
        m, a = s * .14, s * .26
        pts = [((m, m + a), (m, m), (m + a, m)), ((s - m - a, m), (s - m, m), (s - m, m + a)),
               ((m, s - m - a), (m, s - m), (m + a, s - m)), ((s - m - a, s - m), (s - m, s - m), (s - m, s - m - a))]
        if kind == "window":
            d = s * .12
            pts = [((m + a, m + a - d + d), (m + a, m + a), (m, m + a)), ((s - m - a, m), (s - m - a, m + a), (s - m, m + a)),
                   ((m, s - m - a), (m + a, s - m - a), (m + a, s - m)), ((s - m, s - m - a), (s - m - a, s - m - a), (s - m - a, s - m))]
        for t in pts:
            path = QPainterPath()
            path.moveTo(QPointF(*t[0]))
            path.lineTo(QPointF(*t[1]))
            path.lineTo(QPointF(*t[2]))
            p.drawPath(path)
    elif kind in ("repeat", "repeat1", "shuffle"):
        p.setBrush(Qt.NoBrush)
        pen = QPen(c, s * .08, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        if kind == "shuffle":
            path = QPainterPath()
            path.moveTo(s * .1, s * .3)
            path.cubicTo(s * .45, s * .3, s * .45, s * .7, s * .8, s * .7)
            p.drawPath(path)
            path = QPainterPath()
            path.moveTo(s * .1, s * .7)
            path.cubicTo(s * .45, s * .7, s * .45, s * .3, s * .8, s * .3)
            p.drawPath(path)
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            poly([(.78, .16), (.94, .3), (.78, .44)])
            poly([(.78, .56), (.94, .7), (.78, .84)])
        else:
            p.drawRoundedRect(int(s * .12), int(s * .26), int(s * .76), int(s * .48), s * .18, s * .18)
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            poly([(.6, .14), (.8, .26), (.6, .38)])
            poly([(.4, .62), (.2, .74), (.4, .86)])
            if kind == "repeat1":
                p.setPen(c)
                f = p.font()
                f.setPixelSize(int(s * .4))
                f.setBold(True)
                p.setFont(f)
                p.drawText(QPointF(s * .42, s * .62), "1")
    elif kind == "music":
        p.drawEllipse(QPointF(s * .34, s * .74), s * .17, s * .13)
        p.drawEllipse(QPointF(s * .78, s * .66), s * .17, s * .13)
        p.drawRect(int(s * .46), int(s * .2), int(s * .08), int(s * .55))
        p.drawRect(int(s * .9), int(s * .12), int(s * .08), int(s * .55))
        poly([(.46, .2), (.98, .12), (.98, .26), (.46, .34)])
    p.end()
    return QIcon(pm)


class NullAudio:
    """stands in for the sound output when there is none (only used by DIGONTO_PLAYER_NOAUDIO=1, for tests on a machine without sound)"""

    def __init__(self):
        self._v, self._m = 0.8, False

    def setVolume(self, v):
        self._v = v

    def volume(self):
        return self._v

    def setMuted(self, m):
        self._m = m

    def isMuted(self):
        return self._m

    def device(self):
        return None

    def setDevice(self, d):
        pass


class JumpSlider(QSlider):
    """a slider where a click moves the handle to the click (not one page step)"""

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            span = max(1, self.width() - 1)
            v = self.minimum() + (self.maximum() - self.minimum()) * e.position().x() / span
            self.setValue(int(round(max(self.minimum(), min(self.maximum(), v)))))
            self.sliderMoved.emit(self.value())
            self.sliderPressed.emit()
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            span = max(1, self.width() - 1)
            v = self.minimum() + (self.maximum() - self.minimum()) * e.position().x() / span
            self.setValue(int(round(max(self.minimum(), min(self.maximum(), v)))))
            self.sliderMoved.emit(self.value())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.sliderReleased.emit()
            e.accept()
            return
        super().mouseReleaseEvent(e)


def tool(ic, tip, fn, checkable=False):
    b = QToolButton()
    b.setIcon(ic)
    b.setIconSize(QSize(22, 22))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoRaise(True)
    b.setStyleSheet("QToolButton{border:none; border-radius:6px; padding:5px;} QToolButton:hover{background:#E3D7EF;} QToolButton:checked{background:#FBDCE5;}")
    b.clicked.connect(fn)
    return b


# ---- the prototype's line icons and controls
PATHS = {
    "shuffle": '<path d="M16 3h5v5M4 20L21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/>',
    "prev": '<path d="M15 6l-6 6 6 6"/>',
    "next": '<path d="M9 6l6 6-6 6"/>',
    "play": '<path d="M7 4l13 8-13 8z"/>',
    "pause": '<path d="M7 4v16M17 4v16"/>',
    "repeat": '<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>',
    "repeat1": '<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>'
               '<path d="M11 10l1.5-1v6"/>',
    "subtitles": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 15h4M13 15h4M7 11h10"/>',
    "volume": '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9a4 4 0 0 1 0 6"/>',
    "mute": '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16 9l5 6M21 9l-5 6"/>',
    "gear": '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/><circle cx="12" cy="12" r="3"/>',
    "full": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "window": '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
}


def line_icon(body, color="#F3EAF7", size=16, on=None):
    from PySide6.QtCore import QByteArray
    from PySide6.QtSvg import QSvgRenderer

    def pm(c):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="2" '
               f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
        r = QSvgRenderer(QByteArray(svg.encode()))
        p = QPixmap(size * 2, size * 2)
        p.fill(Qt.transparent)
        pa = QPainter(p)
        r.render(pa)
        pa.end()
        p.setDevicePixelRatio(2)
        return p
    ic = QIcon()
    ic.addPixmap(pm(color), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pm(on or color), QIcon.Normal, QIcon.On)
    ic.addPixmap(pm("#7E6F98"), QIcon.Disabled, QIcon.Off)
    return ic


BTN_QSS = ("/*dg-keep*/QPushButton{border:1px solid rgba(255,255,255,0.18); border-radius:8px; background:transparent; padding:0;"
           " min-width:32px; max-width:32px; min-height:32px; max-height:32px;}"
           " QPushButton:hover{background:rgba(255,255,255,0.08);}"
           " QPushButton:checked{background:rgba(255,179,71,0.16); border-color:#FFB347;}"
           " QPushButton:disabled{border-color:rgba(255,255,255,0.08);}")


def pbtn(path, tip, fn, checkable=False):
    """an outlined square button with a line icon (prototype)"""
    b = QPushButton()
    b.setIcon(line_icon(PATHS[path] if path in PATHS else path, on="#FFD08A"))
    b.setIconSize(QSize(16, 16))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)
    b.setStyleSheet(BTN_QSS)
    b.clicked.connect(lambda _=False: fn())
    return b


SLIDER_QSS = ("/*dg-keep*/QSlider{min-height:16px;} QSlider::groove:horizontal{height:4px; border-radius:2px; background:rgba(255,255,255,0.15);}"
              " QSlider::sub-page:horizontal{height:4px; border-radius:2px; background:#FFB347;}"
              " QSlider::add-page:horizontal{height:4px; border-radius:2px; background:rgba(255,255,255,0.15);}"
              " QSlider::handle:horizontal{width:14px; height:14px; margin:-5px 0; border-radius:7px; background:#FFFFFF;}")
SLIDER_QSS_V = ("/*dg-keep*/QSlider::groove:vertical{width:4px; border-radius:2px; background:rgba(255,255,255,0.15);}"
                " QSlider::add-page:vertical{width:4px; border-radius:2px; background:#FFB347;}"
                " QSlider::sub-page:vertical{width:4px; border-radius:2px; background:rgba(255,255,255,0.15);}"
                " QSlider::handle:vertical{width:14px; height:14px; margin:0 -5px; border-radius:7px; background:#FFFFFF;}")


class _TitleLabel(QLabel):
    """holds the name of what plays; the title bar shows it as '· name' (prototype)"""

    def __init__(self, win):
        super().__init__()
        self._win = win

    def setText(self, t):
        super().setText(t)
        fr = getattr(self._win, "_dg_frame", None)
        if fr is not None:
            fr.set_subtitle(("· " + t) if t else "")


class ListRow(QStyledItemDelegate):
    """a play list row: name, the length below it; what plays now has the amber tint"""

    def __init__(self, win):
        super().__init__(win.list if hasattr(win, "list") else None)
        self.win = win

    def sizeHint(self, opt, idx):
        return QSize(opt.rect.width(), 54)

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        from PySide6.QtCore import QRectF
        r = QRectF(opt.rect).adjusted(0, 3, -1, -3)
        cur = idx.data(Qt.UserRole + 1) is True
        sel = bool(opt.state & QStyle.State_Selected)
        if cur or sel:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 179, 71, 41) if cur else QColor(255, 255, 255, 18))
            p.drawRoundedRect(r, 8, 8)
        elif opt.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 13))
            p.drawRoundedRect(r, 8, 8)
        f = QFont(opt.font)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor("#FFD08A") if cur else QColor("#F3EAF7"))
        tr = r.adjusted(10, 7, -10, 0)
        name = p.fontMetrics().elidedText(str(idx.data(Qt.DisplayRole) or ""), Qt.ElideRight, int(tr.width()))
        p.drawText(QRectF(tr.left(), tr.top(), tr.width(), 18), Qt.AlignLeft | Qt.AlignVCenter, name)
        sub = idx.data(Qt.UserRole + 2) or ""
        if sub:
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor("#BBA6CF"))
            p.drawText(QRectF(tr.left(), tr.top() + 20, tr.width(), 16), Qt.AlignLeft | Qt.AlignVCenter, sub)
        p.restore()


class Main(QMainWindow):
    def __init__(self, paths=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.icon = ui.app_icon(HERE, SLUG)
        self.setWindowIcon(self.icon)
        ui.fit_window(self, 1180, 720)
        self.setMinimumSize(560, 380)
        self.setAcceptDrops(True)
        self.st = QSettings("Digonto", "Player")
        self.items = []            # file paths or addresses, in the order of the list
        self.order = []            # play order (indexes into items; shuffled when shuffle is on)
        self.pos_in_order = -1
        self.repeat = int(self.st.value("repeat", 0))      # 0 off, 1 all, 2 one
        self.shuffle = str(self.st.value("shuffle", "false")).lower() == "true"
        self.seeking = False
        self.full = False
        self.resume = {}
        try:
            self.resume = json.loads(str(self.st.value("resume", "{}")))
        except ValueError:
            self.resume = {}
        self.pending_seek = 0

        self.player = QMediaPlayer(self)
        if os.environ.get("DIGONTO_PLAYER_NOAUDIO"):
            self.audio = NullAudio()
        else:
            self.audio = QAudioOutput(self)
            self.player.setAudioOutput(self.audio)
        self.audio.setVolume(float(self.st.value("volume", 0.8)))
        self.audio.setMuted(str(self.st.value("muted", "false")).lower() == "true")
        self.video = QVideoWidget()
        self.video.setStyleSheet("/*dg-keep*/background:#000000;")
        self.video.setAttribute(Qt.WA_StyledBackground, True)
        self.video.setAutoFillBackground(True)
        pal = self.video.palette()
        pal.setColor(self.video.backgroundRole(), QColor("#000000"))
        self.video.setPalette(pal)
        self.video.setMouseTracking(True)
        self.player.setVideoOutput(self.video)

        # ---- the stage: video, or a music page
        self.stage = QStackedWidget()
        self.start_page = ui.StartScreen(
            "Play video and music - all common formats, folders and play lists",
            [("Open files …", "open", self.open_files, True), ("Open folder …", "folder", self.open_folder, False)],
            "or drop video or music here", lambda: ui.recent_paths(SLUG), self.open_path)
        self.music_page = self._music_page()
        self.stage.addWidget(self.start_page)
        self.stage.addWidget(self.video)
        self.stage.addWidget(self.music_page)
        self.video.installEventFilter(self)
        self.music_page.installEventFilter(self)

        # ---- play list (side panel, prototype: PLAY LIST, name + length, Add files)
        self._dgf = getattr(ui, "_dg_frame", None)
        self.side = QWidget()
        self.side.setObjectName("dgSide")
        self.side.setFixedWidth(260)
        self.side.setStyleSheet("/*dg-keep*/QWidget#dgSide{background:transparent; border-left:1px solid rgba(255,255,255,0.10);}")
        sv = QVBoxLayout(self.side)
        sv.setContentsMargins(14, 14, 14, 14)
        sv.setSpacing(8)
        lbl = QLabel(_t("PLAY LIST"))
        f = lbl.font()
        f.setPixelSize(11)
        f.setBold(True)
        f.setLetterSpacing(QFont.PercentageSpacing, 108)
        lbl.setFont(f)
        lbl.setStyleSheet("/*dg-keep*/color:#BBA6CF;")
        sv.addWidget(lbl)
        self.list = QListWidget()
        self.list.setDragDropMode(QListWidget.InternalMove)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.itemDoubleClicked.connect(lambda it: self.play_index(self.list.row(it)))
        self.list.model().rowsMoved.connect(self._list_moved)
        self.list.setItemDelegate(ListRow(self))
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setStyleSheet("/*dg-keep*/QListWidget{background:transparent; border:none; outline:0;}")
        self.list.viewport().setAutoFillBackground(False)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._list_menu)
        sv.addWidget(self.list, 1)
        add = QPushButton(_t("  Add files"))
        add.setIcon(self._dgf.stroke_icon("M12 5v14M5 12h14", 16, "#F3EAF7", 2.0) if self._dgf else QIcon())
        add.setIconSize(QSize(16, 16))
        add.setFixedHeight(32)
        add.setCursor(Qt.PointingHandCursor)
        add.setFocusPolicy(Qt.NoFocus)
        add.setToolTip(_t("Add video or music to the play list (right-click the list for more)"))
        add.setStyleSheet("/*dg-keep*/QPushButton{text-align:left; padding:0 12px; border:1px solid rgba(255,255,255,0.18);"
                          " min-height:30px; max-height:30px;"
                          " border-radius:8px; background:transparent; color:#F3EAF7; font-weight:600; font-size:13px;}"
                          " QPushButton:hover{background:rgba(255,255,255,0.08);}")
        add.clicked.connect(self.open_files)
        sv.addWidget(add)
        self.side.setVisible(str(self.st.value("playlist", "true")).lower() == "true")
        self.lengths = {}                 # path -> length in ms (read quietly in the background)
        self._prober = None

        # ---- controls (prototype: time · seek · time, then shuffle prev PLAY next repeat ... speed CC volume gear full)
        self.bar = QWidget()
        self.bar.setObjectName("bar")
        self.bar.setAttribute(Qt.WA_StyledBackground, True)
        self.bar.setStyleSheet("/*dg-keep*/QWidget#bar{background:transparent; border-top:1px solid rgba(255,255,255,0.10);}")
        bv = QVBoxLayout(self.bar)
        bv.setContentsMargins(18, 10, 18, 12)
        bv.setSpacing(8)
        srow = QHBoxLayout()
        srow.setSpacing(10)
        self.tcur = QLabel("0:00")
        self.tend = QLabel("0:00")
        for t in (self.tcur, self.tend):
            t.setStyleSheet("/*dg-keep*/color:#C9B6DA; font-size:12px; font-family:'JetBrains Mono','DejaVu Sans Mono',monospace;")
        self.seek = JumpSlider(Qt.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.setStyleSheet(SLIDER_QSS)
        self.seek.sliderPressed.connect(lambda: setattr(self, "seeking", True))
        self.seek.sliderReleased.connect(self._seek_done)
        self.seek.sliderMoved.connect(lambda v: self.tcur.setText(fmt_time(v)))
        srow.addWidget(self.tcur)
        srow.addWidget(self.seek, 1)
        srow.addWidget(self.tend)
        bv.addLayout(srow)
        brow = QHBoxLayout()
        brow.setSpacing(8)
        self.b_shuf = pbtn(PATHS["shuffle"], "Shuffle (H)", self.toggle_shuffle, True)
        self.b_prev = pbtn(PATHS["prev"], "Previous (B)", self.previous)
        self.b_play = QPushButton()
        self.b_play.setObjectName("dgPlay")
        self.b_play.setFixedSize(44, 40)
        self.b_play.setIconSize(QSize(18, 18))
        self.b_play.setCursor(Qt.PointingHandCursor)
        self.b_play.setFocusPolicy(Qt.NoFocus)
        self.b_play.setToolTip(_t("Play / pause (Space)"))
        self.b_play.setStyleSheet("/*dg-keep*/QPushButton#dgPlay{border:1px solid #FF6F8E; border-radius:8px;"
                                  " background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #FF6F8E,stop:1 #FFB05A);}"
                                  " QPushButton#dgPlay:hover{background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #FF83A0,stop:1 #FFC07A);}"
                                  " QPushButton#dgPlay:disabled{background:rgba(255,255,255,0.10); border-color:rgba(255,255,255,0.10);}")
        self.b_play.clicked.connect(self.toggle)
        self.b_stop = tool(icon("stop"), "Stop (S)", self.stop)          # in the Playback menu (S); no button in the prototype
        self.b_stop.hide()
        self.b_next = pbtn(PATHS["next"], "Next (N)", self.next)
        self.b_rep = pbtn(PATHS["repeat"], "Repeat: off (R)", self.cycle_repeat, True)
        for b in (self.b_shuf, self.b_prev, self.b_play, self.b_next, self.b_rep):
            brow.addWidget(b)
        brow.addStretch(1)
        self.title = _TitleLabel(self)                 # the name of what plays: shown in the title bar now
        self.speed_btn = QPushButton("1×")
        self.speed_btn.setToolTip(_t("Speed"))
        self.speed_btn.setCursor(Qt.PointingHandCursor)
        self.speed_btn.setFocusPolicy(Qt.NoFocus)
        self.speed_btn.setStyleSheet("/*dg-keep*/QPushButton{border:none; background:transparent; color:#C9B6DA; font-size:12px;"
                                     " padding:0 4px; min-width:0;} QPushButton:hover{color:#FFD08A;}")
        self.speed_btn.clicked.connect(self.speed_menu)
        brow.addWidget(self.speed_btn)
        self.b_sub = pbtn(PATHS["subtitles"], "Subtitles", lambda: self._pop(self.b_sub, self.sub_menu))
        self.b_mute = pbtn(PATHS["volume"], "Volume (wheel, M = mute)", self._volume_pop)
        self.b_mute.wheelEvent = lambda e: self.step_volume(5 if e.angleDelta().y() > 0 else -5)
        self.vol = JumpSlider(Qt.Vertical)              # in a small pop-up above the volume button
        self.vol.setRange(0, 100)
        self.vol.setFixedSize(30, 120)
        self.vol.setValue(int(self.audio.volume() * 100))
        self.vol.setStyleSheet(SLIDER_QSS_V)
        self.vol.valueChanged.connect(self.set_volume)
        self.b_gear = pbtn(PATHS["gear"], "Settings and help", self.rail_settings)
        self.b_full = pbtn(PATHS["full"], "Full screen (F)", self.toggle_full)
        self.b_list = tool(icon("list"), "Show / hide the play list (L)", self.toggle_list, True)     # View menu / L
        self.b_list.hide()
        self.b_list.setChecked(self.side.isVisible())
        for b in (self.b_sub, self.b_mute, self.b_gear, self.b_full):
            brow.addWidget(b)
        bv.addLayout(brow)

        body = QWidget()
        bl = QHBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self.stage, 1)
        left.addWidget(self.bar)
        bl.addLayout(left, 1)
        bl.addWidget(self.side)
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.header = ui.make_header(APP_NAME, "Play video and music", self.icon, self.about)
        cl.addWidget(self.header)
        cl.addWidget(body, 1)
        self.setCentralWidget(central)
        self.statusBar().hide()                 # short messages float over the picture (toast)
        self._toast = None

        self.build_menu()
        self.hide_timer = QTimer(self, singleShot=True, interval=2500, timeout=self._hide_controls)
        self.click_timer = QTimer(self, singleShot=True, interval=240, timeout=self.toggle)

        p = self.player
        p.positionChanged.connect(self._position)
        p.durationChanged.connect(self._duration)
        p.playbackStateChanged.connect(self._state)
        p.mediaStatusChanged.connect(self._status)
        p.errorOccurred.connect(self._error)
        p.metaDataChanged.connect(self._meta)
        p.tracksChanged.connect(self._tracks)
        p.hasVideoChanged.connect(self._stage)
        self._sync_icons()
        geo = self.st.value("geometry")
        if geo:
            try:
                self.restoreGeometry(geo)
            except Exception:  # noqa: BLE001
                pass
        if paths:
            self.open_paths(paths)

    # ------------------------------------------------------------------ pages
    def _start_page(self):
        w = QWidget()
        w.setObjectName("start")
        w.setStyleSheet("QWidget#start{background:#1B1040;} QLabel{background:transparent;}"
                        "QPushButton{background:white; color:#1B1040; border:none; border-radius:8px; padding:9px 20px;"
                        " font-size:14px; font-weight:600; min-width:130px;}"
                        "QPushButton:hover{background:#FBDCE5;} QPushButton:pressed{background:#F3C3D3;}")
        v = QVBoxLayout(w)
        v.addStretch()
        pic = QLabel()
        pic.setPixmap(self.icon.pixmap(QSize(110, 110)))
        pic.setAlignment(Qt.AlignCenter)
        v.addWidget(pic)
        t = QLabel("<span style='font-size:20px; color:white; font-weight:600'>Digonto Player</span><br>"
                   "<span style='font-size:13px; color:#CDBFE3'>Drop video or music here, or press Open.</span>")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        row = QHBoxLayout()
        row.addStretch()
        b1 = QPushButton(_t("Open files ..."))
        b1.clicked.connect(self.open_files)
        b2 = QPushButton(_t("Open folder ..."))
        b2.clicked.connect(self.open_folder)
        row.addWidget(b1)
        row.addSpacing(10)
        row.addWidget(b2)
        row.addStretch()
        v.addLayout(row)
        v.addStretch()
        return w

    def _music_page(self):
        w = QWidget()
        w.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #1D1548,stop:0.55 #4A1F6E,stop:1 #8A2150);")
        v = QVBoxLayout(w)
        v.addStretch()
        self.cover = QLabel()
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setStyleSheet("background:transparent;")
        v.addWidget(self.cover)
        self.mtitle = QLabel("")
        self.mtitle.setAlignment(Qt.AlignCenter)
        self.mtitle.setWordWrap(True)
        self.mtitle.setStyleSheet("background:transparent; color:white; font-size:22px; font-weight:600;")
        self.msub = QLabel("")
        self.msub.setAlignment(Qt.AlignCenter)
        self.msub.setWordWrap(True)
        self.msub.setStyleSheet("background:transparent; color:#E9D5EE; font-size:14px;")
        v.addWidget(self.mtitle)
        v.addWidget(self.msub)
        v.addStretch()
        self._default_cover()
        return w

    def _default_cover(self):
        pm = icon("music", "#FFB05A", 120).pixmap(QSize(120, 120))
        self.cover.setPixmap(pm)

    def _stage(self, *_):
        if hasattr(self, "a_snapshot"):
            self.a_snapshot.setEnabled(bool(self.items) and self.player.hasVideo())
        if not self.items:
            self.start_page.refresh()
            self.stage.setCurrentWidget(self.start_page)
        elif self.player.hasVideo():
            self.stage.setCurrentWidget(self.video)
        else:
            self.stage.setCurrentWidget(self.music_page)

    # ------------------------------------------------------------------ menu
    def build_menu(self):
        mb = self.menuBar()

        def add(menu, text, fn, key=None, checkable=False):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.setCheckable(checkable)
            a.triggered.connect(lambda _=False, fn=fn: fn())
            menu.addAction(a)
            return a
        fm = mb.addMenu(_t("File"))
        add(fm, "Open files ...", self.open_files, "Ctrl+O")
        add(fm, "Open folder ...", self.open_folder, "Ctrl+Shift+O")
        add(fm, "Open web address ...", self.open_url, "Ctrl+U")
        self.recent_menu = fm.addMenu(_t("Open recent"))
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        fm.addSeparator()
        add(fm, "Save play list ...", self.save_list, "Ctrl+S")
        self.a_snapshot = add(fm, "Save picture of this moment ...", self.snapshot, "Ctrl+Shift+S")
        fm.addSeparator()
        add(fm, "Close project", self.close_project, "Ctrl+W")
        fm.addSeparator()
        add(fm, "Exit", self.close, "Ctrl+Q")
        add(fm, "Quit (force)", lambda: os._exit(0), "Ctrl+Shift+Q")

        pm = mb.addMenu(_t("Playback"))
        self.a_play = add(pm, "Play / pause", self.toggle, "Space")
        add(pm, "Stop", self.stop, "S")
        add(pm, "Next", self.next, "N")
        add(pm, "Previous", self.previous, "B")
        pm.addSeparator()
        add(pm, "Back 5 seconds", lambda: self.skip(-5000), "Left")
        add(pm, "Forward 5 seconds", lambda: self.skip(5000), "Right")
        add(pm, "Back 30 seconds", lambda: self.skip(-30000), "Shift+Left")
        add(pm, "Forward 30 seconds", lambda: self.skip(30000), "Shift+Right")
        add(pm, "Back 5 minutes", lambda: self.skip(-300000), "Ctrl+Left")
        add(pm, "Forward 5 minutes", lambda: self.skip(300000), "Ctrl+Right")
        pm.addSeparator()
        self.a_shuf = add(pm, "Shuffle", self.toggle_shuffle, "H", True)
        self.a_shuf.setChecked(self.shuffle)
        add(pm, "Repeat: off / all / one", self.cycle_repeat, "R")
        pm.addSeparator()
        sp = pm.addMenu(_t("Speed"))
        grp = QActionGroup(self)
        for sv in SPEEDS:
            a = QAction(f"{sv:g}x", self, checkable=True)
            a.setChecked(sv == 1.0)
            a.triggered.connect(lambda _=False, sv=sv: self.set_speed(sv))
            grp.addAction(a)
            sp.addAction(a)
        self.speed_actions = grp
        add(sp, "Slower", lambda: self.step_speed(-1), "[")
        add(sp, "Faster", lambda: self.step_speed(1), "]")
        add(sp, "Normal speed", lambda: self.set_speed(1.0), "\\")

        am = mb.addMenu(_t("Audio"))
        add(am, "Louder", lambda: self.step_volume(5), "Up")
        add(am, "Quieter", lambda: self.step_volume(-5), "Down")
        add(am, "Mute", self.toggle_mute, "M")
        am.addSeparator()
        self.track_menu = am.addMenu(_t("Audio track"))
        self.sub_menu = am.addMenu(_t("Subtitles"))
        self.dev_menu = am.addMenu(_t("Output device"))
        self.dev_menu.aboutToShow.connect(self._fill_devices)

        vm = mb.addMenu(_t("View"))
        add(vm, "Full screen", self.toggle_full, "F")
        add(vm, "Leave full screen", self.leave_full, "Esc")
        self.a_list = add(vm, "Play list", self.toggle_list, "L", True)
        self.a_list.setChecked(self.side.isVisible())
        vm.addSeparator()
        ar = vm.addMenu(_t("Picture shape"))
        g2 = QActionGroup(self)
        for text, mode in (("Fit (keep the shape)", Qt.KeepAspectRatio), ("Fill (crop the edges)", Qt.KeepAspectRatioByExpanding),
                           ("Stretch", Qt.IgnoreAspectRatio)):
            a = QAction(text, self, checkable=True)
            a.setChecked(mode == Qt.KeepAspectRatio)
            a.triggered.connect(lambda _=False, mode=mode: self.video.setAspectRatioMode(mode))
            g2.addAction(a)
            ar.addAction(a)
        self.a_top = add(vm, "Always on top", self.toggle_top, "T", True)
        # Help (Quick help / All shortcuts / About) is added by the Digonto UI

    # ------------------------------------------------------------------ open
    def open_files(self):
        d = str(self.st.value("last_dir", ""))
        ps, _ = QFileDialog.getOpenFileNames(self, _t("Open video or music"), d,
                                             "Video and music (" + " ".join("*" + e for e in MEDIA + LISTS) + ");;All files (*)")
        if ps:
            self.st.setValue("last_dir", os.path.dirname(ps[0]))
            self.open_paths(ps)

    def rail_settings(self):
        m = QMenu(self)
        m.addAction(_t("Open files …"), self.open_files)
        m.addAction(_t("Open folder …"), self.open_folder)
        m.addAction(_t("Open web address …"), self.open_url)
        a = m.addAction(_t("Save picture of this moment …"), self.snapshot)
        a.setEnabled(bool(self.items) and self.player.hasVideo())
        m.addSeparator()
        a = m.addAction(_t("Play list"), self.toggle_list)
        a.setCheckable(True)
        a.setChecked(self.side.isVisible())
        a = m.addAction(_t("Always on top"), lambda: (self.a_top.setChecked(not self.a_top.isChecked()), self.toggle_top()))
        a.setCheckable(True)
        a.setChecked(self.a_top.isChecked())
        m.addMenu(self.track_menu)
        m.addMenu(self.dev_menu)
        m.addSeparator()
        m.addAction(_t("Keyboard shortcuts"), lambda: ui.show_all_shortcuts(self, APP_NAME))
        m.addAction(f"About {APP_NAME}", self.about)
        b = self.b_gear
        m.exec(b.mapToGlobal(QPoint(b.width() - m.sizeHint().width(), -m.sizeHint().height() - 4)))

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, _t("Open a folder with video or music"), str(self.st.value("last_dir", "")))
        if d:
            self.st.setValue("last_dir", d)
            self.open_paths([d])

    def open_url(self):
        u, ok = QInputDialog.getText(self, _t("Open web address"), "Address of a video or music file or stream (http / https):")
        if ok and u.strip().startswith(("http://", "https://")):
            self.open_paths([u.strip()])

    def open_path(self, path):          # one file, from another launch of the program
        self.open_paths([path])

    def open_paths(self, paths, play=True):
        new = expand([str(p) for p in paths])
        if not new:
            self.toast("Nothing to play there (video or music files, folders and .m3u lists work).", 4000)
            return
        start = len(self.items)
        fresh = not self.items
        for p in new:
            self._add_item(p)
        if paths and os.path.exists(str(paths[0])):
            add_recent(os.path.abspath(str(paths[0])))
        self._rebuild_order()
        if play and (fresh or self.player.playbackState() == QMediaPlayer.StoppedState or len(paths) == 1):
            self.play_index(start)
        self._enable()

    def _add_item(self, p):
        self.items.append(p)
        name = os.path.basename(p) if not p.startswith("http") else p
        it = QListWidgetItem(name)
        it.setToolTip(p)
        if p in self.lengths:
            it.setData(Qt.UserRole + 2, fmt_time(self.lengths[p]))
        elif p.startswith("http"):
            it.setData(Qt.UserRole + 2, "stream")
        self.list.addItem(it)
        self._probe_later()

    def _list_moved(self, *_):
        """the list was re-ordered by dragging: the items follow it"""
        cur = self.items[self.order[self.pos_in_order]] if 0 <= self.pos_in_order < len(self.order) else None
        self.items = [self.list.item(i).toolTip() for i in range(self.list.count())]
        self._rebuild_order()
        if cur in self.items:
            self.pos_in_order = self.order.index(self.items.index(cur))
        self._mark()

    def clear_list(self):
        self.stop()
        self.items, self.order, self.pos_in_order = [], [], -1
        self.list.clear()
        self.player.setSource(QUrl())
        self.title.setText("")
        self.setWindowTitle(APP_NAME)
        self._stage()
        self._enable()

    def close_project(self):
        self.clear_list()

    def save_list(self):
        if not self.items:
            self.toast("The play list is empty.", 3000)
            return
        p, _ = QFileDialog.getSaveFileName(self, _t("Save play list"), str(self.st.value("last_dir", "")) + "/playlist.m3u", "Play list (*.m3u *.m3u8)")
        if p:
            if not p.lower().endswith(LISTS):
                p += ".m3u"
            try:
                write_m3u(p, self.items)
                self.toast("Saved " + p, 4000)
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, f"Could not save the play list.\n{e}")

    def _fill_recent(self):
        self.recent_menu.clear()
        rp = os.path.join(base_dir(), "recent.json")
        try:
            with open(rp, encoding="utf-8") as f:
                rec = [r for r in json.load(f) if isinstance(r, dict) and r.get("app") == SLUG and os.path.exists(r.get("path", ""))]
        except (OSError, ValueError):
            rec = []
        for r in rec[:10]:
            a = self.recent_menu.addAction(os.path.basename(r["path"]))
            a.triggered.connect(lambda _=False, p=r["path"]: self.open_paths([p]))
        if not rec:
            self.recent_menu.addAction(_t("(nothing yet)")).setEnabled(False)

    # ------------------------------------------------------------------ order
    def _rebuild_order(self):
        cur = self.order[self.pos_in_order] if 0 <= self.pos_in_order < len(self.order) else None
        self.order = list(range(len(self.items)))
        if self.shuffle:
            random.shuffle(self.order)
            if cur is not None and cur in self.order:       # the playing one stays first
                self.order.remove(cur)
                self.order.insert(0, cur)
        self.pos_in_order = self.order.index(cur) if cur is not None and cur in self.order else -1

    def play_index(self, i):
        """play the item with this number in the list"""
        if not 0 <= i < len(self.items):
            return
        if i not in self.order:
            self._rebuild_order()
        self.pos_in_order = self.order.index(i)
        self._load(i)

    def _load(self, i):
        self._save_resume()
        p = self.items[i]
        self.player.setSource(QUrl(p) if p.startswith("http") else QUrl.fromLocalFile(p))
        key = p
        self.pending_seek = int(self.resume.get(key, 0)) if not p.startswith("http") else 0
        self.title.setText(os.path.splitext(os.path.basename(p))[0] if not p.startswith("http") else p)
        self.setWindowTitle(f"{self.title.text()} - {APP_NAME}")
        self.mtitle.setText(self.title.text())
        self.msub.setText("")
        self._default_cover()
        self.player.play()
        self._mark()
        self._stage()

    def _mark(self):
        cur = self.order[self.pos_in_order] if 0 <= self.pos_in_order < len(self.order) else -1
        for r in range(self.list.count()):
            self.list.item(r).setData(Qt.UserRole + 1, r == cur)
        if cur >= 0:
            self.list.scrollToItem(self.list.item(cur))

    def next(self):
        if not self.order:
            return
        n = self.pos_in_order + 1
        if n >= len(self.order):
            if self.repeat == 1:
                n = 0
            else:
                return
        self.pos_in_order = n
        self._load(self.order[n])

    def previous(self):
        if not self.order:
            return
        if self.player.position() > 3000:
            self.player.setPosition(0)
            return
        n = self.pos_in_order - 1
        if n < 0:
            n = len(self.order) - 1 if self.repeat == 1 else 0
        self.pos_in_order = n
        self._load(self.order[n])

    # ------------------------------------------------------------------ playback
    def toggle(self):
        if not self.items:
            self.open_files()
            return
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            if self.player.playbackState() == QMediaPlayer.StoppedState and self.player.mediaStatus() == QMediaPlayer.EndOfMedia:
                self.player.setPosition(0)
            if self.player.source().isEmpty() and self.pos_in_order < 0 and self.order:
                self.play_index(0)
            else:
                self.player.play()

    def stop(self):
        self._save_resume()
        self.player.stop()

    def skip(self, ms):
        if not self.items:
            return
        d = self.player.duration()
        t = self.player.position() + ms
        self.player.setPosition(max(0, min(t, d if d > 0 else t)))
        self.toast(fmt_time(self.player.position()), 1200)

    def _seek_done(self):
        self.seeking = False
        self.player.setPosition(self.seek.value())

    def _position(self, ms):
        if not self.seeking:
            self.seek.setValue(ms)
            self.tcur.setText(fmt_time(ms))

    def _duration(self, ms):
        cur = self.order[self.pos_in_order] if 0 <= self.pos_in_order < len(self.order) else -1
        if ms > 0 and 0 <= cur < len(self.items):
            self._got_length(self.items[cur], ms)
        self.seek.setRange(0, max(0, ms))
        self.tend.setText(fmt_time(ms))
        if ms > 0 and self.pending_seek > 5000 and self.pending_seek < ms - 10000:
            self.player.setPosition(self.pending_seek)
            self.toast("Continued where you stopped: " + fmt_time(self.pending_seek), 3000)
        self.pending_seek = 0

    def _state(self, s):
        self._sync_icons()

    def _status(self, s):
        if s == QMediaPlayer.EndOfMedia:
            key = self.items[self.order[self.pos_in_order]] if 0 <= self.pos_in_order < len(self.order) else None
            if key:
                self.resume.pop(key, None)
            if self.repeat == 2:
                self.player.setPosition(0)
                self.player.play()
            elif self.pos_in_order + 1 < len(self.order) or self.repeat == 1:
                self.next()
            else:
                self._sync_icons()

    def _error(self, err, text):
        name = self.title.text()
        self.toast(f"Cannot play {name}: {text}", 8000)
        if self.pos_in_order + 1 < len(self.order):
            QTimer.singleShot(600, self.next)

    def _save_resume(self):
        """long files continue where you stopped"""
        try:
            if 0 <= self.pos_in_order < len(self.order):
                p = self.items[self.order[self.pos_in_order]]
                pos, d = self.player.position(), self.player.duration()
                if not p.startswith("http") and d > 600000 and 5000 < pos < d - 10000:
                    self.resume[p] = pos
                    if len(self.resume) > 60:
                        self.resume.pop(next(iter(self.resume)))
                else:
                    self.resume.pop(p, None)
        except Exception:  # noqa: BLE001
            pass

    def _sync_icons(self):
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        self.b_play.setIcon(line_icon(PATHS["pause" if playing else "play"], "#2A1241", 18))
        self.b_mute.setIcon(line_icon(PATHS["mute" if (self.audio.isMuted() or self.audio.volume() == 0) else "volume"]))
        self.b_rep.setIcon(line_icon(PATHS["repeat1" if self.repeat == 2 else "repeat"], on="#FFD08A"))
        self.b_rep.setChecked(bool(self.repeat))
        self.b_rep.setToolTip(_t("Repeat: ") + ("off", "all", "one")[self.repeat] + " (R)")
        self.b_shuf.setChecked(self.shuffle)
        self.b_full.setIcon(line_icon(PATHS["window" if self.full else "full"]))

    def _enable(self):
        has = bool(self.items)
        for b in (self.b_prev, self.b_play, self.b_stop, self.b_next):
            b.setEnabled(has)

    # ------------------------------------------------------------------ sound, speed, modes
    def set_volume(self, v):
        self.audio.setVolume(v / 100.0)
        if v > 0 and self.audio.isMuted():
            self.audio.setMuted(False)
        self._sync_icons()

    def step_volume(self, d):
        v = max(0, min(100, self.vol.value() + d))
        self.vol.setValue(v)
        self.toast(f"Volume {v} %", 1200)

    def toggle_mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        self._sync_icons()

    def set_speed(self, v):
        self.player.setPlaybackRate(v)
        self.speed_btn.setText(f"{v:g}×")
        for a in self.speed_actions.actions():
            a.setChecked(a.text() == f"{v:g}x")

    def step_speed(self, d):
        cur = min(SPEEDS, key=lambda s: abs(s - self.player.playbackRate()))
        i = max(0, min(len(SPEEDS) - 1, SPEEDS.index(cur) + d))
        self.set_speed(SPEEDS[i])

    def speed_menu(self):
        m = QMenu(self)
        for sv in SPEEDS:
            a = m.addAction(f"{sv:g}x")
            a.setCheckable(True)
            a.setChecked(abs(sv - self.player.playbackRate()) < 0.01)
            a.triggered.connect(lambda _=False, sv=sv: self.set_speed(sv))
        m.exec(self.speed_btn.mapToGlobal(QPoint(0, -m.sizeHint().height())))

    def toggle_shuffle(self):
        self.shuffle = not self.shuffle
        self.a_shuf.setChecked(self.shuffle)
        self._rebuild_order()
        self._sync_icons()
        self.toast("Shuffle " + ("on" if self.shuffle else "off"), 1500)

    def cycle_repeat(self):
        self.repeat = (self.repeat + 1) % 3
        self._sync_icons()
        self.toast("Repeat: " + ("off", "all", "one")[self.repeat], 1500)

    # ------------------------------------------------------------------ tracks, devices
    def _tracks(self):
        for menu, tracks, active, setter in ((self.track_menu, self.player.audioTracks(), self.player.activeAudioTrack(), self.player.setActiveAudioTrack),
                                             (self.sub_menu, self.player.subtitleTracks(), self.player.activeSubtitleTrack(), self.player.setActiveSubtitleTrack)):
            menu.clear()
            grp = QActionGroup(self)
            if menu is self.sub_menu:
                a = QAction(_t("Off"), self, checkable=True)
                a.setChecked(active < 0)
                a.triggered.connect(lambda _=False: self.player.setActiveSubtitleTrack(-1))
                grp.addAction(a)
                menu.addAction(a)
            for i, t in enumerate(tracks):
                lang = t.stringValue(QMediaMetaData.Language) if hasattr(t, "stringValue") else ""
                ttl = t.stringValue(QMediaMetaData.Title) if hasattr(t, "stringValue") else ""
                name = " - ".join(x for x in (f"Track {i + 1}", ttl, lang) if x)
                a = QAction(name, self, checkable=True)
                a.setChecked(i == active)
                a.triggered.connect(lambda _=False, i=i, setter=setter: setter(i))
                grp.addAction(a)
                menu.addAction(a)
            if not tracks and menu is self.track_menu:
                menu.addAction(_t("(no other tracks)")).setEnabled(False)
            if not tracks and menu is self.sub_menu:
                menu.addAction(_t("(no subtitles in this file)")).setEnabled(False)

    def _fill_devices(self):
        self.dev_menu.clear()
        grp = QActionGroup(self)
        cur = self.audio.device()
        for d in QMediaDevices.audioOutputs():
            a = QAction(d.description(), self, checkable=True)
            a.setChecked(cur is not None and d.id() == cur.id())
            a.triggered.connect(lambda _=False, d=d: self.audio.setDevice(d))
            grp.addAction(a)
            self.dev_menu.addAction(a)

    def _meta(self):
        md = self.player.metaData()
        t = md.stringValue(QMediaMetaData.Title)
        art = md.stringValue(QMediaMetaData.AlbumArtist) or md.stringValue(QMediaMetaData.ContributingArtist)
        alb = md.stringValue(QMediaMetaData.AlbumTitle)
        if t:
            self.mtitle.setText(t)
            self.title.setText((art + " - " if art else "") + t)
            self.setWindowTitle(f"{self.title.text()} - {APP_NAME}")
        self.msub.setText(" - ".join(x for x in (art, alb) if x))
        img = md.value(QMediaMetaData.CoverArtImage) or md.value(QMediaMetaData.ThumbnailImage)
        if isinstance(img, QImage) and not img.isNull():
            self.cover.setPixmap(QPixmap.fromImage(img).scaled(260, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    # ------------------------------------------------------------------ view
    def toggle_list(self):
        on = not self.side.isVisible()
        self.side.setVisible(on)
        self.b_list.setChecked(on)
        self.a_list.setChecked(on)

    def toggle_top(self):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.a_top.isChecked())
        self.show()

    def toggle_full(self):
        if self.full:
            self.leave_full()
            return
        self.full = True
        self._was_max = self.isMaximized()
        self._side_was = self.side.isVisible()
        self.menuBar().hide()
        self.header.hide()
        self.side.hide()
        self.showFullScreen()
        self._sync_icons()
        self.hide_timer.start()

    def leave_full(self):
        if not self.full:
            return
        self.full = False
        self.hide_timer.stop()
        self.menuBar().show()
        self.header.setVisible(str(QSettings("Digonto", "ui").value("header_hidden", "false")).lower() != "true")
        self.bar.show()
        self.side.setVisible(self._side_was)
        self.unsetCursor()
        self.video.unsetCursor()
        if self._was_max:
            self.showMaximized()
        else:
            self.showNormal()
        self._sync_icons()

    def _hide_controls(self):
        if self.full and self.player.playbackState() == QMediaPlayer.PlayingState:
            self.bar.hide()
            self.video.setCursor(Qt.BlankCursor)
            self.music_page.setCursor(Qt.BlankCursor)

    def _wake(self):
        if self.full:
            self.bar.show()
            self.video.unsetCursor()
            self.music_page.unsetCursor()
            self.hide_timer.start()

    def eventFilter(self, o, e):
        if o in (self.video, self.music_page):
            t = e.type()
            if t == QEvent.MouseMove:
                self._wake()
            elif t == QEvent.MouseButtonRelease and e.button() == Qt.LeftButton:
                self.click_timer.start()                        # a second click within a moment is a double-click
            elif t == QEvent.MouseButtonDblClick:
                self.click_timer.stop()
                self.toggle_full()
                return True
            elif t == QEvent.Wheel:
                self.step_volume(5 if e.angleDelta().y() > 0 else -5)
                return True
        return super().eventFilter(o, e)

    def snapshot(self):
        if not self.player.hasVideo():
            self.toast("There is no picture to save (this is music).", 3000)
            return
        img = self.video.videoSink().videoFrame().toImage()
        if img.isNull():
            self.toast("Could not get the picture of this moment.", 3000)
            return
        name = os.path.splitext(self.title.text() or "picture")[0] + f" {fmt_time(self.player.position()).replace(':', '-')}.png"
        p, _ = QFileDialog.getSaveFileName(self, _t("Save picture"), os.path.join(str(self.st.value("last_dir", "")), name), "PNG (*.png);;JPG (*.jpg)")
        if p:
            img.save(p)
            self.toast("Saved " + p, 4000)

    # ------------------------------------------------------------------ drag and drop, keys, close
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            if self.stage.currentWidget() is self.start_page:
                self.start_page.set_dropping(True)

    def dragLeaveEvent(self, e):
        self.start_page.set_dropping(False)

    def dropEvent(self, e):
        self.start_page.set_dropping(False)
        ps = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if ps:
            self.open_paths(ps)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.full:
            self.leave_full()
            return
        super().keyPressEvent(e)

    def about(self):
        html = ("<p>Plays video and music: MP4, MKV, WebM, AVI, MOV, MP3, FLAC, WAV, OGG, Opus, M4A and more, "
                "play lists, shuffle and repeat, speed 0.5× to 2×, audio tracks and subtitles inside the file, full screen.</p>"
                "<p>Long files continue where you stopped. Built with Qt Multimedia (PySide6); nothing else is installed.</p>")
        fr = getattr(ui, "_dg_frame", None)
        if fr is not None and hasattr(fr, "about_window"):
            fr.about_window(self, APP_NAME, VERSION, html, self.icon)
        else:
            QMessageBox.about(self, f"About {APP_NAME}", f"<h3>{APP_NAME} {VERSION}</h3>" + html)

    # ---- small helpers of the new look
    def toast(self, text, ms=4000):
        """a short message over the picture, bottom left (the prototype has no status bar)"""
        if self._toast is None:
            self._toast = QLabel(self.stage)
            self._toast.setStyleSheet("/*dg-keep*/background:rgba(21,16,47,0.92); color:#F3EAF7; border:1px solid rgba(255,255,255,0.14);"
                                      " border-radius:8px; padding:6px 10px; font-size:12.5px;")
            self._toast_t = QTimer(self, singleShot=True, timeout=self._toast.hide)
        t = self._toast
        t.setText(text)
        t.adjustSize()
        t.move(14, self.stage.height() - t.height() - 14)
        t.show()
        t.raise_()
        self._toast_t.start(max(1200, ms))

    def _pop(self, btn, menu):
        menu.exec(btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 4)))

    def _volume_pop(self):
        m = QMenu(self)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 6)
        v.setSpacing(6)
        v.addWidget(self.vol, 0, Qt.AlignHCenter)
        mute = QPushButton(_t("Unmute") if self.audio.isMuted() else "Mute")
        mute.setFocusPolicy(Qt.NoFocus)
        mute.clicked.connect(lambda: (self.toggle_mute(), m.close()))
        v.addWidget(mute)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(w)
        m.addAction(wa)
        m.aboutToHide.connect(lambda: self.vol.setParent(None))
        self._pop(self.b_mute, m)

    def _list_menu(self, pos):
        m = QMenu(self)
        it = self.list.itemAt(pos)
        if it is not None:
            m.addAction(_t("Play"), lambda: self.play_index(self.list.row(it)))
            m.addAction(_t("Remove from the list"), self._remove_selected)
            m.addSeparator()
        m.addAction(_t("Add files …"), self.open_files)
        m.addAction(_t("Add a folder …"), self.open_folder)
        m.addSeparator()
        a = m.addAction(_t("Save play list …"), self.save_list)
        a.setEnabled(bool(self.items))
        a = m.addAction(_t("Clear the list"), self.clear_list)
        a.setEnabled(bool(self.items))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def _remove_selected(self):
        rows = sorted({self.list.row(i) for i in self.list.selectedItems()}, reverse=True)
        cur = self.order[self.pos_in_order] if 0 <= self.pos_in_order < len(self.order) else -1
        if cur in rows:
            self.stop()
        cur_p = self.items[cur] if 0 <= cur < len(self.items) and cur not in rows else None
        for r in rows:
            self.list.takeItem(r)
            del self.items[r]
        if not self.items:
            self.clear_list()
            return
        self._rebuild_order()
        self.pos_in_order = self.order.index(self.items.index(cur_p)) if cur_p in self.items else -1
        self._mark()
        self._enable()

    # lengths of the files in the list: read one after another with a silent player (no sound, no picture)
    def _probe_later(self):
        QTimer.singleShot(400, self._probe_next)

    def _probe_next(self):
        if self._prober is not None and getattr(self, "_probing", None):
            return
        todo = [p for p in self.items if p not in self.lengths and not p.startswith("http")]
        if not todo:
            return
        if self._prober is None:
            self._prober = QMediaPlayer(self)
            self._prober.durationChanged.connect(self._probed)
            self._prober.mediaStatusChanged.connect(lambda st: st == QMediaPlayer.InvalidMedia and self._probed(-1))
            self._probe_timer = QTimer(self, singleShot=True, interval=4000, timeout=lambda: self._probed(-1))
        self._probing = todo[0]
        self._prober.setSource(QUrl.fromLocalFile(todo[0]))
        self._probe_timer.start()

    def _probed(self, ms):
        p = getattr(self, "_probing", None)
        if p is None or (ms == 0):
            return
        self._probe_timer.stop()
        self._probing = None
        self._got_length(p, ms if ms > 0 else -1)
        QTimer.singleShot(0, self._probe_after)          # never change the source inside its own signal

    def _probe_after(self):
        self._prober.setSource(QUrl())
        QTimer.singleShot(50, self._probe_next)

    def _got_length(self, p, ms):
        self.lengths[p] = ms
        for r in range(self.list.count()):
            it = self.list.item(r)
            if it.toolTip() == p:
                it.setData(Qt.UserRole + 2, fmt_time(ms) if ms > 0 else "")

    def closeEvent(self, e):
        self._save_resume()
        self.st.setValue("volume", self.audio.volume())
        self.st.setValue("muted", "true" if self.audio.isMuted() else "false")
        self.st.setValue("repeat", self.repeat)
        self.st.setValue("shuffle", "true" if self.shuffle else "false")
        self.st.setValue("playlist", "true" if (self._side_was if self.full else self.side.isVisible()) else "false")
        self.st.setValue("resume", json.dumps(self.resume))
        if not self.full:
            self.st.setValue("geometry", self.saveGeometry())
        self.player.stop()
        e.accept()
        QTimer.singleShot(1200, lambda: os._exit(0))


def main():
    if "--version" in sys.argv:
        print(VERSION)
        return
    ui.mac_app_name(APP_NAME)
    app = QApplication(sys.argv)
    if ui.forward_to_running(SLUG, sys.argv[1:]):
        os._exit(0)
    ui.setup_app(app, APP_NAME, SLUG, ui.app_icon(HERE, SLUG), theme=True)
    from PySide6.QtCore import QObject

    class _Opener(QObject):          # macOS hands files to a program through an event (double-click, "Open with", dock drop)
        win = None
        pending = []

        def eventFilter(self, o, e):
            if e.type() == QEvent.FileOpen:
                if self.win is None:
                    self.pending.append(e.file())
                else:
                    self.win.open_paths([e.file()])
                return True
            return False
    opener = _Opener()
    if sys.platform == "darwin":      # only macOS sends these; elsewhere a filter on every event costs speed
        app.installEventFilter(opener)
    files = [a for a in sys.argv[1:] if os.path.exists(a) or a.startswith("http")]
    w = Main(files)
    opener.win = w
    w.show()
    if opener.pending:
        w.open_paths(opener.pending)
    ui.serve_single(SLUG, w, w.open_path)
    rc = app.exec()
    os._exit(rc)


if __name__ == "__main__":
    main()
