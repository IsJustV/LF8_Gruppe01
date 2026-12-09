# Server-Monitor (Prototyp)

Push-basiertes Monitoring: **Client** misst CPU, RAM, Disk und Serverraumtemperatur (DHT22 via
ESPHome/MQTT) und sendet per HTTP an den **Server**. Der Server bewertet gegen Grenzwerte aus einer
INI-Datei (WARNING/CRITICAL), loggt fortlaufend und ruft bei CRITICAL das **Alert-Modul** (E-Mail) auf.

```
src/monitor/  common/ (Modell, Config)  server/ (API, Bewertung)  alert/ (SMTP)  client/ (Agent)
config/       server.ini, client.ini
deploy/       Task-Scheduler-Skript, Mosquitto, ESPHome
docs/         Anforderungen, Architektur, Schnittstelle, Entscheidungen, Plan, Betrieb
tests/        Unit- und Integrationstests
```

## Schnellstart (Entwicklung)
```
pip install -e ".[dev]"
pytest --cov
set MONITOR_TOKEN=test
python -m monitor.server --config config/server.ini
python -m monitor.client --config config/client.ini --once    (mit [sensor] type = simulated)
```
Einstieg in die Doku: `docs/02-architektur.md`.

Deployment: Ubuntu-Server und Windows-Server-2025-Client
Die Pipeline baut nur ein Release-Artefakt und deployt nichts automatisch. „Deployment" heißt hier also git clone auf beiden Maschinen. Spätere Updates laufen per git pull.
Die Befehle habe ich nicht auf echten Systemen ausgeführt. Das gilt besonders für Windows Server 2025, Ubuntu und Mosquitto. Prüfe sie beim ersten Durchlauf Schritt für Schritt.
Zielbild

Copy
plaintext
ESP8266 (DHT22) --MQTT:1883--> Mosquitto (Ubuntu) <--MQTT-- Agent (Windows)
                                                                 |
Monitoring-Server (Ubuntu) <------ HTTP POST :8080 --------------+

Mosquitto läuft bei diesem Zielbild auf dem Ubuntu-Server. Das ist der zentrale Rechner mit fester Adresse. Der ESP und der Agent verbinden sich beide dorthin.
Zwei Grundregeln gelten für beide Maschinen:
Die Konfiguration liegt außerhalb des Klons. Kopiere server.ini bzw. client.ini aus dem Repo und bearbeite nur die Kopie. Sonst blockieren lokale Änderungen später git pull.
Geheimnisse stehen nur in Umgebungsvariablen, nie in der INI.
Teil A: Ubuntu (Monitoring-Server und Mosquitto)
A1 Pakete und Benutzer

```
sudo apt update
sudo apt install -y git python3-venv mosquitto mosquitto-clients
sudo useradd --system --home /var/lib/server-monitor --create-home --shell /usr/sbin/nologin monitor
```
A2 Code holen und installieren

Copy
```
sudo git clone https://github.com/DEIN-NAME/server-monitor.git /opt/server-monitor
cd /opt/server-monitor
sudo python3 -m venv .venv
sudo .venv/bin/pip install -e .
```

Der Server braucht keine Fremdbibliotheken. -e (editable) bewirkt, dass ein späteres git pull sofort wirkt, ohne neu zu installieren.
Bei einem privaten Repo braucht git clone Zugangsdaten, z. B. ein Personal Access Token als Passwort oder einen Deploy Key (Repo → Settings → Deploy keys).
A3 Konfiguration und Geheimnisse

Copy
```
sudo mkdir -p /etc/server-monitor /var/log/server-monitor
sudo chown monitor: /var/log/server-monitor
sudo cp /opt/server-monitor/config/server.ini /etc/server-monitor/server.ini
sudo nano /etc/server-monitor/server.ini
```

Passe in der Kopie an:
log_file = /var/log/server-monitor/monitor-server.log
Grenzwerte
im Abschnitt [alert]: smtp_host, smtp_port, sender, recipient
Dann die Geheimnisse:

