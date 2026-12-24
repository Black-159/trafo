# trafo

Backend for fault, outage and maintenance records on distribution transformers. A technician scans the QR code on a transformer and reports a fault from a phone. The API turns the outage records into the reliability indices utilities track: SAIDI, SAIFI and CAIDI.

A personal project. All data is synthetic: no real transformer, customer or company data is included.

[Türkçe özet](#türkçe-özet)

**Stack:** Python 3.13, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, pytest, Docker

<img src="docs/img/field-page.png" width="280" alt="Mobile page for transformer DEMO-0058, with one open fault and the report form">

## Run it

```bash
cp .env.example .env
docker compose up --build -d
docker compose exec api python -m scripts.seed
```

Open http://localhost:8000/docs. The seed loads 300 transformers and 24 months of history (December 2024 to November 2026).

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

(Shortened.) To get a transformer's QR code:

```bash
curl -H "X-API-Key: change-me-api-key" localhost:8000/api/transformers/1/qr.svg -o qr.svg
```

By default the API only listens on your own computer. To scan the code with a phone, change the port mapping in `docker-compose.yml` to `8000:8000`, replace both secrets in `.env`, and set `BASE_URL` to an address the phone can reach.

## How the metrics are defined

- **SAIDI** = Σ(outage minutes × affected customers) / customers served
- **SAIFI** = Σ(affected customers) / customers served
- **CAIDI** = SAIDI / SAIFI

Only finished outages longer than three minutes count. An outage belongs to the month it started in, Istanbul time. Outages still in progress are reported separately. If the customer count of any month is missing, the API returns an error instead of dividing by the wrong number.

This is a simplified version for learning. Official reporting also separates outages by source, cause and voltage level.

## Design choices

- **A fault is not an outage.** Planned outages have no fault, and power can return before the repair ends. SAIDI uses outages, repair time uses faults.
- **The database enforces the rules.** Overlapping outages, duplicate open faults and outages linked to another transformer's fault are rejected by PostgreSQL constraints.
- **Closing a fault is one atomic `UPDATE`.** When ten requests close the same fault at once, one succeeds and nine get `409`.
- **QR codes hold a random token.** Public endpoints never return it.

The commented schema is in [docs/schema.sql](docs/schema.sql).

## Tests

```bash
docker compose up -d db
docker compose exec db createdb -U trafo trafo_test
pip install -r requirements-dev.txt
pytest
```

The tests run on a real PostgreSQL. Metric tests compare the API with hand-calculated values, and with a separate Python calculation over the generated data.

## Limits

One shared API key, no user accounts. Wrong access codes are limited to 10 per address in 15 minutes, counted in memory: run one worker, or add a limit at the proxy. Behind a proxy, set uvicorn's `--forwarded-allow-ips` so that it sees the real addresses. The failure rates in the seed data are assumptions, not measurements.

## Türkçe özet

Dağıtım trafoları için arıza, kesinti ve bakım kaydı tutan bir backend. Teknisyen trafonun üzerindeki QR kodu okutur, telefonda açılan sayfadan arızayı bildirir. API, kesinti kayıtlarından SAIDI (OKSÜRE), SAIFI (OKSIK) ve CAIDI değerlerini hesaplar.

- **Kurallar veritabanında:** Çakışan kesintiyi ve aynı tipte ikinci açık arızayı PostgreSQL reddeder.
- **Eş zamanlılık:** Aynı arızayı aynı anda kapatan on istekten yalnızca biri başarılı olur.
- **Metrikler:** Üç dakikadan uzun kesintiler sayılır, planlı ve plansız ayrı raporlanır. Sonuçlar elle yapılan hesapla test edilir.
- **Veri:** Tamamı sentetiktir. 300 trafo ve 24 aylık kayıt tek komutla yüklenir.

Çalıştırmak için `.env.example` dosyasını `.env` olarak kopyalayın, `docker compose up --build -d` komutunu, ardından `docker compose exec api python -m scripts.seed` komutunu çalıştırın. API belgeleri http://localhost:8000/docs adresinde açılır.
