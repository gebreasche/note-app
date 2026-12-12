def stylesheet(dark: bool) -> str:
    if dark:
        c = dict(bg="#14161c", card="#1d2029", card2="#252936", text="#e8eaf0", sub="#9aa1b2",
                 accent="#ff3d57", accent2="#ff5c72", border="#2e3342", input="#1a1d26")
    else:
        c = dict(bg="#f3f4f8", card="#ffffff", card2="#eceef5", text="#1b1e27", sub="#667085",
                 accent="#e8223f", accent2="#ff3d57", border="#d9dce6", input="#ffffff")
    return f"""
    QWidget {{ background: {c['bg']}; color: {c['text']}; font-size: 13px; }}
    QMainWindow, QDialog {{ background: {c['bg']}; }}
    QCheckBox {{ background: transparent; }}
    QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QFrame#card QLabel, QFrame#banner QLabel {{ background: transparent; }}
    QFrame#banner {{ background: {c['card2']}; border: 1px solid {c['accent']}; border-radius: 8px; }}
    QLabel#thumb {{ background: {c['card2']}; border-radius: 6px; color: {c['sub']}; font-size: 18px; }}
    QLabel#sub {{ color: {c['sub']}; background: transparent; }}
    QLabel#title {{ font-weight: 600; font-size: 14px; background: transparent; }}
    QLabel#empty {{ color: {c['sub']}; font-size: 15px; padding: 40px; }}
    QLineEdit, QPlainTextEdit, QComboBox, QTimeEdit, QSpinBox {{
        background: {c['input']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 6px 8px; }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border: 1px solid {c['accent']}; }}
    QComboBox QAbstractItemView {{ background: {c['card']}; selection-background-color: {c['accent']}; }}
    QPushButton {{ background: {c['card2']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 6px 12px; }}
    QPushButton:hover {{ border-color: {c['accent']}; }}
    QPushButton:disabled {{ color: {c['sub']}; }}
    QPushButton#primary {{ background: {c['accent']}; color: white; border: none; font-weight: 600; }}
    QPushButton#primary:hover {{ background: {c['accent2']}; }}
    QPushButton#chip {{ border-radius: 14px; padding: 5px 14px; }}
    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{ background: transparent; padding: 10px 18px; color: {c['sub']}; font-weight: 600;
        border-bottom: 3px solid transparent; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 3px solid {c['accent']}; }}
    QProgressBar {{ background: {c['card2']}; border: none; border-radius: 4px; height: 8px; }}
    QProgressBar::chunk {{ background: {c['accent']}; border-radius: 4px; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ width: 10px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QStatusBar {{ color: {c['sub']}; }}
    QListWidget {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 6px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {c['card2']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {c['accent']}; width: 12px; margin: -5px 0; border-radius: 6px; }}
    QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
    """