Copy
```
openssl rand -hex 32          # erzeugt ein Token, notieren
sudo nano /etc/server-monitor/server.env
sudo chmod 600 /etc/server-monitor/server.env
```

Inhalt von server.env:

Copy
```
MONITOR_TOKEN=<das-erzeugte-token>
MONITOR_SMTP_USER=<smtp-benutzer>
MONITOR_SMTP_PASSWORD=<smtp-passwort>
```

Braucht dein SMTP-Server keine Anmeldung, lass die beiden SMTP-Zeilen weg.
A4 Als Dienst einrichten (systemd)
Diese Unit-Datei liegt noch nicht im Repo. Ich kann sie bei Bedarf unter deploy/ ergänzen.

Copy
sudo nano /etc/systemd/system/server-monitor.service


Copy
```
[Unit]
Description=Server-Monitor (Monitoring-Server)
After=network-online.target
Wants=network-online.target

[Service]
User=monitor
Group=monitor
WorkingDirectory=/var/lib/server-monitor
EnvironmentFile=/etc/server-monitor/server.env
ExecStart=/opt/server-monitor/.venv/bin/python -m monitor.server --config /etc/server-monitor/server.ini
Restart=on-failure
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/var/log/server-monitor

[Install]
WantedBy=multi-user.target
```

Copy
```
sudo systemctl daemon-reload
sudo systemctl enable --now server-monitor
sudo systemctl status server-monitor
curl http://localhost:8080/health          # erwartet: {"status": "ok"}
journalctl -u server-monitor -f            # Live-Log
```

A5 Mosquitto absichern
Mosquitto 2.x lauscht standardmäßig nur auf localhost. Für ESP und Agent muss es im Netz erreichbar sein, mit Anmeldung:

Copy
```
sudo nano /etc/mosquitto/conf.d/monitor.conf
```

Copy
```
listener 1883
allow_anonymous false
password_file /etc/mosquitto/passwd
```

Copy
```
sudo mosquitto_passwd -c /etc/mosquitto/passwd esp
sudo mosquitto_passwd /etc/mosquitto/passwd agent
sudo systemctl restart mosquitto
```

Für einen reinen Testaufbau im Labor kannst du auch allow_anonymous true setzen. Dann entfallen die Benutzer in ESPHome und client.ini.
A6 Firewall (falls ufw aktiv ist)

Copy
```
sudo ufw allow from <IP-des-Windows-Clients> to any port 8080 proto tcp
sudo ufw allow from <IP-des-Windows-Clients> to any port 1883 proto tcp
sudo ufw allow from <IP-des-ESP> to any port 1883 proto tcp
```

Teil B: Windows Server 2025 (Agent)
B1 Voraussetzungen
Git for Windows von git-scm.com.
Python 3.10 oder neuer von python.org. Wähle im Installer „Install for all users" und „Add to PATH". Der Agent läuft später als SYSTEM-Konto. Eine Installation nur für deinen Benutzer (unter AppData) kann SYSTEM nicht benutzen.
B2 Code holen und installieren (cmd als Administrator)

Copy
```
mkdir C:\monitor
cd C:\monitor
git clone https://github.com/DEIN-NAME/server-monitor.git app
py -3 -m venv C:\monitor\.venv
C:\monitor\.venv\Scripts\python -m pip install -e "C:\monitor\app[client]"
```

B3 Konfiguration

Copy
```
copy C:\monitor\app\config\client.ini C:\monitor\client.ini
notepad C:\monitor\client.ini
```

Passe in der Kopie an:
```
url = http://<IP-oder-Name-des-Ubuntu-Servers>:8080/api/v1/metrics
broker_host = <IP-des-Ubuntu-Servers>
topic entsprechend deinem ESPHome-Aufbau
host_name (sonst wird der Rechnername genommen)
mountpoints, z. B. C:\, D:\
```
bei Mosquitto mit Anmeldung: username_env = MONITOR_MQTT_USER und password_env = MONITOR_MQTT_PASSWORD
B4 Erst von Hand testen

