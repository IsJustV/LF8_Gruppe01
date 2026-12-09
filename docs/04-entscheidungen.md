# 4 Architekturentscheidungen (ADR)

| Nr. | Entscheidung | Begruendung | Alternativen / Konsequenz |
|-----|--------------|-------------|---------------------------|
| 1 | Alert-Modul als Bibliothek im Server-Prozess | Anforderung "direkter Aufruf"; kein IPC | eigener Dienst/Queue: mehr Betriebsaufwand |
| 2 | Push per HTTP POST + JSON | einfach, debugbar, ohne Infrastruktur | MQTT/gRPC: zusaetzliche Komponenten |
| 3 | Server nur mit Standardbibliothek (`http.server`) | keine Abhaengigkeiten, ressourcenschonend | Flask komfortabler; Umstieg nur in `api.py` |
| 4 | Client: `urllib` statt `requests` | eine Abhaengigkeit weniger | etwas mehr Code im Sender |
| 5 | Bearer-Token + `hmac.compare_digest` | einfache Authentifizierung | ohne TLS ist das Token mitlesbar: Reverse Proxy empfohlen |
| 6 | INI + Umgebungsvariablen | Vorgabe; Geheimnisse nicht im Repo | INI enthaelt nur Variablen-*Namen* |
| 7 | Temperatur ueber MQTT (ESP8266/DHT22/ESPHome) | Sensor hat kein PC-Interface; Vorgabe | Broker (Mosquitto) ist neue Komponente |
| 8 | Sensor-Schnittstelle (`start/stop/read`) | austauschbar, testbar ohne Hardware | zusaetzlich `SimulatedSensor` |
| 9 | Veralterungspruefung der MQTT-Werte | ausgefallener Sensor soll nicht "gesund" aussehen | `max_age_seconds` |
| 10 | Entprellung im Alert-Modul, Zustand im Speicher | Alert-Modul entscheidet selbst | nach Serverneustart ggf. erneute Mail |
| 11 | Autostart ueber Windows Task Scheduler | ohne Zusatzsoftware, Neustart bei Absturz | echter Windows-Dienst (pywin32/NSSM) aufwendiger |
| 12 | Grenzwert "ueberschritten" = strikt groesser | Wortlaut der Anforderung | in Tests festgeschrieben |
| 13 | Tests mit `unittest`, ausfuehrbar mit pytest | stdlib, kein Zusatzwerkzeug noetig | pytest in CI fuer Coverage |
| 14 | Sensorfehler loest keine Mail aus, hebt aber Alarme nicht auf | vermeidet Fehlalarme und falsche Entwarnung | Heartbeat deckt Totalausfall des Clients ab |
