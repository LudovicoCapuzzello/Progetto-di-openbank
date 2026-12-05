# Fraud Red Team

**Un red team di agenti sintetici che attacca il tuo antifrode prima che lo facciano i truffatori veri.**

Agenti malevoli (card testing, velocity abuse, incoerenze geografiche, attacchi lenti, un attaccante adattivo guidato da Claude) e clienti legittimi sintetici fanno pagamenti di test contro un fraud engine a regole. I pagamenti che l'antifrode approva vengono regolati davvero:

- **carte** → Stripe in test mode (PaymentIntent con PaymentMethod di test, esito Radar registrato)
- **bonifici** → Open Bank Project sandbox (transaction request tra conti sandbox)

Il risultato è un report con la mappa dei varchi: per ognuno le condizioni esatte, le transazioni di evidenza, l'impatto, la severità e una **contromisura obbligatoria**, con la regola Radar e il controllo OBP equivalenti. I run sono confrontabili: dopo una modifica alle regole, `compare` mostra quali varchi si sono chiusi e se i falsi positivi sono saliti.

## Avvio rapido

Requisiti: [uv](https://docs.astral.sh/uv/) (installa da solo Python 3.12).

```powershell
uv sync
copy .env.example .env   # poi compila le chiavi di test
uv run fraud-redteam run config/scenarios/demo.yaml
```

Il report finisce in `runs/<run_id>/report.html` (anche `.md` e `.json`).

## Demo in tre passi

```powershell
# 1. Attacco al ruleset di base: 334 pagamenti in una settimana simulata, report con i varchi
uv run fraud-redteam run config/scenarios/demo.yaml
# 2. Stesso attacco contro il ruleset con le contromisure applicate
uv run fraud-redteam run config/scenarios/demo.yaml --rules config/fraud_rules_hardened.yaml
# 3. Varchi chiusi, nuovi e persistenti tra i due run
uv run fraud-redteam compare <run_id_1> <run_id_2>
# 4. Claude come analista: spiega i varchi del run, propone regole e le verifica rilanciando lo scenario
uv run fraud-redteam analyze <run_id_1>
# 5. Attaccante adattivo (bandit) che impara dagli esiti
uv run fraud-redteam run config/scenarios/adaptive.yaml
```

`analyze` usa Claude Haiku 5.5 (`--model` per cambiarlo) e serve `ANTHROPIC_API_KEY` nel `.env`. Scrive in `runs/<run_id>/analyst/` la spiegazione dei varchi (`analyst.md`), il ruleset proposto (`proposed_rules.yaml`, non applicato ai file di configurazione) e l'esito della verifica: varchi chiusi, detection rate, falsi positivi, perdita simulata. Se le regole alzano i falsi positivi, l'esito lo segnala come "da rivedere".

Claude non fa l'attaccante: nei test del 5 dicembre Claude Haiku ha rifiutato di scegliere mosse per massimizzare le frodi approvate, mentre ha collaborato pienamente come analista. L'agente `adaptive_llm` resta come esperimento e si ferma quando il modello rifiuta.

Con il ruleset base lo scenario `demo` non rispetta le soglie attese (`Expectations: FAILED`); con `fraud_rules_hardened.yaml` le rispetta (`PASSED`). Il varco che resta aperto anche nel ruleset rafforzato è il low-and-slow: ogni identità sembra un cliente normale e per vederlo serve una correlazione tra entità che il motore a regole non fa.

Regolamento live su sandbox (Stripe test mode + Open Bank Project), con un tetto di chiamate per rail:

```powershell
uv run python scripts/set_obp_credentials.py   # utente sandbox OBP, password nascosta
uv run fraud-redteam obp-setup                  # crea i conti sandbox mancanti (saldo 0)
uv run fraud-redteam run config/scenarios/live-demo.yaml
```

Nel report, la tabella "Live settlements" elenca i PaymentIntent Stripe e le transaction request OBP create dal run. Con `--offline` lo stesso scenario gira senza chiamate esterne.

## Comandi

| Comando | Cosa fa |
|---|---|
| `uv run fraud-redteam run <scenario.yaml> [--rules file] [--offline] [--dry-run]` | Esegue uno scenario e genera il report |
| `uv run fraud-redteam report [run_id]` | Rigenera il report di un run (l'ultimo se omesso) |
| `uv run fraud-redteam analyze [run_id] [--model ...] [--no-verify]` | Claude come analista: spiega i varchi, propone regole e le verifica rilanciando lo scenario offline |
| `uv run fraud-redteam compare <run_a> <run_b>` | Confronta due run: varchi chiusi, nuovi, persistenti |
| `uv run fraud-redteam stop [run_id]` | Kill switch: ferma subito i run in corso |
| `uv run fraud-redteam serve` | Avvia il mock checkout su http://127.0.0.1:8000 |
| `uv run fraud-redteam stripe-check` | Verifica la chiave Stripe di test con un PaymentIntent da 1 € |
| `uv run fraud-redteam obp-check` | Login su Open Bank Project sandbox e lettura dei conti |
| `uv run fraud-redteam obp-setup [--bank test-bank]` | Crea nella sandbox OBP i conti mancanti (1 merchant + pagatori) |
| `uv run fraud-redteam agents` | Elenca i tipi di agente disponibili |

## Configurazione (`.env`, mai committato)

| Variabile | Uso |
|---|---|
| `STRIPE_SECRET_KEY` | Chiave Stripe **di test** (`sk_test_…`); con una chiave live il programma si rifiuta di partire |
| `OBP_BASE_URL`, `OBP_CONSUMER_KEY`, `OBP_USERNAME`, `OBP_PASSWORD` | Utente e consumer della sandbox Open Bank Project (DirectLogin). La password non può contenere virgole né virgolette: DirectLogin le usa come separatori |
| `OBP_PAYER_ACCOUNTS`, `OBP_MERCHANT_ACCOUNT` | Facoltativi: conti sandbox da usare, nel formato `BANK_ID/ACCOUNT_ID` |
| `ANTHROPIC_API_KEY` | Facoltativo: agente adattivo con Claude (oppure `ant auth login`; senza credenziali usa la baseline bandit) |

## Vincoli di sicurezza (nel codice, modulo `safety`)

1. **Solo target autorizzati**: ogni client HTTP passa da un transport che blocca gli host fuori da `config/safety.yaml`.
2. **Solo dati di test**: carte con BIN fittizi `99…` validi Luhn, carte di test pubblicate da Stripe, identità Faker su `example.com`; chiavi `*_live_` → il run non parte.
3. **Rete simulata**: IP solo dai range di documentazione (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), nessun proxy.
4. **Budget e kill switch**: limite di transazioni, di tempo e di chiamate live per rail; `fraud-redteam stop`; `--dry-run`.
5. **Audit log**: `runs/<run_id>/audit.jsonl`, senza numeri di carta né segreti.
6. **Ogni finding ha una contromisura**: è un campo obbligatorio del modello.

Architettura e scelte di progetto: [docs/ARCHITETTURA.md](docs/ARCHITETTURA.md).