Copy
```
set MONITOR_TOKEN=<dasselbe-token-wie-auf-dem-server>
C:\monitor\.venv\Scripts\python -m monitor.client --config C:\monitor\client.ini --once
```

Erwartet wird die Meldung measurement sent=True. Auf dem Ubuntu-Server siehst du die Zeilen im Log (journalctl -u server-monitor -f). Bei sent=False lies die Warnung davor. Typische Ursachen sind Firewall, falsche Adresse oder ein falsches Token.
B5 Autostart einrichten
Das mitgelieferte Skript trägt eine geplante Aufgabe ein, die beim Systemstart läuft:

Copy
```
powershell -ExecutionPolicy Bypass -File C:\monitor\app\deploy\install_agent_task.ps1 -Python C:\monitor\.venv\Scripts\python.exe -Config C:\monitor\client.ini -Token <token>
```

Die MQTT-Zugangsdaten setzt du bei Bedarf einmalig als Maschinen-Variablen:

Copy
```
setx MONITOR_MQTT_USER agent /M
setx MONITOR_MQTT_PASSWORD <passwort> /M
```

Bekannter Stolperstein, bitte beachten: Das Skript legt MONITOR_TOKEN als Umgebungsvariable auf Maschinenebene an. Der Task Scheduler übernimmt neu gesetzte Maschinen-Variablen unter Umständen erst nach einem Neustart. Starte den Server deshalb einmal neu und prüfe danach das Log. Das ist zugleich der beste Test, ob der Autostart wirklich funktioniert. Das Skript habe ich nicht auf Windows ausgeführt.
Prüfen:

Copy
```
schtasks /query /tn ServerMonitorAgent
type C:\monitor\monitor-agent.log
```

Das Log liegt dort, weil das Skript das Arbeitsverzeichnis auf den Ordner der INI setzt und log_file in der Beispielkonfiguration ein relativer Pfad ist.
Falls die Variable auch nach dem Neustart nicht ankommt (Log: „environment variable 'MONITOR_TOKEN' is not set"), sag Bescheid. Dann ändere ich das Skript so, dass der Task das Token selbst mitgibt.
Teil C: Updates
Ubuntu:

Copy
```
cd /opt/server-monitor && sudo git pull && sudo .venv/bin/pip install -e . && sudo systemctl restart server-monitor
```

Windows:

Copy
```
cd C:\monitor\app && git pull && C:\monitor\.venv\Scripts\python -m pip install -e ".[client]"
schtasks /end /tn ServerMonitorAgent
schtasks /run /tn ServerMonitorAgent
```

Deploye nur getaggte Versionen oder main mit grüner CI. Zum Zurückrollen hilft z. B. git checkout v0.1.0.
Empfohlene Reihenfolge und Abnahmetest
Ubuntu: A1 bis A4, dann curl .../health.
Mosquitto (A5), dann ESP flashen. Prüfe mit mosquitto_sub -h localhost -u agent -P <pw> -t "serverraum/#" -v, ob Werte ankommen.
Windows: B1 bis B4 (manueller Test).
Windows: B5 (Autostart), dann Neustart.
Alarmtest: Setze in /etc/server-monitor/server.ini für cpu_percent kurz warning = 0 und critical = 1, dann sudo systemctl restart server-monitor. Es muss CRITICAL im Log erscheinen und genau eine Mail kommen. Danach die Werte zurücksetzen. Mit einer Mail testest du zugleich den SMTP-Versand, der bisher nur gemockt getestet ist.
Sicherheitshinweis
Das Token und die Messdaten laufen per HTTP im Klartext. Im internen Netz ist das für einen Prototyp vertretbar. Für alles darüber hinaus gehört ein Reverse Proxy mit TLS (z. B. nginx) vor den Server. Dann ändert sich nur die url im Client auf https://....
Soll ich die systemd-Unit und eine Deployment-Kurzanleitung als Dateien ins Repo aufnehmen (deploy/server-monitor.service, docs/07-deployment.md)? Dann könntest du sie per Pull übernehmen.
