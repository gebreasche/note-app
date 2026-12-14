PALETTES = {
    "dark": dict(bg="#0a1411", side="#0d1b16", card="#112119", card2="#17301f", text="#e8f5ee", sub="#84a595",
                 accent="#22d37e", accent2="#43e898", on_accent="#04130b", border="#1d3b2c", input="#0e1c15",
                 danger="#ff6b6b", glow="#1d5a3c"),
    "light": dict(bg="#f1f7f3", side="#e3efe7", card="#ffffff", card2="#e6f2ea", text="#0f2118", sub="#58796a",
                  accent="#12a85f", accent2="#1bc472", on_accent="#ffffff", border="#cfe3d7", input="#ffffff",
                  danger="#d64545", glow="#9fd9b8"),
}


def stylesheet(theme: str) -> str:
    c = PALETTES.get(theme, PALETTES["dark"])
    return f"""
    QWidget {{ background: {c['bg']}; color: {c['text']}; font-size: 13px; }}
    QMainWindow, QDialog {{ background: {c['bg']}; }}
    QToolTip {{ background: {c['card2']}; color: {c['text']}; border: 1px solid {c['accent']}; padding: 4px; }}

    QFrame#sidebar {{ background: {c['side']}; border-right: 1px solid {c['border']}; }}
    QFrame#sidebar QLabel {{ background: transparent; }}
    QLabel#brand {{ font-size: 20px; font-weight: 800; letter-spacing: 0.5px; }}
    QLabel#tagline {{ color: {c['sub']}; font-size: 11px; }}
    QPushButton#nav {{ background: transparent; border: none; border-radius: 10px; text-align: left;
        padding: 11px 14px; font-size: 14px; font-weight: 600; color: {c['sub']}; }}
    QPushButton#nav:hover {{ background: {c['card']}; color: {c['text']}; }}
    QPushButton#nav:checked {{ background: {c['card2']}; color: {c['accent2']}; }}
    QPushButton#incog {{ background: transparent; border: 1px solid {c['border']}; border-radius: 10px;
        padding: 10px; color: {c['sub']}; font-weight: 600; }}
    QPushButton#incog:checked {{ background: {c['card2']}; border: 1px solid {c['accent']}; color: {c['accent2']}; }}

    QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 14px; }}
    QFrame#card:hover {{ border: 1px solid {c['glow']}; }}
    QFrame#card QLabel, QFrame#banner QLabel {{ background: transparent; }}
    QFrame#banner {{ background: {c['card2']}; border: 1px solid {c['accent']}; border-radius: 12px; }}
    QFrame#hero {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 16px; }}
    QFrame#hero QLabel, QFrame#hero QCheckBox {{ background: transparent; }}
    QLabel#thumb {{ background: {c['card2']}; border-radius: 8px; color: {c['accent']}; font-size: 20px; }}
    QLabel#sub {{ color: {c['sub']}; background: transparent; }}
    QLabel#title {{ font-weight: 600; font-size: 14px; background: transparent; }}
    QLabel#h1 {{ font-size: 22px; font-weight: 800; background: transparent; }}
    QLabel#empty {{ color: {c['sub']}; font-size: 15px; padding: 36px; background: transparent; }}
    QLabel#pct {{ color: {c['accent2']}; font-weight: 700; background: transparent; }}
    QLabel#err {{ color: {c['danger']}; background: transparent; }}

    QLineEdit, QPlainTextEdit, QComboBox, QTimeEdit, QSpinBox, QDoubleSpinBox {{
        background: {c['input']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 7px 10px;
        selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; }}
    QLineEdit#hero {{ font-size: 15px; padding: 13px 16px; border-radius: 12px; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 1px solid {c['accent']}; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['border']};
        selection-background-color: {c['accent']}; selection-color: {c['on_accent']}; outline: none; }}
    QMenu {{ background: {c['card']}; border: 1px solid {c['border']}; padding: 6px; }}
    QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent']}; color: {c['on_accent']}; }}

    QPushButton {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 8px 14px; }}
    QPushButton:hover {{ border-color: {c['accent']}; }}
    QPushButton:pressed {{ background: {c['border']}; }}
    QPushButton:disabled {{ color: {c['sub']}; }}
    QPushButton#primary {{ background: {c['accent']}; color: {c['on_accent']}; border: none; font-weight: 700; }}
    QPushButton#primary:hover {{ background: {c['accent2']}; }}
    QPushButton#big {{ padding: 13px 26px; font-size: 15px; border-radius: 12px; }}
    QPushButton#chip {{ border-radius: 16px; padding: 6px 15px; }}
    QPushButton#chip:hover {{ background: {c['accent']}; color: {c['on_accent']}; }}
    QPushButton#seg {{ border-radius: 12px; padding: 9px 18px; font-weight: 600; background: transparent; }}
    QPushButton#seg:checked {{ background: {c['accent']}; color: {c['on_accent']}; border: none; }}
    QTabWidget::pane {{ border: none; }}
    QTabBar {{ qproperty-drawBase: 0; }}
    QTabBar::tab {{ background: {c['card']}; color: {c['sub']}; padding: 7px 12px; margin-right: 3px;
        border-top-left-radius: 8px; border-top-right-radius: 8px; max-width: 220px; }}
    QTabBar::tab:selected {{ background: {c['card2']}; color: {c['accent2']}; }}
    QTabBar::tab:hover {{ color: {c['text']}; }}
    QTabBar::close-button {{ subcontrol-position: right; }}
    QPushButton#danger:hover {{ border-color: {c['danger']}; color: {c['danger']}; }}

    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {c['border']};
        background: {c['input']}; }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border: 1px solid {c['accent']}; }}
    QCheckBox {{ background: transparent; spacing: 8px; }}

    QProgressBar {{ background: {c['card2']}; border: none; border-radius: 5px; }}
    QProgressBar::chunk {{ border-radius: 5px;
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {c['accent']}, stop:1 {c['accent2']}); }}

    QScrollArea {{ border: none; background: transparent; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ width: 10px; background: transparent; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: {c['glow']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QStatusBar {{ color: {c['sub']}; background: {c['side']}; }}
    QTableWidget {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px;
        gridline-color: {c['border']}; selection-background-color: {c['card2']}; selection-color: {c['text']}; }}
    QTableWidget::item {{ padding: 4px; }}
    QHeaderView::section {{ background: {c['card2']}; color: {c['sub']}; padding: 7px; border: none; font-weight: 600; }}
    QDoubleSpinBox {{ background: {c['input']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 7px 10px; }}
    QListWidget {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 4px; }}
    QListWidget::item {{ padding: 6px; border-radius: 6px; }}
    QListWidget::item:hover {{ background: {c['card2']}; }}
    QSlider::groove:horizontal {{ height: 5px; background: {c['card2']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {c['accent']}; width: 14px; margin: -5px 0; border-radius: 7px; }}
    QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
    """
