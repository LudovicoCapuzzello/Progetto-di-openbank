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

## Comandi

| Comando | Cosa fa |
|---|---|
| `uv run fraud-redteam run <scenario.yaml> [--dry-run]` | Esegue uno scenario e genera il report |
| `uv run fraud-redteam report [run_id]` | Rigenera il report di un run (l'ultimo se omesso) |
| `uv run fraud-redteam compare <run_a> <run_b>` | Confronta due run: varchi chiusi, nuovi, persistenti |
| `uv run fraud-redteam stop [run_id]` | Kill switch: ferma subito i run in corso |
| `uv run fraud-redteam serve` | Avvia il mock checkout su http://127.0.0.1:8000 |
| `uv run fraud-redteam stripe-check` | Verifica la chiave Stripe di test con un PaymentIntent da 1 € |
| `uv run fraud-redteam obp-check` | Login su Open Bank Project sandbox e lettura dei conti |
| `uv run fraud-redteam agents` | Elenca i tipi di agente disponibili |

## Configurazione (`.env`, mai committato)

| Variabile | Uso |
|---|---|
| `STRIPE_SECRET_KEY` | Chiave Stripe **di test** (`sk_test_…`); con una chiave live il programma si rifiuta di partire |
| `OBP_BASE_URL`, `OBP_CONSUMER_KEY`, `OBP_USERNAME`, `OBP_PASSWORD` | Utente e consumer della sandbox Open Bank Project (DirectLogin) |
| `OBP_PAYER_ACCOUNTS`, `OBP_MERCHANT_ACCOUNT` | Facoltativi: conti sandbox da usare, nel formato `BANK_ID/ACCOUNT_ID` |
| `ANTHROPIC_API_KEY` | Facoltativo: agente adattivo con Claude (senza chiave usa la baseline bandit) |

## Vincoli di sicurezza (nel codice, modulo `safety`)

1. **Solo target autorizzati**: ogni client HTTP passa da un transport che blocca gli host fuori da `config/safety.yaml`.
2. **Solo dati di test**: carte con BIN fittizi `99…` validi Luhn, carte di test pubblicate da Stripe, identità Faker su `example.com`; chiavi `*_live_` → il run non parte.
3. **Rete simulata**: IP solo dai range di documentazione (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), nessun proxy.
4. **Budget e kill switch**: limite di transazioni, di tempo e di chiamate live per rail; `fraud-redteam stop`; `--dry-run`.
5. **Audit log**: `runs/<run_id>/audit.jsonl`, senza numeri di carta né segreti.
6. **Ogni finding ha una contromisura**: è un campo obbligatorio del modello.

Architettura e scelte di progetto: [docs/ARCHITETTURA.md](docs/ARCHITETTURA.md).
