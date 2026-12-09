# 6 Betrieb und Inbetriebnahme

## Server
```
python -m venv .venv
.venv\Scripts\activate                 (Linux: source .venv/bin/activate)
pip install .
set MONITOR_TOKEN=<geheimes-token>
set MONITOR_SMTP_USER=<user>
set MONITOR_SMTP_PASSWORD=<passwort>
python -m monitor.server --config config/server.ini
```
Mail-Test ohne echten SMTP-Server: in `server.ini` `enabled = false` setzen oder einen lokalen
Debug-Mailserver (z. B. MailHog) verwenden.

## MQTT-Broker (Mosquitto) und Sensor
1. Mosquitto installieren, `deploy/mosquitto.conf` als Ausgangspunkt nutzen (Produktion: Anmeldung aktivieren).
2. ESP8266 mit `deploy/esphome-serverraum.yaml` flashen (Board, Pin, WLAN anpassen).
3. Pruefen: `mosquitto_sub -t "serverraum/#" -v` zeigt `serverraum/sensor/temperatur/state 23.5`.
4. Topic in `client.ini` (`[sensor] topic`) entsprechend eintragen.

## Client (Windows)
```
pip install ".[client]"
python -m monitor.client --config client.ini --once
powershell -ExecutionPolicy Bypass -File deploy\install_agent_task.ps1 -Python <python.exe> -Config <client.ini> -Token <token>
```
Der Task startet beim Systemstart als SYSTEM und wird bei Absturz jede Minute neu gestartet.
Das Skript ist **noch nicht auf einem echten Windows-System getestet**.

## Fehlersuche
| Symptom | Ursache / Pruefung |
|---------|--------------------|
| Exit-Code 2 beim Start | Konfigurationsfehler, Meldung auf stderr (z. B. Variable nicht gesetzt) |
| `room_temp_c` mit `no value received yet` | Broker nicht erreichbar oder falsches Topic |
| `... old (max 120s)` | ESP sendet nicht; `update_interval` kleiner als `max_age_seconds` halten |
| Client-Log `HTTP 401` | Token in Client und Server unterschiedlich |
| Keine Mails | `[alert] enabled`, SMTP-Daten, Log `sending alert mail failed` |
