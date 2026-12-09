# 3 Schnittstelle Client -> Server

HTTP/1.1 + JSON, Push per POST. Gruende: einfach, mit `curl` debugbar, firewallfreundlich,
nur Standardbibliothek noetig.

## `POST /api/v1/metrics`
Header: `Authorization: Bearer <token>`, `Content-Type: application/json` (max. 64 KiB)

```json
{
  "schema_version": 1,
  "host": "web01",
  "timestamp": "2025-01-15T10:30:00Z",
  "metrics": [
    {"name": "cpu_percent",  "value": 42.5},
    {"name": "ram_percent",  "value": 71.2},
    {"name": "disk_percent", "value": 88.0, "label": "C:\\"},
    {"name": "room_temp_c",  "value": null, "error": "last value is 190s old (max 120s)"}
  ]
}
```
- `timestamp`: UTC, ISO 8601 mit `Z`.
- `label`: optional, unterscheidet mehrere Instanzen einer Metrik (Laufwerk).
- `value: null` + `error`: Messung nicht moeglich (Level `UNKNOWN` im Log).
- Der Metrikname muss einer Sektion `[thresholds.<name>]` entsprechen, sonst wird er ignoriert (Warnung).

## Antworten
| Status | Bedeutung | Client-Reaktion |
|--------|-----------|-----------------|
| 200 | `{"status":"ok","results":[{"metric":"cpu_percent","label":"","level":"OK"}]}` | Report entfernen |
| 400 | ungueltiges JSON/Schema | verwerfen |
| 401 | Token fehlt/falsch | verwerfen, Konfiguration pruefen |
| 411/413 | Content-Length fehlt / Body zu gross | verwerfen |
| 5xx, Timeout, Netzfehler | voruebergehend | puffern, Backoff |

## `GET /health`
`200 {"status":"ok"}`: Lebenszeichen des Servers.

## Temperatur per MQTT (Sensor -> Client)
ESPHome veroeffentlicht pro Messwert ein Topic: `<topic_prefix>/sensor/<name>/state`, Payload = Zahl
als Text ohne Einheit (z. B. `23.5`). Zusaetzlich `<topic_prefix>/status` mit `online`/`offline`.

## Logformat des Servers
```
2025-01-15 10:30:01,123 CRITICAL monitor.server: host=web01 metric=cpu_percent label=- value=97.2 level=CRITICAL limits=80/95 ts=2025-01-15T10:30:00Z
```
Die Stufen OK/WARNING/CRITICAL sind auf INFO/WARNING/CRITICAL des Python-Loggings abgebildet.
