# 5 Entwicklungsplan (Iterationen)

Empfehlung: je Sprint ein Feature-Branch + Pull Request; die CI muss gruen sein.

| Sprint | Inhalt | Ergebnis | Status |
|--------|--------|----------|--------|
| 0 | Analyse, Doku, Repo-Struktur, CI (Lint + Tests) | Pipeline laeuft | Dateien erledigt, **erster CI-Lauf offen** |
| 1 | Datenmodell, INI-Konfiguration, Evaluator + Unit-Tests | testbare Bewertungslogik | erledigt |
| 2 | HTTP-Server, Processor, Logging, Integrationstest | Server nimmt Daten an und bewertet | erledigt |
| 3 | Collectors, MQTT-/Simulations-Sensor, Sender mit Puffer/Backoff, Agent | Client sendet an Server | erledigt |
| 4 | SMTP-Notifier, Entprellung, Recovery, Heartbeat | CRITICAL -> genau eine Mail | erledigt |
| 5 | Windows-Autostart, Mosquitto/ESPHome-Beispiele, Betriebsdoku | lauffaehiger Prototyp | Code erledigt, **Test auf echter Hardware offen** |
| 6 | Release bei Git-Tag (Wheel + Konfig + Deployment) | Delivery-Artefakt | Workflow vorhanden, **erster Lauf offen** |

## Test-Pyramide
- **Unit**: Evaluator, Modelle, Konfiguration, Notifier (Fake-Versand/Fake-SMTP), Sensor (Fake-MQTT), Sender (Fake-Opener + Fake-Uhr), Processor.
- **Integration**: echter HTTP-Server auf Port 0 + echter Sender + simulierter Sensor (`tests/test_integration.py`).
- **Manuell (offen)**: echter Broker/ESP8266, echter SMTP-Server, Windows-Autostart.

## CI/CD-Pipeline (`.github/workflows/ci.yml`)
1. **quality**: `compileall` (Syntax) + `ruff` (Codequalitaet)
2. **test**: pytest + Coverage (mind. 80 %) auf Ubuntu **und Windows**, Python 3.10 und 3.12
3. **build**: Wheel/sdist + Release-Paket (inkl. `config/` und `deploy/`) als Workflow-Artefakt
4. **release**: bei Tag `v*` GitHub Release mit ZIP

Release erstellen: `git tag v0.1.0 && git push origin v0.1.0`.
