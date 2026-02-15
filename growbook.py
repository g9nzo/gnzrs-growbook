import sys
import os
import sqlite3
import shutil
import ftplib
import time
import re
import zipfile
import csv 
from datetime import datetime, timedelta
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QCalendarWidget, QLabel, QPushButton, 
                             QDialog, QTabWidget, QFormLayout, QLineEdit, 
                             QDoubleSpinBox, QTextEdit, QListWidget, QFileDialog, 
                             QMessageBox, QGroupBox, QScrollArea, QListWidgetItem,
                             QComboBox, QDateEdit, QSplashScreen, QDialogButtonBox,
                             QCheckBox, QSlider, QInputDialog, QProgressBar)
from PyQt6.QtCore import QDate, Qt, pyqtSignal, QTimer, QSize
from PyQt6.QtGui import QFont, QColor, QTextCharFormat, QPixmap, QPainter

# Matplotlib Check
try:
    import matplotlib
    matplotlib.use('QtAgg')
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    MATPLOTLIB_AVAILABLE = True
except ImportError:
    MATPLOTLIB_AVAILABLE = False

# --- KONFIGURATION & DATENBANK ---
DB_NAME = "growbook_data.db"
APP_NAME = "gnzRs Growbook"
DEV_NAME = "Michael 'g9nzo' K."
DEV_EMAIL = "g9nzoooo@gmail.com"
VERSION = "2.7 (Water Alarm)"
LOGO_FILE = "growbook.jpg"

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS plants (id INTEGER PRIMARY KEY, name TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_logs (date TEXT, plant_id INTEGER, height REAL, temp REAL, hum REAL, notes TEXT, PRIMARY KEY (date, plant_id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_photos (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, file_path TEXT, name TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS todos (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, task TEXT, done INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS harvests (plant_id INTEGER PRIMARY KEY, wet_weight REAL, dry_weight REAL, harvest_date TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_env (date TEXT PRIMARY KEY, temp REAL, hum REAL)''')
    c.execute('''CREATE TABLE IF NOT EXISTS fertilizer_presets (name TEXT PRIMARY KEY, content TEXT)''')

    try: c.execute("ALTER TABLE plants ADD COLUMN start_date TEXT")
    except sqlite3.OperationalError: pass
    try: c.execute("ALTER TABLE plants ADD COLUMN breeder TEXT")
    except sqlite3.OperationalError: pass
    try: c.execute("ALTER TABLE plants ADD COLUMN genetics TEXT")
    except sqlite3.OperationalError: pass
    try: c.execute("ALTER TABLE plants ADD COLUMN flower_time TEXT")
    except sqlite3.OperationalError: pass

    new_cols = [("ph", "REAL"), ("ec", "REAL"), ("water", "REAL"), ("fertilizer", "TEXT"), ("light", "TEXT"), ("phase", "TEXT")]
    for col_name, col_type in new_cols:
        try: c.execute(f"ALTER TABLE daily_logs ADD COLUMN {col_name} {col_type}")
        except sqlite3.OperationalError: pass

    c.execute("SELECT count(*) FROM daily_env")
    if c.fetchone()[0] == 0:
        c.execute("SELECT DISTINCT date FROM daily_logs")
        all_dates = c.fetchall()
        for row in all_dates:
            d = row[0]
            c.execute("SELECT AVG(temp), AVG(hum) FROM daily_logs WHERE date=?", (d,))
            avg_res = c.fetchone()
            if avg_res and avg_res[0] is not None:
                c.execute("INSERT OR IGNORE INTO daily_env (date, temp, hum) VALUES (?, ?, ?)", (d, avg_res[0], avg_res[1]))

    c.execute("SELECT count(*) FROM plants")
    if c.fetchone()[0] == 0:
        for i in range(1, 11):
            c.execute("INSERT INTO plants (id, name, start_date) VALUES (?, ?, ?)", (i, f"Pflanze #{i}", QDate.currentDate().toString("yyyy-MM-dd")))
    
    defaults = {
        "plant_count": "10", "lamp": "LED 200W", "ventilation": "",
        "kwh_price": "35", "light_hours": "18",
        "ftp_host": "", "ftp_user": "", "ftp_pass": "", "ftp_path": "/"
    }
    for key, val in defaults.items():
        c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, val))
    
    conn.commit()
    conn.close()

def get_setting(key):
    conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("SELECT value FROM settings WHERE key=?", (key,)); res = c.fetchone(); conn.close()
    return res[0] if res else ""

def set_setting(key, value):
    conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value))); conn.commit(); conn.close()

def get_total_watts():
    s_lamp = get_setting("lamp"); s_vent = get_setting("ventilation"); w_lamp = 0; w_vent = 0
    match_l = re.search(r'(\d+)', s_lamp); match_v = re.search(r'(\d+)', s_vent)
    if match_l: w_lamp = int(match_l.group(1))
    if match_v: w_vent = int(match_v.group(1))
    return w_lamp + w_vent

# --- SPEZIAL KLASSEN ---
class ClickableLabel(QLabel):
    clicked = pyqtSignal()
    def mousePressEvent(self, event): self.clicked.emit(); super().mousePressEvent(event)

class QuietDateEdit(QDateEdit):
    def wheelEvent(self, event): event.ignore()

# --- STYLESHEET ---
STYLESHEET = """
QMainWindow, QDialog { background-color: #1a1a1a; color: #e0e0e0; }
QCalendarWidget QWidget { alternate-background-color: #2e2e2e; }
QCalendarWidget QAbstractItemView:enabled { 
    color: #ffffff; 
    background-color: #1a1a1a; 
    selection-background-color: #4CAF50; 
    selection-color: black; 
}
QToolTip { border: 1px solid #4CAF50; background-color: #222; color: white; padding: 5px; opacity: 230; }
QGroupBox { border: 1px solid #4CAF50; border-radius: 5px; margin-top: 10px; font-weight: bold; color: #4CAF50; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 3px; }
QPushButton { background-color: #2E7D32; color: white; border: none; padding: 8px 15px; border-radius: 4px; font-weight: bold; }
QPushButton:hover { background-color: #4CAF50; }
QLineEdit, QTextEdit, QDoubleSpinBox, QComboBox, QDateEdit { background-color: #333; border: 1px solid #555; color: white; padding: 4px; border-radius: 3px; }
QTabWidget::pane { border: 1px solid #444; }
QTabBar::tab { background: #222; color: #aaa; padding: 8px 20px; }
QTabBar::tab:selected { background: #2E7D32; color: white; }
QListWidget { background-color: #222; border: 1px solid #444; }
QProgressBar { border: 1px solid #555; border-radius: 3px; text-align: center; }
QProgressBar::chunk { background-color: #6A1B9A; width: 10px; } 
QLabel { color: #ddd; }
"""

# --- TANK RECHNER ---
class TankDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Tank Rechner 🧮")
        self.resize(300, 200)
        layout = QFormLayout(self)
        self.sb_tank = QDoubleSpinBox(); self.sb_tank.setRange(0, 500); self.sb_tank.setSuffix(" L"); self.sb_tank.setValue(10)
        self.sb_dose = QDoubleSpinBox(); self.sb_dose.setRange(0, 100); self.sb_dose.setSuffix(" ml/L"); self.sb_dose.setValue(1.0)
        self.lbl_result = QLabel("Ergebnis: ...")
        self.lbl_result.setStyleSheet("font-size: 16px; font-weight: bold; color: #4CAF50;")
        layout.addRow("Tankgröße:", self.sb_tank)
        layout.addRow("Dosierung:", self.sb_dose)
        layout.addRow(self.lbl_result)
        self.sb_tank.valueChanged.connect(self.calc); self.sb_dose.valueChanged.connect(self.calc); self.calc()
    def calc(self):
        res = self.sb_tank.value() * self.sb_dose.value()
        self.lbl_result.setText(f"Menge: {res:.1f} ml")

# --- ABOUT DIALOG ---
class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Über {APP_NAME}")
        self.resize(400, 400)
        layout = QVBoxLayout(self)
        info_text = f"""<center><h2>{APP_NAME}</h2><p>Version: {VERSION}</p><br><br>Developed by:<br><b style='font-size:16px'>{DEV_NAME}</b><br><br><a href='mailto:{DEV_EMAIL}' style='color:#4CAF50'>{DEV_EMAIL}</a></center>"""
        lbl_info = QLabel(info_text); lbl_info.setOpenExternalLinks(True); lbl_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_info.setStyleSheet("QLabel { background-color: rgba(0, 0, 0, 180); color: white; border-radius: 15px; padding: 20px; }")
        layout.addStretch(); layout.addWidget(lbl_info); layout.addStretch()
    def paintEvent(self, event):
        painter = QPainter(self)
        if os.path.exists(LOGO_FILE): painter.drawPixmap(self.rect(), QPixmap(LOGO_FILE))
        else: painter.fillRect(self.rect(), QColor("#1a1a1a"))

# --- KINO DIALOG ---
class CinemaDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Wachstums-Kino 🎬"); self.resize(800, 700); self.layout = QVBoxLayout(self)
        self.image_label = QLabel("Lade Fotos..."); self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter); self.layout.addWidget(self.image_label)
        ctrl_layout = QHBoxLayout()
        self.btn_play = QPushButton("▶ Play"); self.btn_play.clicked.connect(self.toggle_play)
        self.slider = QSlider(Qt.Orientation.Horizontal); self.slider.setRange(100, 2000); self.slider.setValue(500); self.slider.setInvertedAppearance(True)
        ctrl_layout.addWidget(self.btn_play); ctrl_layout.addWidget(QLabel("Speed:")); ctrl_layout.addWidget(self.slider)
        self.lbl_date = QLabel(""); ctrl_layout.addWidget(self.lbl_date); self.layout.addLayout(ctrl_layout)
        self.photos = []; self.current_idx = 0; self.timer = QTimer(); self.timer.timeout.connect(self.next_image)
        self.load_photos(); self.show_image()
    def load_photos(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("SELECT file_path, date, name FROM daily_photos ORDER BY date ASC"); self.photos = c.fetchall(); conn.close()
        if not self.photos: self.image_label.setText("Keine Fotos vorhanden."); self.btn_play.setEnabled(False)
    def show_image(self):
        if not self.photos: return
        path, date, name = self.photos[self.current_idx]
        if os.path.exists(path):
            pix = QPixmap(path); self.image_label.setPixmap(pix.scaled(self.image_label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            self.lbl_date.setText(f"{date} - {name} ({self.current_idx + 1}/{len(self.photos)})")
        else: self.image_label.setText(f"Bild fehlt: {name}")
    def toggle_play(self):
        if self.timer.isActive(): self.timer.stop(); self.btn_play.setText("▶ Play")
        else: self.timer.start(self.slider.value()); self.btn_play.setText("⏸ Pause")
    def next_image(self):
        self.current_idx = (self.current_idx + 1) % len(self.photos)
        self.show_image(); self.timer.setInterval(self.slider.value())

# --- ERNTE DIALOG ---
class HarvestDialog(QDialog):
    def __init__(self, plant_id, plant_name, start_date_str, parent=None):
        super().__init__(parent); self.plant_id = plant_id; self.start_date_str = start_date_str
        self.setWindowTitle(f"Ernte: {plant_name}"); self.resize(350, 350); layout = QFormLayout(self)
        conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("SELECT wet_weight, dry_weight FROM harvests WHERE plant_id=?", (plant_id,)); res = c.fetchone(); conn.close()
        self.sb_wet = QDoubleSpinBox(); self.sb_wet.setRange(0, 5000); self.sb_wet.setSuffix(" g"); self.sb_dry = QDoubleSpinBox(); self.sb_dry.setRange(0, 5000); self.sb_dry.setSuffix(" g");
        if res: self.sb_wet.setValue(res[0]); self.sb_dry.setValue(res[1])
        layout.addRow("Nassgewicht (Frisch):", self.sb_wet); layout.addRow("Trockengewicht:", self.sb_dry); self.lbl_info = QLabel(""); layout.addRow(self.lbl_info)
        self.sb_wet.valueChanged.connect(self.calc_stats); self.sb_dry.valueChanged.connect(self.calc_stats)
        btn_save = QPushButton("Speichern"); btn_save.clicked.connect(self.save); layout.addWidget(btn_save); self.calc_stats()
    def calc_stats(self):
        wet = self.sb_wet.value(); dry = self.sb_dry.value(); txt = ""
        if wet > 0 and dry > 0: loss = ((wet - dry) / wet) * 100; txt += f"Gewichtsverlust: {loss:.1f} %\n"
        try:
            kwh_price = float(get_setting("kwh_price")); hours = float(get_setting("light_hours")); watts = get_total_watts(); plant_count = int(get_setting("plant_count"))
            if self.start_date_str and plant_count > 0:
                start = QDate.fromString(self.start_date_str, "yyyy-MM-dd"); end = QDate.currentDate(); days = start.daysTo(end)
                if days > 0:
                    total_kwh = (watts * hours * days) / 1000; total_cost = total_kwh * (kwh_price / 100); cost_per_plant = total_cost / plant_count
                    txt += f"\n--- Wirtschaftlichkeit ---\nDauer: {days} Tage\nStromkosten (Anteil): {cost_per_plant:.2f} €\n"
                    if dry > 0: price_per_gram = cost_per_plant / dry; txt += f"<b>Preis pro Gramm: {price_per_gram:.2f} €</b>"
        except: pass
        self.lbl_info.setText(txt)
    def save(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO harvests (plant_id, wet_weight, dry_weight, harvest_date) VALUES (?, ?, ?, ?)", (self.plant_id, self.sb_wet.value(), self.sb_dry.value(), QDate.currentDate().toString("yyyy-MM-dd")))
        conn.commit(); conn.close(); self.accept()

# --- STATISTIK ---
class StatsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Grow Statistiken"); self.resize(1000, 700); layout = QVBoxLayout(self)
        if not MATPLOTLIB_AVAILABLE: layout.addWidget(QLabel("Fehler: 'matplotlib' fehlt.")); return
        self.tabs = QTabWidget(); layout.addWidget(self.tabs); conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        active_count = int(get_setting("plant_count")); height_data = {}
        for i in range(1, active_count + 1):
            c.execute("SELECT name FROM plants WHERE id=?", (i,)); pname = c.fetchone()[0]
            c.execute("SELECT date, height FROM daily_logs WHERE plant_id=? ORDER BY date ASC", (i,)); rows = c.fetchall()
            if rows: dates = [datetime.strptime(r[0], "%Y-%m-%d") for r in rows]; height_data[pname] = (dates, [r[1] for r in rows])
        c.execute("SELECT date, temp, hum FROM daily_env ORDER BY date ASC"); env_rows = c.fetchall(); env_data = {'dates': [], 'temp': [], 'hum': []}
        for r in env_rows: env_data['dates'].append(datetime.strptime(r[0], "%Y-%m-%d")); env_data['temp'].append(r[1]); env_data['hum'].append(r[2])
        conn.close(); self.create_plant_chart(height_data, "Größe (cm)"); self.create_env_chart(env_data, "Temperatur (°C)", 'temp', 'red'); self.create_env_chart(env_data, "RLF (%)", 'hum', 'blue')
        btn_close = QPushButton("Schließen"); btn_close.clicked.connect(self.close); layout.addWidget(btn_close)
    def create_plant_chart(self, data, title):
        widget = QWidget(); l = QVBoxLayout(widget); fig = Figure(figsize=(5, 4), dpi=100, facecolor='#1a1a1a'); canvas = FigureCanvas(fig); ax = fig.add_subplot(111); ax.set_facecolor('#222')
        ax.tick_params(colors='white'); ax.set_title(title, color='white'); has_data = False
        for pname, values in data.items():
            dates, vals = values[0], values[1]; clean_d, clean_v = [], []
            for d, v in zip(dates, vals):
                if v > 0: clean_d.append(d); clean_v.append(v)
            if clean_d: ax.plot(clean_d, clean_v, label=pname, marker='o'); has_data = True
        if has_data: ax.legend(facecolor='#333', labelcolor='white'); import matplotlib.dates as mdates; ax.xaxis.set_major_formatter(mdates.DateFormatter('%d.%m')); fig.autofmt_xdate()
        else: ax.text(0.5, 0.5, "Keine Daten", color="white", ha="center")
        l.addWidget(canvas); self.tabs.addTab(widget, title)
    def create_env_chart(self, data, title, key, color):
        widget = QWidget(); l = QVBoxLayout(widget); fig = Figure(figsize=(5, 4), dpi=100, facecolor='#1a1a1a'); canvas = FigureCanvas(fig); ax = fig.add_subplot(111); ax.set_facecolor('#222')
        ax.tick_params(colors='white'); ax.set_title(title, color='white'); dates = data['dates']; vals = data[key]; clean_d, clean_v = [], []
        for d, v in zip(dates, vals):
            if v > 0: clean_d.append(d); clean_v.append(v)
        if clean_d: ax.plot(clean_d, clean_v, label="Zelt", color=color, marker='o', linewidth=2); import matplotlib.dates as mdates; ax.xaxis.set_major_formatter(mdates.DateFormatter('%d.%m')); fig.autofmt_xdate()
        else: ax.text(0.5, 0.5, "Keine Klimadaten", color="white", ha="center")
        l.addWidget(canvas); self.tabs.addTab(widget, title)

# --- BILDER ---
class ImageViewer(QDialog):
    def __init__(self, image_path, title="Bildansicht"):
        super().__init__(); self.setWindowTitle(title); self.resize(800, 600); self.layout = QVBoxLayout(self)
        self.scroll_area = QScrollArea(); self.scroll_area.setWidgetResizable(True); self.layout.addWidget(self.scroll_area)
        self.image_label = QLabel(); self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter); self.scroll_area.setWidget(self.image_label)
        self.pixmap = QPixmap(image_path); self.scale_factor = 1.0; self.update_image()
        btn_layout = QHBoxLayout(); btn_in = QPushButton("+ Zoom"); btn_in.clicked.connect(self.zoom_in); btn_out = QPushButton("- Zoom"); btn_out.clicked.connect(self.zoom_out); btn_cls = QPushButton("Schließen"); btn_cls.clicked.connect(self.close)
        btn_layout.addWidget(btn_out); btn_layout.addWidget(btn_in); btn_layout.addStretch(); btn_layout.addWidget(btn_cls); self.layout.addLayout(btn_layout)
    def update_image(self):
        if not self.pixmap.isNull(): w = int(self.pixmap.width() * self.scale_factor); h = int(self.pixmap.height() * self.scale_factor); self.image_label.setPixmap(self.pixmap.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
    def zoom_in(self): self.scale_factor *= 1.2; self.update_image()
    def zoom_out(self): self.scale_factor *= 0.8; self.update_image()

# --- SETTINGS ---
class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Einstellungen"); self.resize(450, 600); layout = QFormLayout(self)
        self.cb_count = QComboBox(); self.cb_count.addItems([str(i) for i in range(1, 11)]); self.cb_count.setCurrentText(str(int(get_setting("plant_count")))); layout.addRow("Anzahl Pflanzen:", self.cb_count)
        layout.addRow(QLabel("<b>Grow Setup:</b>")); self.le_lamp = QLineEdit(get_setting("lamp")); self.le_lamp.setPlaceholderText("z.B. Sanlight EVO 4-120"); layout.addRow("Lampe:", self.le_lamp); self.le_vent = QLineEdit(get_setting("ventilation")); self.le_vent.setPlaceholderText("z.B. PK 125 ECTC + AKF"); layout.addRow("Abluft / AKF:", self.le_vent)
        layout.addRow(QLabel("<b>Strom & Kosten:</b>")); self.le_price = QLineEdit(get_setting("kwh_price")); layout.addRow("Preis (Cent/kWh):", self.le_price); self.le_hours = QLineEdit(get_setting("light_hours")); layout.addRow("Lichtstunden pro Tag:", self.le_hours)
        layout.addRow(QLabel("<b>FTP Export:</b>")); self.ftp_host = QLineEdit(get_setting("ftp_host")); layout.addRow("Server:", self.ftp_host); self.ftp_user = QLineEdit(get_setting("ftp_user")); layout.addRow("Benutzer:", self.ftp_user)
        self.ftp_pass = QLineEdit(get_setting("ftp_pass")); self.ftp_pass.setEchoMode(QLineEdit.EchoMode.Password); layout.addRow("Passwort:", self.ftp_pass); self.ftp_path = QLineEdit(get_setting("ftp_path")); layout.addRow("Pfad:", self.ftp_path)
        layout.addRow(QLabel("<b>Daten & Sicherheit:</b>")); btn_backup = QPushButton("💾 Backup (ZIP)"); btn_backup.clicked.connect(self.create_backup); btn_restore = QPushButton("♻️ Wiederherstellen"); btn_restore.clicked.connect(self.restore_backup); btn_csv = QPushButton("📊 Export als CSV"); btn_csv.setStyleSheet("background-color: #00796B;"); btn_csv.clicked.connect(self.export_csv)
        hbox = QHBoxLayout(); hbox.addWidget(btn_backup); hbox.addWidget(btn_restore); layout.addRow(hbox); layout.addRow(btn_csv)
        btn_save = QPushButton("Speichern"); btn_save.clicked.connect(self.save); layout.addWidget(btn_save)
    def export_csv(self):
        filename, _ = QFileDialog.getSaveFileName(self, "CSV Exportieren", f"growbook_data_{QDate.currentDate().toString('yyyyMMdd')}.csv", "CSV Files (*.csv)")
        if filename:
            try:
                conn = sqlite3.connect(DB_NAME); c = conn.cursor()
                query = """SELECT l.date, p.name, l.phase, l.height, l.water, l.ph, l.ec, l.fertilizer, e.temp, e.hum, l.notes FROM daily_logs l JOIN plants p ON l.plant_id = p.id LEFT JOIN daily_env e ON l.date = e.date ORDER BY l.date ASC"""
                c.execute(query); rows = c.fetchall(); conn.close()
                with open(filename, 'w', newline='', encoding='utf-8') as csvfile:
                    writer = csv.writer(csvfile, delimiter=';')
                    writer.writerow(['Datum', 'Pflanze', 'Phase', 'Höhe (cm)', 'Wasser (L)', 'pH', 'EC', 'Dünger', 'Temp', 'RLF', 'Notizen']); writer.writerows(rows)
                QMessageBox.information(self, "Erfolg", "CSV Datei erfolgreich erstellt!")
            except Exception as e: QMessageBox.critical(self, "Fehler", str(e))
    def create_backup(self):
        filename, _ = QFileDialog.getSaveFileName(self, "Backup speichern", f"growbook_backup_{QDate.currentDate().toString('yyyyMMdd')}.zip", "ZIP Files (*.zip)")
        if filename:
            try:
                with zipfile.ZipFile(filename, 'w') as zipf:
                    if os.path.exists(DB_NAME): zipf.write(DB_NAME)
                    conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("SELECT file_path FROM daily_photos")
                    for row in c.fetchall():
                        if os.path.exists(row[0]): zipf.write(row[0], os.path.basename(row[0]))
                    conn.close()
                QMessageBox.information(self, "Erfolg", "Backup erfolgreich erstellt!")
            except Exception as e: QMessageBox.critical(self, "Fehler", str(e))
    def restore_backup(self):
        reply = QMessageBox.question(self, "Warnung", "Dies wird die aktuelle Datenbank überschreiben! Fortfahren?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            filename, _ = QFileDialog.getOpenFileName(self, "Backup laden", "", "ZIP Files (*.zip)")
            if filename:
                try:
                    with zipfile.ZipFile(filename, 'r') as zipf: zipf.extractall()
                    QMessageBox.information(self, "Erfolg", "Backup wiederhergestellt! Bitte starte das Programm neu."); sys.exit()
                except Exception as e: QMessageBox.critical(self, "Fehler", str(e))
    def save(self):
        old_count = int(get_setting("plant_count")); new_count = int(self.cb_count.currentText())
        set_setting("plant_count", self.cb_count.currentText()); set_setting("lamp", self.le_lamp.text()); set_setting("ventilation", self.le_vent.text())
        set_setting("kwh_price", self.le_price.text()); set_setting("light_hours", self.le_hours.text())
        set_setting("ftp_host", self.ftp_host.text()); set_setting("ftp_user", self.ftp_user.text()); set_setting("ftp_pass", self.ftp_pass.text()); set_setting("ftp_path", self.ftp_path.text())
        if old_count != new_count:
            QMessageBox.information(self, "Neustart", "Die Anzahl der Pflanzen wurde geändert.\nDas Programm wird nun neu gestartet.")
            self.accept(); os.execl(sys.executable, sys.executable, *sys.argv)
        else: self.accept()

# --- PFLANZEN ---
class PlantConfigDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Pflanzen Profile"); self.resize(600, 600); layout = QVBoxLayout(self); self.inputs = []; conn = sqlite3.connect(DB_NAME); c = conn.cursor(); scroll = QScrollArea(); scroll.setWidgetResizable(True); cw = QWidget(); fl = QFormLayout(cw)
        active_count = int(get_setting("plant_count"))
        for i in range(1, active_count + 1):
            c.execute("SELECT name, start_date, breeder, genetics, flower_time FROM plants WHERE id=?", (i,)); res = c.fetchone()
            if not res: c.execute("INSERT INTO plants (id, name) VALUES (?, ?)", (i, f"Pflanze #{i}")); c.execute("SELECT name, start_date, breeder, genetics, flower_time FROM plants WHERE id=?", (i,)); res = c.fetchone()
            le_name = QLineEdit(res[0]); de = QuietDateEdit(); de.setDisplayFormat("yyyy-MM-dd"); de.setCalendarPopup(True); 
            if res[1]: de.setDate(QDate.fromString(res[1], "yyyy-MM-dd"))
            else: de.setDate(QDate.currentDate())
            le_breeder = QLineEdit(res[2] if res[2] else ""); le_breeder.setPlaceholderText("Züchter (z.B. RQS)")
            le_genetics = QLineEdit(res[3] if res[3] else ""); le_genetics.setPlaceholderText("Genetik (z.B. 70% Indica)")
            le_flowertime = QLineEdit(res[4] if res[4] else ""); le_flowertime.setPlaceholderText("Blütezeit (z.B. 9 Wochen)")
            gb = QGroupBox(f"Slot {i}"); gl = QFormLayout(gb); gl.addRow("Name:", le_name); gl.addRow("Startdatum:", de); gl.addRow("Breeder:", le_breeder); gl.addRow("Genetik:", le_genetics); gl.addRow("Blütezeit:", le_flowertime)
            self.inputs.append((i, le_name, de, le_breeder, le_genetics, le_flowertime)); fl.addRow(gb)
        scroll.setWidget(cw); layout.addWidget(scroll); btn = QPushButton("Speichern"); btn.clicked.connect(self.save_plants); layout.addWidget(btn); conn.close()
    def save_plants(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        for pid, name, date, breeder, gen, flow in self.inputs: c.execute("UPDATE plants SET name=?, start_date=?, breeder=?, genetics=?, flower_time=? WHERE id=?", (name.text(), date.date().toString("yyyy-MM-dd"), breeder.text(), gen.text(), flow.text(), pid))
        conn.commit(); conn.close(); self.accept()

# --- TAGESBERICHT ---
class DailyReportDialog(QDialog):
    def __init__(self, date_str, parent=None):
        super().__init__(parent); self.date_str = date_str; self.unsaved_changes = False; self.current_qdate = QDate.fromString(date_str, "yyyy-MM-dd"); self.setWindowTitle(f"Tagesbericht: {date_str}"); self.resize(1200, 800)
        main_layout = QHBoxLayout(self); left_widget = QWidget(); left_layout = QVBoxLayout(left_widget)
        grp_env = QGroupBox("Klima (Zelt)"); grp_env.setStyleSheet("QGroupBox { border: 1px solid #0288D1; color: #0288D1; }"); lay_env = QHBoxLayout(grp_env)
        setup_info_box = QHBoxLayout(); lbl_lamp = QLabel(f"<b>Licht:</b> {get_setting('lamp')}"); lbl_vent = QLabel(f"<b>Abluft:</b> {get_setting('ventilation')}"); lbl_lamp.setStyleSheet("color: #aaa; margin-right: 15px;"); lbl_vent.setStyleSheet("color: #aaa;")
        conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("SELECT temp, hum FROM daily_env WHERE date=?", (self.date_str,)); env_res = c.fetchone()
        self.sb_global_temp = QDoubleSpinBox(); self.sb_global_temp.setRange(0, 60); self.sb_global_temp.setSuffix(" °C"); self.sb_global_hum = QDoubleSpinBox(); self.sb_global_hum.setRange(0, 100); self.sb_global_hum.setSuffix(" %"); 
        if env_res: self.sb_global_temp.setValue(env_res[0]); self.sb_global_hum.setValue(env_res[1])
        self.sb_global_temp.valueChanged.connect(self.mark_unsaved); self.sb_global_hum.valueChanged.connect(self.mark_unsaved)
        lay_env.addWidget(QLabel("Temp:")); lay_env.addWidget(self.sb_global_temp); lay_env.addWidget(QLabel("RLF:")); lay_env.addWidget(self.sb_global_hum); lay_env.addStretch(); lay_env.addWidget(lbl_lamp); lay_env.addWidget(lbl_vent); left_layout.addWidget(grp_env)
        self.tabs = QTabWidget(); self.plant_widgets = {}; active_count = int(get_setting("plant_count"))
        c.execute("SELECT name, content FROM fertilizer_presets"); self.fert_presets = c.fetchall()
        for i in range(1, active_count + 1):
            c.execute("SELECT name, start_date FROM plants WHERE id=?", (i,)); res = c.fetchone(); pname, start_date_str = res[0], res[1]
            day_count_str = f" (Tag {QDate.fromString(start_date_str, 'yyyy-MM-dd').daysTo(self.current_qdate) + 1})" if start_date_str and QDate.fromString(start_date_str, 'yyyy-MM-dd').daysTo(self.current_qdate) >= 0 else " (Vor Start)"
            scroll = QScrollArea(); scroll.setWidgetResizable(True); page = QWidget(); page_layout = QVBoxLayout(page)
            c.execute("SELECT height, notes, ph, ec, water, fertilizer, phase FROM daily_logs WHERE date=? AND plant_id=?", (self.date_str, i)); d = c.fetchone(); 
            if not d: d = (0, "", 0, 0, 0, "", "Keimling")
            c.execute("SELECT wet_weight, dry_weight FROM harvests WHERE plant_id=?", (i,)); h_data = c.fetchone(); harvest_text = f" | ⚖️ Ernte: {h_data[1]}g (trocken)" if h_data else ""
            grp_status = QGroupBox(f"Status {day_count_str}{harvest_text}"); lay_status = QFormLayout(grp_status)
            cb_phase = QComboBox(); cb_phase.addItems(["Keimling", "Wachstum (Veg)", "Blüte", "Spülen", "Ernte", "Trocknung"]); cb_phase.setCurrentText(d[6] if d[6] else "Keimling")
            cb_phase.currentTextChanged.connect(self.check_phase_change)
            btn_harvest = QPushButton("Ernte eintragen ⚖️"); btn_harvest.setStyleSheet("background-color: #6A1B9A; font-size: 11px; padding: 4px;"); btn_harvest.clicked.connect(lambda checked, pid=i, pn=pname, sd=start_date_str: self.open_harvest(pid, pn, sd))
            
            flower_widget = QWidget()
            if d[6] == "Blüte":
                c.execute("SELECT min(date) FROM daily_logs WHERE plant_id=? AND phase='Blüte'", (i,))
                start_flower_res = c.fetchone()
                if start_flower_res and start_flower_res[0]:
                    c.execute("SELECT flower_time FROM plants WHERE id=?", (i,)); ft_res = c.fetchone(); f_time_str = ft_res[0] if ft_res else ""
                    s_date = QDate.fromString(start_flower_res[0], "yyyy-MM-dd"); days_in = s_date.daysTo(self.current_qdate) + 1; total_days = 63 
                    match = re.search(r'(\d+)', f_time_str)
                    if match: val = int(match.group(1)); total_days = val * 7 if val < 20 else val 
                    if days_in > 0:
                        hbox_flo = QHBoxLayout(flower_widget); hbox_flo.setContentsMargins(0,0,0,0); p_bar = QProgressBar(); p_bar.setRange(0, total_days); p_bar.setValue(min(days_in, total_days)); p_bar.setStyleSheet("QProgressBar::chunk { background-color: #E91E63; }"); lbl_flo = QLabel(f"Tag {days_in}/{total_days}")
                        hbox_flo.addWidget(QLabel("🌸")); hbox_flo.addWidget(p_bar); hbox_flo.addWidget(lbl_flo)

            height = QDoubleSpinBox(); height.setRange(0, 500); height.setSuffix(" cm"); height.setValue(d[0]); lay_status.addRow("Phase:", cb_phase); lay_status.addRow(flower_widget); lay_status.addRow("", btn_harvest); lay_status.addRow("Höhe:", height); page_layout.addWidget(grp_status)
            grp_water = QGroupBox("Wasser & Nährstoffe"); lay_water = QFormLayout(grp_water)
            sb_water = QDoubleSpinBox(); sb_water.setRange(0, 50); sb_water.setSuffix(" L"); sb_water.setValue(d[4] if d[4] else 0); sb_ph = QDoubleSpinBox(); sb_ph.setRange(0, 14); sb_ph.setDecimals(1); sb_ph.setValue(d[2] if d[2] else 0); sb_ec = QDoubleSpinBox(); sb_ec.setRange(0, 10); sb_ec.setDecimals(2); sb_ec.setValue(d[3] if d[3] else 0); 
            hbox_fert = QHBoxLayout(); le_fert = QLineEdit(d[5] if d[5] else ""); le_fert.setPlaceholderText("z.B. 2ml Grow"); cb_pre = QComboBox(); cb_pre.addItem("Vorlagen..."); 
            for fp in self.fert_presets: cb_pre.addItem(fp[0], fp[1])
            cb_pre.currentIndexChanged.connect(lambda idx, cb=cb_pre, le=le_fert: self.apply_preset(cb, le)); btn_save_pre = QPushButton("💾"); btn_save_pre.setFixedWidth(30); btn_save_pre.clicked.connect(lambda checked, le=le_fert: self.save_preset(le)); btn_tank = QPushButton("🧮"); btn_tank.setFixedWidth(30); btn_tank.clicked.connect(lambda: self.open_tank_calc())
            hbox_fert.addWidget(le_fert); hbox_fert.addWidget(cb_pre); hbox_fert.addWidget(btn_save_pre); hbox_fert.addWidget(btn_tank)
            lay_water.addRow("Wassermenge:", sb_water); lay_water.addRow("pH-Wert:", sb_ph); lay_water.addRow("EC-Wert:", sb_ec); lay_water.addRow("Dünger:", hbox_fert); page_layout.addWidget(grp_water)
            grp_notes = QGroupBox("Notizen"); lay_notes = QVBoxLayout(grp_notes); notes = QTextEdit(); notes.setMaximumHeight(80); notes.setText(d[1]); lay_notes.addWidget(notes); page_layout.addWidget(grp_notes)
            for w in [height, sb_water, sb_ph, sb_ec]: w.valueChanged.connect(self.mark_unsaved)
            for w in [le_fert, notes]: w.textChanged.connect(self.mark_unsaved)
            cb_phase.currentTextChanged.connect(self.mark_unsaved)
            self.plant_widgets[i] = {'h': height, 'n': notes, 'ph': sb_ph, 'ec': sb_ec, 'wat': sb_water, 'fert': le_fert, 'pha': cb_phase}; scroll.setWidget(page); self.tabs.addTab(scroll, pname)
        left_layout.addWidget(self.tabs)
        photo_group = QGroupBox("Fotos"); photo_layout = QVBoxLayout(photo_group); self.photo_list = QListWidget(); self.photo_list.itemDoubleClicked.connect(self.open_image); self.load_photos()
        btn_add = QPushButton("Foto +"); btn_add.clicked.connect(self.add_photo); btn_del = QPushButton("Foto -"); btn_del.clicked.connect(self.delete_photo); hbox = QHBoxLayout(); hbox.addWidget(btn_add); hbox.addWidget(btn_del); photo_layout.addWidget(self.photo_list); photo_layout.addLayout(hbox); left_layout.addWidget(photo_group)
        btn_box = QHBoxLayout(); btn_save = QPushButton("Speichern && Schließen"); btn_save.clicked.connect(self.save_and_close); btn_export = QPushButton("HTML Export"); btn_export.setStyleSheet("background-color: #E65100;"); btn_export.clicked.connect(self.export_html); btn_ftp = QPushButton("HTML Export + FTP"); btn_ftp.setStyleSheet("background-color: #1565C0;"); btn_ftp.clicked.connect(self.export_ftp); btn_box.addWidget(btn_export); btn_box.addWidget(btn_ftp); btn_box.addStretch(); btn_box.addWidget(btn_save); left_layout.addLayout(btn_box)
        right_widget = QWidget(); right_widget.setFixedWidth(300); right_layout = QVBoxLayout(right_widget)
        grp_todo = QGroupBox("Aufgaben für diesen Tag"); lay_todo = QVBoxLayout(grp_todo)
        self.todo_list = QListWidget(); self.load_todos(); self.le_todo = QLineEdit(); self.le_todo.setPlaceholderText("Neue Aufgabe..."); self.le_todo.returnPressed.connect(self.add_todo)
        btn_add_todo = QPushButton("Hinzufügen"); btn_add_todo.clicked.connect(self.add_todo); btn_del_todo = QPushButton("Erledigt / Löschen"); btn_del_todo.clicked.connect(self.delete_todo); btn_del_todo.setStyleSheet("background-color: #555;")
        lay_todo.addWidget(self.todo_list); lay_todo.addWidget(self.le_todo); lay_todo.addWidget(btn_add_todo); lay_todo.addWidget(btn_del_todo); right_layout.addWidget(grp_todo); right_layout.addStretch()
        main_layout.addWidget(left_widget); main_layout.addWidget(right_widget); conn.close()

    def open_tank_calc(self): TankDialog(self).exec()
    def apply_preset(self, cb, le):
        val = cb.currentData(); 
        if val: le.setText(val); self.mark_unsaved()
    def save_preset(self, le):
        content = le.text()
        if not content: return
        name, ok = QInputDialog.getText(self, "Preset speichern", "Name für Mischung:")
        if ok and name:
            conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("INSERT OR REPLACE INTO fertilizer_presets (name, content) VALUES (?, ?)", (name, content)); conn.commit(); conn.close(); QMessageBox.information(self, "Gespeichert", "Vorlage gespeichert. Fenster neu öffnen zum Laden.")
    def check_phase_change(self, text):
        if text == "Blüte":
            try:
                current_hours = float(get_setting("light_hours"))
                if current_hours != 12:
                    reply = QMessageBox.question(self, "Lichtzyklus", f"Phase 'Blüte' gesetzt. Kosten-Tracking auf 12h umstellen?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                    if reply == QMessageBox.StandardButton.Yes: set_setting("light_hours", "12")
            except: pass
    def open_harvest(self, pid, pname, sd): HarvestDialog(pid, pname, sd, self).exec()
    def load_todos(self):
        self.todo_list.clear(); conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("SELECT id, task, done FROM todos WHERE date=?", (self.date_str,)); 
        for tid, task, done in c.fetchall(): item = QListWidgetItem(f"{'✅ ' if done else '⬜ '}{task}"); item.setData(Qt.ItemDataRole.UserRole, tid); self.todo_list.addItem(item)
        conn.close()
    def add_todo(self):
        task = self.le_todo.text(); 
        if not task: return
        conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("INSERT INTO todos (date, task) VALUES (?, ?)", (self.date_str, task)); conn.commit(); conn.close(); self.le_todo.clear(); self.load_todos(); self.mark_unsaved()
    def delete_todo(self):
        item = self.todo_list.currentItem(); 
        if not item: return
        tid = item.data(Qt.ItemDataRole.UserRole); conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("DELETE FROM todos WHERE id=?", (tid,)); conn.commit(); conn.close(); self.load_todos(); self.mark_unsaved()
    def mark_unsaved(self):
        if not self.unsaved_changes: self.unsaved_changes = True; self.setWindowTitle(f"Tagesbericht: {self.date_str} (Ungespeichert*)")
    def closeEvent(self, event):
        if self.unsaved_changes:
            reply = QMessageBox.question(self, "Ungespeicherte Änderungen", "Du hast Änderungen nicht gespeichert.\nMöchtest du jetzt speichern?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
            if reply == QMessageBox.StandardButton.Yes: self.save_to_db(); event.accept()
            elif reply == QMessageBox.StandardButton.No: event.accept()
            else: event.ignore()
        else: event.accept()
    def load_photos(self):
        self.photo_list.clear(); conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("SELECT id, file_path, name FROM daily_photos WHERE date=?", (self.date_str,)); photos = c.fetchall(); conn.close()
        for pid, path, name in photos: item = QListWidgetItem(f"{name} ({os.path.basename(path)})"); item.setData(Qt.ItemDataRole.UserRole, pid); item.setData(Qt.ItemDataRole.UserRole + 1, path); self.photo_list.addItem(item)
    def open_image(self, item):
        path = item.data(Qt.ItemDataRole.UserRole + 1); name = item.text()
        if path and os.path.exists(path): viewer = ImageViewer(path, title=name); viewer.exec()
    def add_photo(self):
        if self.photo_list.count() >= 15: return
        fp, _ = QFileDialog.getOpenFileName(self, "Bild wählen", "", "Images (*.png *.jpg *.jpeg)")
        if fp:
            from PyQt6.QtWidgets import QInputDialog
            name, ok = QInputDialog.getText(self, "Bild benennen", "Name:", text="Growshot")
            if ok and name: conn = sqlite3.connect(DB_NAME); c = conn.cursor(); c.execute("INSERT INTO daily_photos (date, file_path, name) VALUES (?, ?, ?)", (self.date_str, fp, name)); conn.commit(); conn.close(); self.load_photos(); self.mark_unsaved()
    def delete_photo(self):
        item = self.photo_list.currentItem(); 
        if not item: return
        pid = item.data(Qt.ItemDataRole.UserRole); conn = sqlite3.connect(DB_NAME); conn.cursor().execute("DELETE FROM daily_photos WHERE id=?", (pid,)); conn.commit(); conn.close(); self.load_photos(); self.mark_unsaved()
    def save_to_db(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("INSERT OR REPLACE INTO daily_env (date, temp, hum) VALUES (?, ?, ?)", (self.date_str, self.sb_global_temp.value(), self.sb_global_hum.value()))
        for pid, w in self.plant_widgets.items():
            vals = (self.date_str, pid, w['h'].value(), 0, 0, w['n'].toPlainText(), w['ph'].value(), w['ec'].value(), w['wat'].value(), w['fert'].text(), "", w['pha'].currentText())
            c.execute("""INSERT OR REPLACE INTO daily_logs (date, plant_id, height, temp, hum, notes, ph, ec, water, fertilizer, light, phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", vals)
        conn.commit(); conn.close(); self.unsaved_changes = False; self.setWindowTitle(f"Tagesbericht: {self.date_str}")
    def save_and_close(self): self.save_to_db(); self.accept()
    def generate_html(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor(); plants_data = []; active_count = int(get_setting("plant_count")); global_lamp = get_setting("lamp"); global_vent = get_setting("ventilation")
        c.execute("SELECT temp, hum FROM daily_env WHERE date=?", (self.date_str,)); env_res = c.fetchone(); env_txt = f"<b>Klima:</b> {env_res[0]} °C | {env_res[1]} % RLF" if env_res else "<b>Klima:</b> Keine Daten"
        vent_txt = f" | <b>Abluft:</b> {global_vent}" if global_vent else ""
        for i in range(1, active_count + 1):
            c.execute("SELECT name, breeder, genetics, flower_time FROM plants WHERE id=?", (i,)); res = c.fetchone(); pname = res[0]; details = []
            if res[1]: details.append(f"Breeder: {res[1]}")
            if res[2]: details.append(f"Gen: {res[2]}")
            if res[3]: details.append(f"Blüte: {res[3]}")
            detail_str = " | ".join(details); 
            if detail_str: detail_str = f"<br><span style='font-size:0.8em;color:#888;'>{detail_str}</span>"
            c.execute("SELECT height, notes, ph, ec, water, fertilizer, phase FROM daily_logs WHERE date=? AND plant_id=?", (self.date_str, i)); log = c.fetchone()
            c.execute("SELECT wet_weight, dry_weight FROM harvests WHERE plant_id=?", (i,)); h_data = c.fetchone()
            if log and any([log[0]>0, log[1]!="", log[4]>0, log[5]!=""]):
                p_dict = {"name": pname, "details": detail_str, "height": log[0], "notes": log[1], "ph": log[2], "ec": log[3], "water": log[4], "fert": log[5], "phase": log[6], "harvest": ""}
                if h_data and h_data[1] > 0: p_dict["harvest"] = f"Ernte: {h_data[1]}g (trocken)"
                plants_data.append(p_dict)
        c.execute("SELECT file_path, name FROM daily_photos WHERE date=?", (self.date_str,)); photos = c.fetchall()
        c.execute("SELECT task FROM todos WHERE date=?", (self.date_str,)); todos = c.fetchall()
        conn.close()
        export_dir = os.path.join(os.getcwd(), f"Export_{self.date_str}"); img_dir = os.path.join(export_dir, "images"); os.makedirs(img_dir, exist_ok=True); final_photos = []
        for path, name in photos:
            if os.path.exists(path): fn = os.path.basename(path); shutil.copy(path, os.path.join(img_dir, fn)); final_photos.append({"path": f"images/{fn}", "name": name})
        todo_html = "<h3>Aufgaben</h3><ul>" + "".join([f"<li>{t[0]}</li>" for t in todos]) + "</ul>" if todos else ""
        html_content = f"""<!DOCTYPE html><html lang="de"><head><meta charset="UTF-8"><title>{APP_NAME} - {self.date_str}</title><style>body{{background-color:#1a1a1a;color:#eee;font-family:sans-serif;padding:20px;}}h1{{color:#4CAF50;border-bottom:2px solid #2E7D32;}}.header-info{{background:#222;padding:10px;border-left:5px solid #0277BD;margin-bottom:20px;}}.plant-card{{background:#333;border:1px solid #4CAF50;margin:10px 0;padding:15px;border-radius:8px;}}.status-row{{display:flex;justify-content:space-between;border-bottom:1px solid #444;padding-bottom:5px;margin-bottom:5px;}}.data-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px;}}.gallery{{display:flex;flex-wrap:wrap;gap:10px;margin-top:20px;}}.photo-box{{background:#222;padding:5px;border-radius:5px;text-align:center;}}img{{max-height:200px;max-width:100%;border-radius:4px;}}.footer{{margin-top:40px;font-size:0.8em;color:#666;text-align:center;}}</style></head><body><h1>gnzRs Growbook - {self.date_str}</h1><div class="header-info"><p><b>Setup:</b> {global_lamp}{vent_txt}<br>{env_txt}</p></div>{todo_html}{''.join([f'''<div class="plant-card"><div class="status-row"><h3>{p['name']} {p['details']}</h3><span style="color:#4CAF50;font-weight:bold;">{p['phase']} <span style="color:#FFD700">{p['harvest']}</span></span></div><div class="data-grid"><div><p><b>Größe:</b> {p['height']} cm</p></div><div><p><b>Wasser:</b> {p['water']} L (pH: {p['ph']} | EC: {p['ec']})</p><p><b>Dünger:</b> {p['fert']}</p></div></div><p><i>{p['notes']}</i></p></div>''' for p in plants_data])}<h2>Galerie</h2><div class="gallery">{''.join([f'''<div class="photo-box"><img src="{img['path']}" alt="{img['name']}"><p>{img['name']}</p></div>''' for img in final_photos])}</div><div class="footer">Erstellt mit {APP_NAME}</div></body></html>"""
        fp = os.path.join(export_dir, f"bericht_{self.date_str}.html"); 
        with open(fp, "w", encoding="utf-8") as f: f.write(html_content)
        return export_dir, f"bericht_{self.date_str}.html"
    def export_html(self): path, _ = self.generate_html(); QMessageBox.information(self, "Export", f"Gespeichert unter:\n{path}")
    def export_ftp(self):
        host = get_setting("ftp_host")
        if not host: QMessageBox.warning(self, "Fehler", "Keine FTP Einstellungen!"); return
        export_path, html_filename = self.generate_html(); img_path = os.path.join(export_path, "images")
        try:
            ftp = ftplib.FTP(host); ftp.login(get_setting("ftp_user"), get_setting("ftp_pass")); tp = get_setting("ftp_path"); 
            if tp and tp != "/":
                try: ftp.cwd(tp)
                except: ftp.mkd(tp); ftp.cwd(tp)
            try: ftp.mkd("images")
            except: pass
            with open(os.path.join(export_path, html_filename), "rb") as f: ftp.storbinary(f"STOR {html_filename}", f)
            ftp.cwd("images")
            for img in os.listdir(img_path):
                with open(os.path.join(img_path, img), "rb") as f: ftp.storbinary(f"STOR {img}", f)
            ftp.quit(); QMessageBox.information(self, "Erfolg", "Upload erfolgreich!")
        except Exception as e: QMessageBox.critical(self, "FTP Fehler", f"{str(e)}")

# --- HAUPTFENSTER ---
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(f"{APP_NAME} {VERSION}"); self.setGeometry(100, 100, 1000, 700)
        central_widget = QWidget(); self.setCentralWidget(central_widget); main_layout = QVBoxLayout(central_widget)
        header = QHBoxLayout(); title = QLabel(APP_NAME); title.setFont(QFont("Arial", 20, QFont.Weight.Bold)); title.setStyleSheet("color: #4CAF50;"); header.addWidget(title)
        
        btn_cinema = QPushButton("Kino 🎬"); btn_cinema.setStyleSheet("background-color: #D32F2F;"); btn_cinema.clicked.connect(self.open_cinema)
        btn_stats = QPushButton("Statistik"); btn_stats.setStyleSheet("background-color: #0277BD;"); btn_stats.clicked.connect(self.open_stats)
        btn_settings = QPushButton("Einstellungen"); btn_settings.setStyleSheet("background-color: #555;"); btn_settings.clicked.connect(self.open_settings)
        btn_plants = QPushButton("Pflanzen Profile"); btn_plants.clicked.connect(self.open_plant_config)
        header.addStretch(); header.addWidget(btn_cinema); header.addWidget(btn_stats); header.addWidget(btn_settings); header.addWidget(btn_plants); main_layout.addLayout(header)
        
        self.calendar = QCalendarWidget(); self.calendar.setGridVisible(True); self.calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader); self.calendar.activated.connect(self.open_day); main_layout.addWidget(self.calendar)
        
        footer_layout = QHBoxLayout()
        self.lbl_cost = ClickableLabel("Kosten: ..."); self.lbl_cost.setCursor(Qt.CursorShape.PointingHandCursor); self.lbl_cost.setStyleSheet("color: #FFD700; font-weight: bold; font-size: 14px;"); self.lbl_cost.clicked.connect(self.show_cost_info)
        
        # --- V2.5 NEU: DURST ANZEIGE ---
        self.lbl_thirst = QLabel("")
        self.lbl_thirst.setStyleSheet("color: #29B6F6; margin-left: 20px;")
        
        impressum = ClickableLabel(f"Developed by {DEV_NAME}"); impressum.setCursor(Qt.CursorShape.PointingHandCursor); impressum.setAlignment(Qt.AlignmentFlag.AlignRight); impressum.setStyleSheet("color: #666; margin-top: 10px;"); impressum.clicked.connect(self.show_dev_email)
        footer_layout.addWidget(self.lbl_cost); footer_layout.addWidget(self.lbl_thirst); footer_layout.addStretch(); footer_layout.addWidget(impressum); main_layout.addLayout(footer_layout)
        self.mark_days_with_data(); self.update_cost_display(); self.update_thirst_display()
        
        # --- V2.7: STARTUP CHECK ---
        QTimer.singleShot(1000, self.check_watering_alert)

    def check_watering_alert(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("SELECT max(date) FROM daily_logs WHERE water > 0"); res = c.fetchone(); conn.close()
        if res and res[0]:
            last = QDate.fromString(res[0], "yyyy-MM-dd"); diff = last.daysTo(QDate.currentDate())
            if diff >= 2: QMessageBox.warning(self, "Gieß-Erinnerung 💦", f"Achtung!\nDeine Pflanzen haben seit {diff} Tagen kein Wasser bekommen.\n\nZeit nachzuschauen?")

    def show_cost_info(self): QMessageBox.information(self, "Hinweis zu Stromkosten", "Geschätzter Wert, falls ein Dimmer benutzt wird!\nAnsonsten recht genau wenn die Lampe mit voller Leistung arbeitet.\n\nWir arbeiten an einem Update ;)")
    def update_cost_display(self):
        watts = get_total_watts()
        try: price = float(get_setting("kwh_price")); hours = float(get_setting("light_hours"))
        except: self.lbl_cost.setText("Kosten: ⚠ Check Settings"); return
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("SELECT min(start_date) FROM plants WHERE start_date IS NOT NULL AND start_date != ''"); res = c.fetchone(); conn.close()
        days = 0
        if res and res[0]: start = QDate.fromString(res[0], "yyyy-MM-dd"); days = start.daysTo(QDate.currentDate())
        if days < 0: days = 0
        if watts > 0 and price > 0 and days > 0:
            daily_cost = (watts * hours / 1000) * (price / 100); total_cost = daily_cost * days
            self.lbl_cost.setText(f"⚡ Stromkosten (Tag {days}): {total_cost:.2f} €")
        else: self.lbl_cost.setText("⚡ Stromkosten: 0.00 € (Warte auf Start/Settings)")
    
    # --- V2.5 NEU: THIRST LOGIC ---
    def update_thirst_display(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        c.execute("SELECT max(date) FROM daily_logs WHERE water > 0")
        res = c.fetchone()
        conn.close()
        if res and res[0]:
            last_water = QDate.fromString(res[0], "yyyy-MM-dd")
            diff = last_water.daysTo(QDate.currentDate())
            self.lbl_thirst.setText(f"💧 Letztes Gießen: Vor {diff} Tagen")
        else:
            self.lbl_thirst.setText("💧 Gießen: Noch nie")

    def show_dev_email(self): AboutDialog(self).exec()
    def open_cinema(self): CinemaDialog(self).exec() 
    def open_stats(self): dlg = StatsDialog(self); dlg.exec()
    def open_settings(self):
        if SettingsDialog(self).exec(): self.mark_days_with_data(); self.update_cost_display()
    def open_plant_config(self): PlantConfigDialog(self).exec(); self.update_cost_display()
    def open_day(self): date = self.calendar.selectedDate().toString("yyyy-MM-dd"); DailyReportDialog(date, self).exec(); self.mark_days_with_data(); self.update_thirst_display() # Update Thirst after closing Day
    
    # --- V2.0: CALENDAR IMAGE PREVIEW ---
    def mark_days_with_data(self):
        conn = sqlite3.connect(DB_NAME); c = conn.cursor()
        
        # 1. Logs & Todos
        c.execute("SELECT DISTINCT date FROM daily_logs"); log_dates = set([r[0] for r in c.fetchall()])
        c.execute("SELECT DISTINCT date FROM todos"); todo_dates = set([r[0] for r in c.fetchall()])
        
        # 2. Bilder holen
        c.execute("SELECT date, file_path FROM daily_photos")
        photo_map = {}
        for date, path in c.fetchall():
            if date not in photo_map: photo_map[date] = []
            if len(photo_map[date]) < 2: # Max 2 Bilder als Vorschau
                photo_map[date].append(path)
        
        conn.close()
        
        fmt_green = QTextCharFormat(); fmt_green.setBackground(QColor("#2E7D32")); fmt_green.setForeground(QColor("white")) 
        fmt_yellow = QTextCharFormat(); fmt_yellow.setBackground(QColor("#F9A825")); fmt_yellow.setForeground(QColor("black")) 
        fmt_blue = QTextCharFormat(); fmt_blue.setBackground(QColor("#1565C0")); fmt_blue.setForeground(QColor("white")) 
        fmt_default = QTextCharFormat() # Standardformat

        all_dates = log_dates | todo_dates | set(photo_map.keys())
        
        for d_str in all_dates:
            qdate = QDate.fromString(d_str, "yyyy-MM-dd")
            has_log = d_str in log_dates; has_todo = d_str in todo_dates
            
            # Basisformat setzen
            if has_log and has_todo: current_fmt = fmt_blue
            elif has_log: current_fmt = fmt_green
            elif has_todo: current_fmt = fmt_yellow
            else: current_fmt = fmt_default # Fall: Nur Bild, kein Log (unwahrscheinlich, aber möglich)

            # Tooltip hinzufügen, falls Bilder da sind
            if d_str in photo_map and photo_map[d_str]:
                html = "<div>"
                for path in photo_map[d_str]:
                    # Pfad muss für HTML korrekt sein (Forward Slashes)
                    clean_path = path.replace('\\', '/')
                    html += f"<img src='{clean_path}' height='150' style='margin:2px;'> "
                html += "</div>"
                current_fmt.setToolTip(html)
            
            self.calendar.setDateTextFormat(qdate, current_fmt)

if __name__ == "__main__":
    init_db()
    app = QApplication(sys.argv)
    img_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), LOGO_FILE)
    if os.path.exists(img_path):
        original_pix = QPixmap(img_path)
        scaled_pix = original_pix.scaled(300, 300, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        splash = QSplashScreen(scaled_pix, Qt.WindowType.WindowStaysOnTopHint)
        screen_geometry = app.primaryScreen().availableGeometry()
        splash_geometry = splash.frameGeometry(); splash_geometry.moveCenter(screen_geometry.center()); splash.move(splash_geometry.topLeft())
        splash.show()
        end_time = time.time() + 2
        while time.time() < end_time: app.processEvents(); time.sleep(0.01)

    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    if 'splash' in locals(): splash.finish(window)
    sys.exit(app.exec())
