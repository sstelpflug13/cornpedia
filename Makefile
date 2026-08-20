PYTHON ?= python3
VENV := .venv
PY := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: venv install data db patents test app

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	$(PIP) install -U pip
	$(PIP) install -r requirements.txt

patents:
	$(PYTHON) scripts/ingest_patent_traits.py --limit 0 --sleep 0.20 --commit-every 20

pvp-traits:
	$(PYTHON) scripts/ingest_pvp_traits.py --limit 0 --sleep 0.35 --commit-every 15

qc:
	$(PYTHON) scripts/qc_cleanup.py

db:
	$(PY) -m cornpedia.ingest.build

test:
	$(PY) -m pytest -q

app:
	$(VENV)/bin/streamlit run app/Home.py

# Public beta URL while this Mac is awake. URL changes each run.
share:
	cloudflared tunnel --url http://127.0.0.1:8501 --no-autoupdate
