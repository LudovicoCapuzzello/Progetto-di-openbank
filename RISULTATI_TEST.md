# Risultati dei test — 5 dicembre 2026

Repository `LudovicoCapuzzello/Progetto-di-openbank`, partito da `main` al commit `f84e016`. Modifiche sul branch `feat/ruleset-rafforzato-e-agente-haiku` (non ancora committate).

Ambiente: Windows 11, Python 3.13.12 (Miniconda) in `.venv`, dipendenze alle stesse versioni di `uv.lock`.

## Modifiche fatte

1. **`config/fraud_rules_hardened.yaml`**: due regole nuove.
   - `velocity_card_1h_soft`: 3DS dal 3° uso della stessa carta in un'ora (contro velocity abuse).
   - `micro_amount_3ds`: 3DS su ogni pagamento sotto i 3 € (contro card testing).
   - Documentato che low-and-slow non si può chiudere con questi tipi di regole.
2. **`config/scenarios/demo.yaml`**: soglie attese più severe. Ora il ruleset base **fallisce** e quello rafforzato **passa**.
3. **`config/scenarios/adaptive.yaml`** (nuovo): agente bandit contro agente Claude (**Haiku 5.5**, `claude-haiku-5-5`) sullo stesso ruleset, con clienti legittimi.
4. **`README.md`**: aggiunti il passo 4 della demo (scenario adattivo) e una nota sul varco che resta aperto.

## 1. Test automatici

`pytest`: **246 passati, 1 saltato** (il controllo live su Stripe, che si attiva a mano). Nessun errore.

## 2. Demo offline (`demo.yaml`, 7 giorni simulati)

| | Ruleset base | Rafforzato (prima) | Rafforzato (ora) |
|---|---:|---:|---:|
| Detection rate | 55,9% | 59,2% | **71,4%** |
| Falsi positivi | 1,0% | 1,0% | **1,0%** |
| Clienti legittimi in 3DS | 3,1% | 3,1% | 3,1% |
| Frodi approvate | 59 | 48 | **30** |
| Perdita simulata | 2.040 € | 1.446 € | **924 €** |
| Soglie attese | FALLITO | FALLITO | **PASSATO** |

`compare` tra ruleset base e rafforzato: **11 varchi chiusi** (prima erano 6), 0 nuovi, 9 ancora aperti.

| Scenario | Base | Rafforzato (ora) |
|---|---:|---:|
| card_testing | 65,9% | **96,2%** |
| velocity_abuse | 65,9% | **82,1%** |
| geo_mismatch | 56,0% | **100%** |
| bin_enumeration | 100% | 100% |
| synthetic_identity | 100% | 100% |
| low_and_slow | 0% | **0%** (635 € di perdita) |

**Low-and-slow resta aperto, e lo dichiariamo apertamente.** Ogni identità ha carta, dispositivo, IP e account propri e fa un piccolo pagamento circa una volta al giorno: per singola entità è identica a un cliente normale. Per vederla serve collegare le entità tra loro (analisi a grafo). È un buon punto per la roadmap da presentare ai giudici.

## 3. Agenti adattivi (`adaptive.yaml`, 2 giorni simulati)

| Agente | Ruleset base: detection / perdita | Rafforzato: detection / perdita |
|---|---|---|
| adaptive_bandit | 58,8% / 1.132 € | 64,7% / 890 € |
| adaptive_llm | 58,8% / 1.258 € | 73,3% / 520 € |

**Attenzione:** senza `ANTHROPIC_API_KEY` l'agente Claude non chiama Haiku. Il log registra `llm_unavailable: no_credentials` e l'agente usa il bandit come ripiego. I numeri di `adaptive_llm` qui sopra sono quindi **del bandit**: il confronto vero Claude contro bandit richiede la chiave.

## 4. Scenario live in modalità offline (`live-demo.yaml --offline`)

51 pagamenti, detection rate 50%, falsi positivi 0%, soglie attese superate. Nessuna chiamata a Stripe o OBP.

## 5. Connessione alle sandbox

Open Bank Project sandbox raggiungibile (HTTP 200). API Stripe raggiungibile (HTTP 401 senza chiave, come previsto).

## 6. Cosa manca (da fare a cura del team)

Il file `.env` esiste (copiato da `.env.example`, ignorato da Git) ma è vuoto. Servono:

| Variabile | Serve per | Dove si trova |
|---|---|---|
| `ANTHROPIC_API_KEY` | Agente Claude Haiku in `adaptive.yaml` | console.anthropic.com → API Keys |
| `STRIPE_SECRET_KEY` | Pagamenti con carta su Stripe in `live-demo.yaml` | Dashboard Stripe in **modalità Test** → Developers → API keys (`sk_test_...`) |
| `OBP_CONSUMER_KEY` | Bonifici su OBP in `live-demo.yaml` | apisandbox-portal.openbankproject.com → Get API Key |
| `OBP_USERNAME`, `OBP_PASSWORD` | Login OBP | Utente sandbox, da inserire con `.venv\Scripts\python scripts\set_obp_credentials.py` (la password non può contenere virgole né virgolette) |

Comandi da lanciare quando le chiavi ci sono:

```powershell
.venv\Scripts\fraud-redteam stripe-check
.venv\Scripts\fraud-redteam obp-check
.venv\Scripts\fraud-redteam obp-setup
.venv\Scripts\fraud-redteam run config\scenarios\live-demo.yaml
.venv\Scripts\fraud-redteam run config\scenarios\adaptive.yaml
```

## 7. Problemi ancora aperti

1. Low-and-slow non rilevato (vedi sopra): limite del motore a regole, da presentare come roadmap.
2. Clienti nuovi: 16,7% di falsi positivi (2 su 12: un pagamento da 251 € messo in revisione e un 3DS non superato). È invariato tra i due ruleset.
3. Il confronto Claude contro bandit non è ancora reale: serve la chiave Anthropic.
4. La domanda 3 della challenge (distinguere umano e agente AI) non è ancora coperta.
