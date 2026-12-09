# 1 Planung und Analyse: Anforderungen

## Ziel
Prototyp eines Push-Monitorings: Ein Client (Agent) erfasst Systemparameter, sendet sie an einen
zentralen Server, der sie gegen Grenzwerte prueft, loggt und bei CRITICAL eine E-Mail ausloest.

## Funktionale Anforderungen
| ID | Anforderung | Umsetzung |
|----|-------------|-----------|
| F1 | CPU-, RAM-, Disk-Auslastung (%) erfassen | `client/collectors.py` (psutil) |
| F2 | Serverraumtemperatur ueber externen Sensor | `client/sensors.py` (DHT22/ESP8266 via ESPHome + MQTT) |
| F3 | Erfassung in konfigurierbarem Intervall | `[client] interval_seconds` |
| F4 | Push: Client uebertraegt selbststaendig | `client/sender.py` -> HTTP POST |
| F5 | Server empfaengt, bewertet, loggt fortlaufend | `server/api.py`, `processor.py`, Logging |
| F6 | Zwei Eskalationsstufen WARNING / CRITICAL | `server/evaluator.py` |
| F7 | Grenzwerte in externer INI | `config/server.ini` |
| F8 | CRITICAL ruft Alert-Modul auf; E-Mail per SMTP | `alert/notifier.py` |
| F9 | Keine Mehrfachbenachrichtigung bei unveraendertem Zustand | Entprellung + Cooldown im Notifier |
| F10 | SMTP-Zugang/Empfaenger konfigurierbar | INI + Umgebungsvariablen |
| F11 | Autostart des Clients beim Systemstart | `deploy/install_agent_task.ps1` (Windows Task Scheduler) |
| F12 | Robust bei Netz-/Serverausfall | Puffer + Exponential Backoff |

Zusatzumfang (vereinbart): Heartbeat-Pruefung (verstummte Clients) und Recovery-Mail.

## Nichtfunktionale Anforderungen
- Python 3.10+, wenige Abhaengigkeiten (Server: **keine**; Client: `psutil`, `paho-mqtt`).
- Trennung von Konfiguration und Code; Geheimnisse nur ueber Umgebungsvariablen.
- Ressourcenschonend: ein Prozess, keine Datenbank, kein Framework.
- Strukturierte, maschinenlesbare Logzeilen (`key=value`).
- Automatisierte Tests, CI-Pipeline.

## Bewusst nicht im Umfang (Prototyp)
Persistente Historie, Web-Dashboard, TLS direkt im Server (Reverse Proxy empfohlen),
Schwellwerte pro Host, untere Grenzwerte (zu kalt), Disk-Puffer im Client.
