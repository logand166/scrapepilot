"""Colour palette and Qt style sheet for the ScrapePilot desktop app."""

from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QWidget

from ..config import app_dir

_CHECK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="none" '
    'stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
    '<polyline points="3.5 8.5 6.5 11.5 12.5 4.5"/></svg>'
)

COLORS: dict[str, str] = {
    "bg": "#F1F5F9",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "border": "#E2E8F0",
    "border_strong": "#CBD5E1",
    "text": "#0F172A",
    "text_soft": "#334155",
    "text_muted": "#64748B",
    "text_faint": "#94A3B8",
    "primary": "#4F46E5",
    "primary_hover": "#4338CA",
    "primary_dark": "#3730A3",
    "primary_soft": "#EEF2FF",
    "primary_soft_border": "#C7D2FE",
    "success": "#059669",
    "success_soft": "#ECFDF5",
    "warning": "#B45309",
    "warning_soft": "#FFFBEB",
    "danger": "#B91C1C",
    "danger_soft": "#FEF2F2",
    "sidebar": "#0F172A",
    "sidebar_hover": "#1E293B",
    "sidebar_text": "#CBD5E1",
    "sidebar_muted": "#64748B",
}


def repolish(widget: QWidget) -> None:
    """Re-apply the style sheet after changing a dynamic Qt property."""
    style = widget.style()
    if style is None:
        return
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


