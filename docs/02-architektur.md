# 2 Design: Architektur

## Bewertung der Drei-Modul-Architektur
Sinnvoll. Client und Server sind getrennte Prozesse. Das Alert-Modul ist eine Bibliothek im
Server-Prozess und wird direkt aufgerufen (kein eigener Dienst, weniger Komplexitaet).
Zusaetzlich gibt es ein kleines gemeinsames Paket (`common`) fuer Nachrichtenformat und
Konfiguration, damit Client und Server nicht auseinanderlaufen.

```mermaid
flowchart LR
    DHT[DHT22] --> ESP[ESP8266 + ESPHome]
    ESP -- "MQTT publish" --> MQ[(Mosquitto)]
    subgraph Client [Ueberwachter Windows-Server]
      MQ -- subscribe --> SENS[sensors.py]
      COL[collectors.py psutil] --> AG[agent.py]
      SENS --> AG
      AG --> SND[sender.py Puffer + Backoff]
    end
    SND -- "HTTP POST /api/v1/metrics" --> API
    subgraph Server [Monitoring-Server]
      API[api.py] --> PROC[processor.py]
      PROC --> EVAL[evaluator.py]
      PROC --> LOG[(Log)]
      PROC -- "bei CRITICAL" --> ALERT[alert/notifier.py]
      HB[Heartbeat-Thread] --> PROC
    end
    ALERT -- SMTP --> MAIL[[E-Mail]]
```

## Verantwortlichkeiten
| Modul | Aufgabe | Kennt NICHT |
|-------|---------|-------------|
| `common/models.py` | Nachrichtenformat, Validierung, `Level` | Netzwerk, Dateien |
| `common/config.py` | INI laden/validieren, Umgebungsvariablen | Fachlogik |
| `server/evaluator.py` | Wert + Grenzen -> Level (reine Funktion) | Logging, Mail |
| `server/processor.py` | bewerten, loggen, Alert aufrufen | HTTP |
| `server/api.py` | HTTP, Authentifizierung, Validierung | Grenzwerte |
| `alert/notifier.py` | SMTP, Entprellung, Recovery | Messwerte, HTTP |
| `client/collectors.py` | psutil-Messung | Netzwerk |
| `client/sensors.py` | Temperatur (MQTT / simuliert) | HTTP zum Server |
| `client/sender.py` | Uebertragung, Puffer, Retry | Messung |

Jeder Teil ist einzeln testbar: Die Bewertung braucht keinen Server, der Notifier kein SMTP
(Versandfunktion austauschbar), der Sensor keinen MQTT-Broker.

## Ablauf einer Messung
1. Agent liest CPU/RAM/Disk (je Metrik isoliert: ein Fehler stoppt die anderen nicht).
2. Agent liest den letzten MQTT-Temperaturwert; bei Fehler `value: null` + `error`.
3. Sender reiht den Report in den Puffer ein und sendet (aelteste zuerst).
4. Server prueft Token + Schema, bewertet jede Metrik, schreibt eine Logzeile je Metrik.
5. Bei CRITICAL ruft der Server `notify_critical()` auf; der Notifier entscheidet ueber den Versand.

## Entprellung im Alert-Modul (pro Host + Metrik + Label)
| Ereignis | Aktion |
|----------|--------|
| erstes CRITICAL | Mail, Zustand "aktiv" |
| weiteres CRITICAL, Cooldown nicht abgelaufen | nichts |
| weiteres CRITICAL, Cooldown abgelaufen | Erinnerungsmail |
| OK/WARNING bei aktivem Zustand | Recovery-Mail, Zustand "inaktiv" |
| Messwert unbekannt (Sensorfehler) | Alarm bleibt bestehen |
| SMTP-Fehler | geloggt, Zustand unveraendert, naechster Versuch bei naechster Meldung |

## Heartbeat
Ein Hintergrundthread prueft periodisch, ob ein bekannter Client laenger als
`heartbeat_timeout_seconds` nichts gesendet hat -> CRITICAL `metric=heartbeat`.
Grenze: Clients, die sich seit einem Serverstart noch nie gemeldet haben, sind unbekannt.

## Fehlerverhalten des Clients
| Situation | Verhalten |
|-----------|-----------|
| Server nicht erreichbar / 5xx / Timeout | Report im Puffer (max. `buffer_size`), Backoff 5, 10, 20 ... s bis `max_backoff_seconds` |
| Puffer voll | aeltester Report wird verworfen (Warnung im Log) |
| HTTP 4xx (z. B. 401) | Report wird verworfen (blockiert sonst die Queue), Fehler im Log |
| MQTT-Broker weg | paho verbindet automatisch neu; Temperatur gilt nach `max_age_seconds` als gestoert |
| Sensor `offline` (ESPHome-Verfuegbarkeit) | `room_temp_c` mit Fehler `sensor reported offline` |
