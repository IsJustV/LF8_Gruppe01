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