STYLESHEET = """
QWidget {
    color: #0F172A;
    font-size: 10pt;
}
QMainWindow, QWidget#Root {
    background: #F1F5F9;
}
QStackedWidget, QWidget#PageBody, QWidget#PageHeader, QWidget#Transparent {
    background: transparent;
}
QScrollArea#PageScroll {
    background: transparent;
    border: none;
}
QScrollArea#PageScroll > QWidget > QWidget {
    background: transparent;
}

/* ---------- Sidebar ---------- */
QFrame#Sidebar {
    background: #0F172A;
    border: none;
}
QFrame#Sidebar QLabel {
    background: transparent;
    color: #CBD5E1;
}
QLabel#BrandName {
    color: #FFFFFF;
    font-size: 15pt;
    font-weight: 700;
}
QLabel#BrandCaption {
    color: #94A3B8;
    font-size: 8.4pt;
}
QLabel#SidebarSection {
    color: #64748B;
    font-size: 8.2pt;
    font-weight: 700;
    letter-spacing: 1px;
}
QPushButton[nav="true"] {
    background: transparent;
    color: #CBD5E1;
    border: none;
    border-radius: 8px;
    text-align: left;
    padding: 10px 12px;
    font-size: 10.2pt;
    font-weight: 500;
}
QPushButton[nav="true"]:hover {
    background: #1E293B;
    color: #FFFFFF;
}
QPushButton[nav="true"][active="true"] {
    background: #1E293B;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton[nav="true"][active="true"]:focus {
    outline: none;
}
QFrame#SidebarDivider {
    background: #1E293B;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QFrame#SidebarTip {
    background: #1E293B;
    border: 1px solid #334155;
    border-radius: 10px;
}
QFrame#SidebarTip QLabel {
    color: #94A3B8;
    font-size: 8.6pt;
}
QLabel#SidebarFooter {
    color: #64748B;
    font-size: 8.5pt;
}
QPushButton[sidebarLink="true"] {
    background: transparent;
    border: none;
    color: #A5B4FC;
    text-align: left;
    padding: 2px 0;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton[sidebarLink="true"]:hover {
    color: #E0E7FF;
}

/* ---------- Cards & labels ---------- */
QFrame[card="true"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}
QFrame[card="true"] QLabel {
    background: transparent;
}
QFrame[softbox="true"] {
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}
QFrame[softbox="true"] QLabel {
    background: transparent;
}
QFrame[divider="true"] {
    background: #E2E8F0;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QLabel[role="title"] {
    font-size: 20pt;
    font-weight: 700;
    color: #0F172A;
}
QLabel[role="subtitle"] {
    font-size: 10pt;
    color: #64748B;
}
QLabel[role="section"] {
    font-size: 11.5pt;
    font-weight: 600;
    color: #0F172A;
}
QLabel[role="steptitle"] {
    font-size: 11pt;
    font-weight: 600;
    color: #0F172A;
}
QLabel[role="muted"] {
    color: #64748B;
    font-size: 9.3pt;
}
QLabel[role="hint"] {
    color: #94A3B8;
    font-size: 8.7pt;
}
QLabel[role="field"] {
    color: #334155;
    font-weight: 600;
    font-size: 9.2pt;
}
QLabel[role="value"] {
    color: #0F172A;
    font-size: 10pt;
}
QLabel[role="mono"] {
    font-family: Consolas;
    color: #475569;
    font-size: 9.2pt;
}
QLabel[role="steptitle"] {
    font-size: 11pt;
    font-weight: 600;
}
QLabel[role="stepnum"] {
    background: #E0E7FF;
    color: #3730A3;
    border: 1px solid #C7D2FE;
    border-radius: 12px;
    font-size: 8.8pt;
    font-weight: 700;
    min-width: 24px;
    max-width: 24px;
    min-height: 24px;
    max-height: 24px;
}
QLabel[role="pill"] {
    background: #EEF2FF;
    color: #4338CA;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 8.6pt;
    font-weight: 600;
}
QLabel[role="pill-muted"] {
    background: #F1F5F9;
    color: #475569;
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 8.6pt;
    font-weight: 600;
}
QLabel[role="statlabel"] {
    color: #64748B;
    font-size: 8.6pt;
    font-weight: 600;
}
QLabel[role="statvalue"] {
    color: #0F172A;
    font-size: 17pt;
    font-weight: 700;
}
QFrame[stat="true"] {
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 10px;
}
QLabel[role="emptytitle"] {
    color: #334155;
    font-size: 11pt;
    font-weight: 600;
}
QLabel[role="emptytext"] {
    color: #64748B;
    font-size: 9.4pt;
}

/* ---------- Buttons ---------- */
QPushButton {
    background: #FFFFFF;
    color: #0F172A;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 7px 14px;
    font-weight: 600;
    font-size: 9.4pt;
    min-height: 20px;
}
QPushButton:hover {
    background: #F8FAFC;
    border-color: #94A3B8;
}
QPushButton:pressed {
    background: #F1F5F9;
}
QPushButton:focus {
    outline: none;
}
QPushButton:disabled {
    background: #F1F5F9;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QPushButton[variant="primary"] {
    background: #4F46E5;
    color: #FFFFFF;
    border: 1px solid #4F46E5;
}
QPushButton[variant="primary"]:hover {
    background: #4338CA;
    border-color: #4338CA;
}
QPushButton[variant="primary"]:pressed {
    background: #3730A3;
}
QPushButton[variant="primary"]:disabled {
    background: #C7D2FE;
    border-color: #C7D2FE;
    color: #FFFFFF;
}
QPushButton[variant="ghost"] {
    background: transparent;
    border: 1px solid transparent;
    color: #475569;
}
QPushButton[variant="ghost"]:hover {
    background: #E2E8F0;
    color: #0F172A;
}
QPushButton[variant="ghost"]:disabled {
    background: transparent;
    color: #94A3B8;
}
QPushButton[variant="danger"] {
    background: #FFFFFF;
    border: 1px solid #FECACA;
    color: #B91C1C;
}
QPushButton[variant="danger"]:hover {
    background: #FEF2F2;
    border-color: #F87171;
}
QPushButton[variant="danger"]:disabled {
    background: #F8FAFC;
    border-color: #E2E8F0;
    color: #94A3B8;
}
QPushButton[variant="success"] {
    background: #ECFDF5;
    border: 1px solid #A7F3D0;
    color: #047857;
}
QPushButton[variant="success"]:hover {
    background: #D1FAE5;
}

/* ---------- Inputs ---------- */
QLineEdit, QComboBox, QSpinBox {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 21px;
    color: #0F172A;
    selection-background-color: #C7D2FE;
    selection-color: #1E1B4B;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover {
    border-color: #94A3B8;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid #6366F1;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background: #F8FAFC;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QLineEdit[invalid="true"] {
    border: 1px solid #DC2626;
    background: #FEF2F2;
}
QComboBox::drop-down {
    border: none;
    width: 26px;
}
QComboBox::down-arrow {
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #64748B;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    selection-background-color: #EEF2FF;
    selection-color: #0F172A;
    outline: 0;
    padding: 4px;
}
QSpinBox::up-button, QSpinBox::down-button {
    width: 20px;
    border: none;
    background: #F8FAFC;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background: #E2E8F0;
}
QSpinBox::up-arrow {
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-bottom: 5px solid #64748B;
}
QSpinBox::down-arrow {
    width: 0;
    height: 0;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #64748B;
}
QCheckBox {
    spacing: 8px;
    color: #334155;
    font-size: 9.6pt;
}
QCheckBox:disabled {
    color: #94A3B8;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #94A3B8;
    border-radius: 4px;
    background: #FFFFFF;
}
QCheckBox::indicator:hover {
    border-color: #6366F1;
}
QCheckBox::indicator:checked {
    background: #4F46E5;
    border-color: #4F46E5;
    image: url(__CHECK_ICON__);
}
QCheckBox::indicator:disabled {
    background: #F1F5F9;
    border-color: #E2E8F0;
}
QCheckBox::indicator:checked:disabled {
    background: #C7D2FE;
    border-color: #C7D2FE;
}
QRadioButton {
    spacing: 8px;
    color: #334155;
}

/* ---------- Tables ---------- */
QTableWidget {
    background: #FFFFFF;
    alternate-background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    gridline-color: transparent;
    selection-background-color: #EEF2FF;
    selection-color: #1E1B4B;
    font-size: 9.3pt;
    outline: 0;
}
QTableWidget::item {
    padding: 6px 8px;
    border: none;
}
QTableWidget::item:selected {
    background: #EEF2FF;
    color: #1E1B4B;
}
QHeaderView::section {
    background: #F8FAFC;
    color: #475569;
    font-weight: 600;
    font-size: 8.9pt;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    padding: 8px 10px;
}
QTableCornerButton::section {
    background: #F8FAFC;
    border: none;
    border-bottom: 1px solid #E2E8F0;
}

/* ---------- Progress & console ---------- */
QProgressBar {
    background: #E2E8F0;
    border: none;
    border-radius: 4px;
    min-height: 8px;
    max-height: 8px;
}
QProgressBar::chunk {
    background: #4F46E5;
    border-radius: 4px;
}
QPlainTextEdit#Console {
    background: #0B1220;
    color: #E2E8F0;
    border: 1px solid #1E293B;
    border-radius: 8px;
    padding: 8px;
    font-family: Consolas;
    font-size: 9.2pt;
    selection-background-color: #334155;
}

/* ---------- Banners ---------- */
QFrame[banner="true"] {
    border-radius: 8px;
    border: 1px solid #E2E8F0;
    background: #F8FAFC;
}
QFrame[banner="true"][kind="info"] {
    background: #EEF2FF;
    border-color: #C7D2FE;
}
QFrame[banner="true"][kind="success"] {
    background: #ECFDF5;
    border-color: #A7F3D0;
}
QFrame[banner="true"][kind="warning"] {
    background: #FFFBEB;
    border-color: #FDE68A;
}
QFrame[banner="true"][kind="error"] {
    background: #FEF2F2;
    border-color: #FECACA;
}
QFrame[banner="true"] QLabel {
    background: transparent;
    color: #0F172A;
    font-size: 9.4pt;
}
QFrame[banner="true"] QPushButton {
    padding: 4px 10px;
    font-size: 8.8pt;
    min-height: 16px;
}

/* ---------- Splitter & scrollbars ---------- */
QSplitter::handle {
    background: transparent;
    width: 12px;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 4px;
    min-width: 30px;
}
QScrollBar::handle:horizontal:hover {
    background: #94A3B8;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

/* ---------- Status bar ---------- */
QStatusBar {
    background: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #64748B;
    font-size: 9pt;
}
QStatusBar::item {
    border: none;
}
QLabel#StatusText {
    color: #475569;
    font-size: 9pt;
}
QLabel#StatusMeta {
    color: #94A3B8;
    font-size: 9pt;
}

/* ---------- Tooltips & dialogs ---------- */
QToolTip {
    background: #0F172A;
    color: #F8FAFC;
    border: none;
    padding: 5px 8px;
    font-size: 9pt;
}
QMessageBox {
    background: #FFFFFF;
}
QDialog {
    background: #F8FAFC;
}
QTextBrowser, QPlainTextEdit#JsonView {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 8px;
    font-family: Consolas;
    font-size: 9.2pt;
}
QMenu {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    padding: 4px;
}
QMenu::item {
    padding: 6px 18px;
    border-radius: 4px;
}
QMenu::item:selected {
    background: #EEF2FF;
    color: #1E1B4B;
}

/* ---------- Hero & dashboard ---------- */
QFrame#HeroCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4F46E5, stop:1 #3730A3);
    border: none;
    border-radius: 14px;
}
QFrame#HeroCard QLabel {
    background: transparent;
    color: #E0E7FF;
}
QFrame#HeroCard QLabel#HeroEyebrow {
    color: #C7D2FE;
    font-size: 8.6pt;
    font-weight: 700;
    letter-spacing: 1.2px;
}
QFrame#HeroCard QLabel#HeroTitle {
    color: #FFFFFF;
    font-size: 21pt;
    font-weight: 700;
}
QFrame#HeroCard QLabel#HeroSubtitle {
    color: #E0E7FF;
    font-size: 10.2pt;
}
QFrame#HeroCard QLabel#HeroMark {
    background: #FFFFFF;
    color: #4338CA;
    border-radius: 20px;
    font-size: 30pt;
    font-weight: 700;
}
QPushButton#HeroPrimary {
    background: #FFFFFF;
    color: #3730A3;
    border: 1px solid #FFFFFF;
    border-radius: 8px;
    padding: 9px 16px;
    font-size: 9.8pt;
    font-weight: 700;
}
QPushButton#HeroPrimary:hover {
    background: #EEF2FF;
    border-color: #EEF2FF;
}
QPushButton#HeroPrimary:pressed {
    background: #E0E7FF;
}
QPushButton#HeroSecondary {
    background: rgba(255, 255, 255, 0.10);
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 0.35);
    border-radius: 8px;
    padding: 9px 16px;
    font-size: 9.8pt;
    font-weight: 600;
}
QPushButton#HeroSecondary:hover {
    background: rgba(255, 255, 255, 0.20);
}
QPushButton#LinkButton {
    background: transparent;
    border: none;
    padding: 2px 0;
    color: #4F46E5;
    font-size: 9.2pt;
    font-weight: 600;
    text-align: left;
}
QPushButton#LinkButton:hover {
    color: #3730A3;
}

/* ---------- Tabs ---------- */
QTabWidget::pane {
    border: none;
    background: transparent;
    top: -1px;
}
QTabBar {
    background: transparent;
    qproperty-drawBase: 0;
}
QTabBar::tab {
    background: transparent;
    color: #64748B;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 8px 14px;
    margin-right: 4px;
    font-size: 9.6pt;
    font-weight: 600;
}
QTabBar::tab:hover {
    color: #0F172A;
}
QTabBar::tab:selected {
    color: #4338CA;
    border-bottom: 2px solid #4F46E5;
}
QTabWidget::tab-bar {
    alignment: left;
}

/* ---------- Dialogs ---------- */
QDialog QLabel#DialogTitle {
    color: #0F172A;
    font-size: 15pt;
    font-weight: 700;
    background: transparent;
}
QDialog QLabel#DialogSubtitle {
    color: #64748B;
    font-size: 9.4pt;
    background: transparent;
}
QDialog QFrame#DialogBody {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
}
QDialog QFrame#DialogBody QLabel {
    background: transparent;
}
QComboBox:disabled {
    background: #F8FAFC;
    color: #94A3B8;
}
QComboBox::down-arrow:disabled {
    border-top-color: #CBD5E1;
}
"""


def _write_check_icon() -> str:
    """Write the small check-mark SVG used by styled check boxes. Returns a QSS-ready path or ''."""
    try:
        assets = app_dir() / "assets"
        assets.mkdir(parents=True, exist_ok=True)
        target = assets / "check.svg"
        if not target.is_file() or target.read_text(encoding="utf-8") != _CHECK_SVG:
            target.write_text(_CHECK_SVG, encoding="utf-8")
        return target.as_posix()
    except OSError:
        return ""


def build_stylesheet(check_icon_path: str = "") -> str:
    replacement = f"url({check_icon_path})" if check_icon_path else "none"
    return STYLESHEET.replace("url(__CHECK_ICON__)", replacement)


def apply_theme(app: QApplication) -> None:
    """Apply the Fusion style, the Segoe UI font, and the ScrapePilot style sheet."""
    app.setStyle("Fusion")
    font = QFont("Segoe UI", 10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet(_write_check_icon()))
