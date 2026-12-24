# trafo

A technician arrives at a distribution transformer, scans its QR code and sees what matters before touching it: the last SCADA reading, safety risks from its own history, and what was done here before. When the work is finished, the phone sends a signal. The SCADA operator closes the fault and restores power, and cannot do so while anyone is still on site.

A personal project. All data is synthetic: no real transformer, customer or company data is included.

[Türkçe özet](#türkçe-özet)

**Stack:** Python 3.13, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, pytest, Docker

<table>
<tr>
<td width="32%" valign="top"><img src="docs/img/field-page.png" alt="Field page on a phone: safety rule, SCADA status, earlier problems at this transformer"></td>
<td valign="top"><img src="docs/img/control-room.png" alt="Control room: a list of transformers, the most urgent one first"></td>
</tr>
</table>

## How it works

```mermaid
sequenceDiagram
    actor T as Technician
    participant A as trafo
    actor O as SCADA operator
    participant S as SCADA
    S->>A: Readings every 30 seconds
    T->>A: Scans the QR code
    A-->>T: SCADA status, warnings, history
    T->>A: I am on site
    O->>A: Restore power
    A-->>O: Refused, crew on site
    T->>A: Work finished, everyone is clear
    O->>A: Closes the fault, restores power
    S->>A: Energized again
```

There is no real SCADA system behind this. A small simulator sends the readings, and the control room page stands in for the operator's screen. Nothing here switches real equipment.

## Safety rules

- **The page never says that a transformer is safe or dead.** It shows the last reading and its age. After five minutes the reading is marked as old and the technician is told to treat the transformer as live, even on a page that was left open.
- **Power cannot be restored while someone is on site.** Arriving and restoring power take the same database lock, so neither can slip past the other.
- **Technicians report only themselves as clear.** If a phone is dead, the operator can do it after talking to them, and has to write down how it was confirmed.
- **An "unsafe" signal has to be acknowledged** before power returns, and it always leaves an open fault behind.

## Run it

```bash
cp .env.example .env
docker compose up --build --wait
docker compose exec api python -m scripts.seed
```

The seed loads 300 transformers and 24 months of history, December 2024 to November 2026. Then walk through the loop:

1. Open http://localhost:8000/control-room. Sign in with any name and the `API_KEY` from `.env`.
2. Choose a transformer and click **Open the field page**. Sign in with another name and the `FIELD_ACCESS_CODE`.
3. Press **I am on site** and watch the control room.
4. Cut the power, send the "work finished" signal, close the fault and restore the power.

The API is documented at http://localhost:8000/docs.

To scan the codes with a phone, change the port mapping in `docker-compose.yml` to `8000:8000`, replace both secrets in `.env`, and set `BASE_URL` to an address the phone can reach.

## Reliability reports

The outage records also give the indices that utilities report:

- **SAIDI** = Σ(outage minutes × affected customers) / customers served
- **SAIFI** = Σ(affected customers) / customers served
- **CAIDI** = SAIDI / SAIFI

```bash
curl "localhost:8000/api/reports/reliability?district_id=1&from=2025-01&to=2025-12"
```

```json
{
  "district_name": "Alfa",
  "customers_served": 25200.0,
  "total":     {"outage_count": 61, "saidi_minutes": 79.638,  "saifi": 0.697063, "caidi_minutes": 114.2479},
  "planned":   {"outage_count": 29, "saidi_minutes": 49.9943, "saifi": 0.371389, "caidi_minutes": 134.6145},
  "unplanned": {"outage_count": 32, "saidi_minutes": 29.6437, "saifi": 0.325675, "caidi_minutes": 91.0224},
  "open_outages": 0
}
```

(Shortened.) Only finished outages longer than three minutes count, and an outage belongs to the month it started in, Istanbul time. If the customer count of any month is missing, the API returns an error instead of dividing by the wrong number. This is a simplified version for learning: official reporting also separates outages by source, cause and voltage level.

## Design choices

- **A fault is not an outage.** Planned outages have no fault, and power can return before the repair ends. SAIDI uses outages, repair time uses faults.
- **The database enforces what it can.** PostgreSQL constraints reject overlapping outages, duplicate open faults and outages linked to another transformer's fault.
- **Late SCADA readings never overwrite newer ones,** and a source with a fast clock cannot make its readings look fresh for longer.
- **QR codes hold a random token.** Public endpoints never return it.

The commented schema is in [docs/schema.sql](docs/schema.sql).

## Tests

```bash
docker compose up -d db
docker compose exec db createdb -U trafo trafo_test
pip install -r requirements-dev.txt
pytest
```

The tests run on a real PostgreSQL, including the cases where two people act at the same moment. Metric tests compare the API with hand-calculated values, and with a separate Python calculation over the generated data.

## Limits

- Each area has one shared code. The name a person enters is a claim, not proof of identity.
- Reads through the API are public, because the data is synthetic. Crews and QR codes are not.
- Wrong codes are limited to 10 per address in 15 minutes, counted in memory. Run one worker, or add a limit at the proxy. Behind a proxy, set uvicorn's `--forwarded-allow-ips` so that it sees the real addresses.
- The failure rates in the seed data are assumptions, not measurements.

## Türkçe özet

Usta dağıtım trafosuna gelir, üzerindeki QR kodu okutur ve işe başlamadan önce bilmesi gerekenleri görür: SCADA'nın son bilgisi, trafonun geçmişinden gelen güvenlik riskleri ve daha önce ne yapıldığı. İş bitince telefondan sinyal gönderir. Arızayı kapatan ve enerjiyi veren SCADA operatörüdür. Sahada biri varken enerji verilemez.

- **Sayfa hiçbir zaman "güvenli" ya da "enerjisiz" demez.** SCADA'nın son bilgisini ve bunun ne kadar eski olduğunu gösterir. Beş dakikayı geçen bilgi eski sayılır ve ustaya trafoyu enerjili kabul etmesi söylenir.
- **Herkes yalnızca kendisi için "çıktım" diyebilir.** Telefon kapandıysa bunu operatör yapar ve nasıl teyit ettiğini yazar.
- **"Güvensiz" sinyali** operatör onaylamadan geçilemez ve ardında mutlaka açık bir arıza bırakır.
- **Raporlar:** Kesinti kayıtlarından SAIDI (OKSÜRE), SAIFI (OKSIK) ve CAIDI hesaplanır. Üç dakikadan uzun kesintiler sayılır, planlı ve plansız ayrı gösterilir.
- **Veri:** Tamamı sentetiktir. Gerçek bir SCADA bağlantısı yoktur, okumaları bir simülatör gönderir.

Çalıştırmak için yukarıdaki üç komut yeterli. Ardından http://localhost:8000/control-room adresini açın.
