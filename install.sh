#!/bin/bash

# Farben für die Ausgabe
GREEN='\033[0;32m'
BLUE='\033[0;34m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BLUE}=========================================${NC}"
echo -e "${BLUE}   gnzRs Growbook - Linux Installer      ${NC}"
echo -e "${BLUE}=========================================${NC}"

# 1. Pfad ermitteln
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
cd "$SCRIPT_DIR"

# 2. Distribution erkennen und System-Pakete installieren
echo -e "${GREEN}[1/4] Prüfe System-Abhängigkeiten...${NC}"

if [ -f /etc/os-release ]; then
    . /etc/os-release
    OS=$NAME
    DISTRO_ID=$ID
fi

if [[ "$DISTRO_ID" == "ubuntu" || "$DISTRO_ID" == "debian" || "$DISTRO_ID" == "linuxmint" || "$DISTRO_ID" == "pop" ]]; then
    echo "Debian-basiertes System erkannt ($OS)."
    sudo apt update
    # libxcb-cursor0 ist wichtig für PyQt6 auf neueren Ubuntus
    sudo apt install -y python3 python3-venv python3-pip libxcb-cursor0
elif [[ "$DISTRO_ID" == "arch" || "$DISTRO_ID" == "cachyos" || "$DISTRO_ID" == "manjaro" || "$DISTRO_ID" == "endeavouros" ]]; then
    echo "Arch-basiertes System erkannt ($OS)."
    sudo pacman -Syu --noconfirm python python-pip tk
elif [[ "$DISTRO_ID" == "fedora" ]]; then
    echo "Fedora erkannt."
    sudo dnf install -y python3 python3-pip
elif [[ "$DISTRO_ID" == "opensuse"* ]]; then
    echo "OpenSUSE erkannt."
    sudo zypper install -y python3 python3-pip
else
    echo -e "${RED}Konnte Distribution nicht automatisch zuordnen. Stelle sicher, dass Python3 und venv installiert sind.${NC}"
fi

# 3. Virtuelle Umgebung erstellen & Python Pakete installieren
echo -e "${GREEN}[2/4] Richte Python-Umgebung ein (venv)...${NC}"

if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "Virtuelle Umgebung erstellt."
else
    echo "Virtuelle Umgebung existiert bereits."
fi

# Aktivieren und Installieren
source venv/bin/activate
echo "Installiere Python-Bibliotheken (PyQt6, Matplotlib)..."
pip install --upgrade pip
pip install PyQt6 matplotlib

if [ $? -ne 0 ]; then
    echo -e "${RED}Fehler bei der Installation der Python-Pakete!${NC}"
    exit 1
fi

# 4. Start-Skript erstellen
echo -e "${GREEN}[3/4] Erstelle Start-Skript (run.sh)...${NC}"
cat > "$SCRIPT_DIR/run.sh" <<EOL
#!/bin/bash
cd "$SCRIPT_DIR"
source venv/bin/activate
python3 growbook.py
EOL
chmod +x "$SCRIPT_DIR/run.sh"

# 5. Desktop Shortcut erstellen
echo -e "${GREEN}[4/4] Erstelle Desktop-Verknüpfung...${NC}"

ICON_PATH="$SCRIPT_DIR/growbook.jpg"
EXEC_PATH="$SCRIPT_DIR/run.sh"
DESKTOP_FILE="$HOME/.local/share/applications/gnzrs-growbook.desktop"

# Prüfen ob Icon existiert, sonst Standard-Icon
if [ ! -f "$ICON_PATH" ]; then
    echo "Warnung: growbook.jpg nicht gefunden. Nutze System-Icon."
    ICON_PATH="utilities-terminal"
fi

mkdir -p "$HOME/.local/share/applications"

cat > "$DESKTOP_FILE" <<EOL
[Desktop Entry]
Type=Application
Name=gnzRs Growbook
Comment=Professional Grow Diary
Exec="$EXEC_PATH"
Icon=$ICON_PATH
Terminal=false
Categories=Utility;Gardening;
EOL

chmod +x "$DESKTOP_FILE"

echo -e "${BLUE}=========================================${NC}"
echo -e "${GREEN}Installation erfolgreich abgeschlossen!${NC}"
echo -e "${BLUE}=========================================${NC}"
echo "Du findest 'gnzRs Growbook' jetzt in deinem Startmenü."
echo "Alternativ starte es hier mit: ./run.sh"
