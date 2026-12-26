# Forecast Change Request Agent

A pre-submission AI agent that helps FMCG sales and marketing teams turn a forecast change proposal
(promotion, price change, listing gain/loss, launch, discontinuation) into a complete,
evidence-checked request before it reaches the demand planner.

> Capstone project, AIM Postgraduate Certificate in Generative AI and Agentic AI.
> Status: in development (Week 23).

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # then add your keys
```

## Data

Promotion history comes from dunnhumby's *Breakfast at the Frat* Source File
(https://www.dunnhumby.com/source-files/). The raw data is **not** included in this repository.
Download it yourself, place the workbook in `data/raw/`, then run:

```bash
python -m fcr_agent.data_prep --xlsx "data/raw/dunnhumby_-_Breakfast_at_the_Frat.xlsx"
```

See `docs/data.md` for how promotion uplift is calculated.

## Run the app

```bash
streamlit run app.py          # browser chat app
python -m fcr_agent.cli       # terminal chat (commands: /submit /draft /reset /quit)
```

## Evaluation

```bash
python -m fcr_agent.evals.run                    # all scenarios in evals/scenarios.yaml
python -m fcr_agent.evals.run --only C01,E03     # a subset
```

Results are written to `docs/eval/<variant>_summary.md` and `docs/eval/<variant>_results.json`.

## Tests

```bash
pytest
```

Data source: dunnhumby Source Files, used for non-commercial academic purposes.
