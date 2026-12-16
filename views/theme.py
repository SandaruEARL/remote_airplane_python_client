LIGHT = dict(bg="#F3F6FB", side="#E8EEF8", surface="#FFFFFF", raised="#EDF2FA", line="#D0DAEA",
             text="#101828", muted="#5B6B84", accent="#1F5FD6", on_accent="#FFFFFF",
             ok="#1B7F4B", warn="#8A5A00", bad="#BA1A1A")
DARK = dict(bg="#000000", side="#08090B", surface="#0F1013", raised="#1A1C21", line="#2A2D34",
            text="#EAF2FF", muted="#8FA3BF", accent="#8EC5FF", on_accent="#001A33",
            ok="#6FD39A", warn="#FFC857", bad="#FF8A80")

QSS = """
QWidget {{ background:{bg}; color:{text}; font-size:10pt; }}
#side {{ background:{side}; }}  #side QLabel {{ background:{side}; }}
#card {{ background:{surface}; border:1px solid {line}; border-radius:12px; }}
#card QLabel {{ background:transparent; }}
#title {{ font-size:20pt; font-weight:bold; }}  #brand {{ font-size:14pt; font-weight:bold; }}
#ip {{ font-family:Consolas,monospace; font-size:30pt; font-weight:bold; }}
#muted {{ color:{muted}; }}
QPushButton {{ background:{raised}; border:1px solid {line}; border-radius:8px; padding:8px 16px; }}
QPushButton:hover {{ border-color:{accent}; }}  QPushButton:disabled {{ color:{muted}; }}
QPushButton#primary {{ background:{accent}; color:{on_accent}; font-weight:bold; }}
QPushButton#nav {{ background:transparent; border:none; text-align:left; color:{muted}; }}
QPushButton#nav:checked {{ background:{raised}; color:{accent}; font-weight:bold; }}
QLineEdit, QSpinBox, QPlainTextEdit {{ background:{raised}; border:1px solid {line}; border-radius:8px; padding:6px; }}
QLineEdit:focus, QSpinBox:focus {{ border-color:{accent}; }}
QProgressBar {{ background:{raised}; border:none; max-height:4px; }}  QProgressBar::chunk {{ background:{accent}; }}
"""
