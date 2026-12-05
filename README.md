# Fraud Red Team

**Un red team di agenti sintetici che attacca il tuo antifrode prima che lo facciano i truffatori veri, e un analista AI che propone come chiudere i varchi e verifica da solo se le correzioni funzionano.**

Agenti malevoli (card testing, velocity abuse, incoerenze geografiche, attacchi lenti, identità sintetiche, BIN enumeration, bot di checkout, agenti AI dirottati) e clienti legittimi sintetici (persone e agenti AI che fanno acquisti per l'utente) fanno pagamenti di test contro un fraud engine a regole. Il risultato è una mappa dei varchi con contromisure, confrontabile run dopo run.

I pagamenti che l'antifrode approva possono essere regolati davvero in sandbox:
- **carte** → Stripe in test mode (PaymentIntent con PaymentMethod di test, esito Radar registrato);
- **bonifici** → Open Bank Project sandbox (transaction request tra conti sandbox).

## Le tre domande della challenge

| Domanda | Risposta del progetto | Prova |
|---|---|---|
| **Far pagare un agente AI restando in controllo?** | L'utente firma un **mandato** per il suo agente (limite per pagamento). Il motore verifica la firma: un agente dirottato che spende oltre il mandato, o che presenta un mandato falsificato, viene rifiutato. | `config/scenarios/agentic.yaml`: agenti `rogue_ai_agent` bloccati al 100%, perdita 0 € |
| **Fermare le frodi senza bloccare i clienti legittimi?** | Ogni run misura insieme frodi fermate, falsi positivi e 3DS sui clienti onesti. L'analista Claude propone regole, il simulatore le verifica e scarta quelle che disturbano i clienti. | Demo: detection dal 55,9% al 71,4% con falsi positivi fermi all'1,0% |
| **Distinguere un umano da un agente AI e trattarli in modo diverso?** | Tre segnali: tipo di cliente dichiarato, tempo di compilazione del checkout, mandato firmato. Bot non dichiarati → 3DS o revisione; agenti verificati entro il mandato → nessun 3DS che non potrebbero completare. | Regola anti-bot ingenua: 50,6% di falsi positivi; regole con mandato: 0,6% |

## Risultati (simulazione offline, riproducibile con il seed)

**Demo** (`demo.yaml`, 7 giorni simulati, 334 pagamenti):

| | Ruleset base | Ruleset rafforzato |
|---|---:|---:|
| Frodi fermate dall'antifrode | 55,9% | **71,4%** |
| Falsi positivi | 1,0% | **1,0%** |
| Perdita simulata | 2.040 € | **924 €** |
| Soglie attese dello scenario | FALLITE | **SUPERATE** |

`compare` tra i due run: 11 varchi chiusi, 0 nuovi.

**Commercio agentico** (`agentic.yaml`: persone, agenti AI legittimi, agenti dirottati, bot):

| Ruleset | Frodi fermate | Falsi positivi | Perdita |
|---|---:|---:|---:|
| Non sa degli agenti (`fraud_rules_hardened.yaml`) | 45,8% | 0,6% | 9.084 € |
| Regola anti-bot ingenua (`fraud_rules_agentic_naive.yaml`) | 100% | **50,6%**: blocca tutti gli agenti AI legittimi | 0 € |
| **Mandati firmati** (`fraud_rules_agentic.yaml`) | **100%** | **0,6%** | **0 €** |

**Analista Claude** (`analyze`, Claude Haiku 5.5, esempio del 5 dicembre sul run demo con ruleset base; le proposte del modello possono cambiare da un'esecuzione all'altra):

| Giro | Frodi fermate | Falsi positivi | Clienti onesti in 3DS | Perdita | Esito |
|---|---:|---:|---:|---:|---|
| prima | 55,9% | 1,0% | 3,1% | 2.040 € | |
| 1 | 63,7% | 1,6% | 15,7% | 1.123 € | da rivedere |
| 2 (scelto) | **63,7%** | **1,0%** | **3,1%** | **1.123 €** | miglioramento |

Al secondo giro Claude riceve quali sue regole hanno fermato clienti legittimi e le corregge: **l'AI propone, il simulatore verifica, la persona decide.** Le regole proposte non vengono mai applicate da sole ai file di configurazione.

## Come il progetto risponde ai criteri di valutazione

| Criterio | Cosa c'è | Dove verificarlo |
|---|---|---|
| **Completion** | Prototipo end-to-end funzionante: 8 tipi di attacco e 6 profili legittimi, fraud engine a regole, orchestratore a eventi discreti, report HTML/MD/JSON, confronto tra run, analista AI con verifica, rail Stripe e OBP. 292 test automatici. | `uv run pytest`, demo qui sotto |
| **Business Viability** | Problema reale e attuale (regole antifrode tarate a mano e il traffico agentico in arrivo), clienti chiari, modello di ricavo e roadmap. | Sezione "Business" |
| **Challenges** | Tutte e tre le domande coperte con codice, scenari e numeri. | Tabelle sopra, `config/scenarios/agentic.yaml` |
| **Usage of tech** | Stripe test mode (PaymentIntent, Radar), Open Bank Project sandbox (DirectLogin, transaction request), Claude API (Haiku 5.5 con structured outputs), FastAPI, pydantic. | `src/fraud_redteam/settlement/`, `src/fraud_redteam/analysis/llm_analyst.py` |
| **Technical Excellence** | Ciclo chiuso: simulazione → spiegazione → proposta → verifica automatica → revisione. Simulazione deterministica. Sicurezza nel codice (allowlist, guardia sui dati di test, rifiuto delle chiavi live, kill switch, audit). Gestione esplicita dei rifiuti del modello. | Sezioni "Analista Claude" e "Vincoli di sicurezza" |

## Avvio rapido

Requisiti: [uv](https://docs.astral.sh/uv/) (installa da solo Python 3.12). In alternativa: `python -m venv .venv`, poi `.venv\Scripts\pip install -e . pytest pytest-asyncio`.

```powershell
uv sync
copy .env.example .env   # poi compila le chiavi di test
uv run fraud-redteam run config/scenarios/demo.yaml
```

Il report finisce in `runs/<run_id>/report.html` (anche `.md` e `.json`).

## Demo (5 minuti)

Conviene lanciare i comandi prima della presentazione: `analyze` richiede circa un minuto.

```powershell
# 1. Il problema: attacco al ruleset di base, report con i varchi (55,9% di frodi fermate)
uv run fraud-redteam run config/scenarios/demo.yaml
# 2. L'analista: Claude spiega i varchi, propone regole, le verifica e le corregge al secondo giro
uv run fraud-redteam analyze <run_id_del_passo_1>
# 3. Il prima e dopo: ruleset rafforzato, soglie superate, varchi chiusi
uv run fraud-redteam run config/scenarios/demo.yaml --rules config/fraud_rules_hardened.yaml
uv run fraud-redteam compare <run_id_1> <run_id_3>
# 4. Umano o agente AI: lo stesso traffico contro tre ruleset
uv run fraud-redteam run config/scenarios/agentic.yaml --rules config/fraud_rules_hardened.yaml
uv run fraud-redteam run config/scenarios/agentic.yaml --rules config/fraud_rules_agentic_naive.yaml
uv run fraud-redteam run config/scenarios/agentic.yaml
# 5. Attaccante adattivo (bandit) che impara dagli esiti
uv run fraud-redteam run config/scenarios/adaptive.yaml
```

Copione:
1. **Il problema** (30 s): le regole antifrode si tarano a mano e si scoprono i buchi quando arrivano le perdite. Con gli agenti AI che pagano arriva anche traffico nuovo.
2. **Attacco** (60 s): report del passo 1. Detection al 55,9%, varchi con condizioni esatte, low-and-slow invisibile.
3. **Analista AI** (60 s): `analyze`. Al giro 1 il 3DS sui clienti onesti sale al 15,7% ("da rivedere"); al giro 2 Claude corregge da solo e la perdita scende da 2.040 € a 1.123 € senza disturbare nessun cliente in più.
4. **Agenti AI** (60 s): la regola anti-bot ingenua blocca il 50% dei clienti legittimi; con i mandati firmati le frodi fermate sono il 100% e i falsi positivi lo 0,6%.
5. **Chiusura** (30 s): sicurezza (solo sandbox e dati sintetici), business, roadmap.

## Analista Claude (`analyze`)

```powershell
uv run fraud-redteam analyze <run_id> [--rounds 2] [--model claude-haiku-5-5] [--no-verify]
```

1. Legge il report del run: varchi, metriche, profili dei clienti legittimi, falsi positivi, ruleset attuale.
2. Spiega in italiano perché ogni frode è passata e cosa la chiuderebbe.
3. Propone regole per il motore. Il sistema le converte e le valida con i modelli del motore: quelle non valide vengono scartate e segnalate.
4. Elenca i rischi che queste regole non possono chiudere (per esempio il low-and-slow, che richiede di collegare le identità tra loro).
5. **Verifica**: rilancia lo stesso scenario offline con le regole proposte e confronta i due run.
6. **Revisione**: se l'esito è "da rivedere" (salgono i falsi positivi o il 3DS sui clienti onesti), Claude riceve quali sue regole hanno fermato clienti legittimi e propone un nuovo set.
7. Sceglie il giro con il miglior compromesso e lo scrive in `runs/<run_id>/analyst/proposed_rules.yaml`, da rivedere prima dell'uso. Il resto va in `analyst.md` e `analyst.json`.

Serve `ANTHROPIC_API_KEY` nel `.env` (oppure `ant auth login`). Ogni giro è una chiamata (con Haiku costa meno di un centesimo).

**Perché Claude non fa l'attaccante.** Nei test del 5 dicembre, Claude Haiku usato come attaccante ha rifiutato di scegliere mosse per massimizzare le frodi approvate, anche in simulazione. Ha invece collaborato senza riserve come analista. Abbiamo rispettato il rifiuto: l'attacco adattivo lo fa un algoritmo bandit, e l'agente sperimentale `adaptive_llm` ora si ferma quando il modello rifiuta (campo `declined`), invece di eseguire valori segnaposto.

## Commercio agentico: umano o agente AI

Modulo `src/fraud_redteam/agentic.py`, regole `automation` e `agent_mandate` in `src/fraud_redteam/mock_checkout/fraud_engine/`.

| Segnale | Da dove arriva | Uso nel motore |
|---|---|---|
| `actor` | Dichiarato dal client: `human` o `ai_agent` | Separa i due flussi |
| `session_seconds` | Tempo tra apertura del checkout e invio | Sotto gli 8 secondi, se il client non è un agente verificato → automazione non dichiarata |
| `mandate` | Agente, limite per pagamento, firma | Firma valida ed entro il limite → credito di fiducia (niente 3DS); firma non valida o oltre il limite → rifiuto |

Agenti della simulazione: `benign_ai_shopper` (agente legittimo, IP cloud, checkout in pochi secondi, non riesce a completare un 3DS da solo), `rogue_ai_agent` (agente dirottato: `overspend` o `forged`), `checkout_bot` (automazione che si dichiara umana).

Nella simulazione la firma è un HMAC con una chiave di un registro simulato. In produzione quel ruolo lo svolgono i token o i mandati firmati dei circuiti e dei PSP per i pagamenti agentici.

## Business

- **Problema.** Le regole antifrode si tarano a mano e si verificano in produzione, cioè sui soldi veri e sui clienti veri. Gli agenti AI che pagano per conto degli utenti peggiorano il quadro: le regole pensate per le persone o bloccano gli agenti legittimi o lasciano passare bot e agenti dirottati.
- **Clienti.** Team rischio di PSP e acquirer, team antifrode delle banche, merchant e marketplace che scrivono regole proprie (per esempio Radar), fornitori di soluzioni antifrode che vogliono un banco di prova.
- **Prodotto.** Simulatore e analista eseguiti sul loro ambiente di test, con i loro ruleset: report dei varchi, regole proposte e già verificate, test di regressione prima di ogni modifica.
- **Modello di ricavo.** Abbonamento per ambiente o per volume di simulazioni; licenza on-premise per le banche (i dati non escono); assessment una tantum di "prontezza agentica" con report e ruleset.
- **Perché ora.** I pagamenti fatti da agenti AI stanno arrivando, e ogni merchant dovrà decidere come trattarli. Il simulatore permette di provarlo prima, senza rischi e senza dati personali (tutto è sintetico).
- **Roadmap.**
  1. Analisi a grafo per il low-and-slow.
  2. Adapter verso motori antifrode reali (regole Radar in test mode, motori bancari).
  3. Calibrazione dei profili legittimi sui dati aggregati del cliente.
  4. Dashboard live dell'attacco.

## Comandi

| Comando | Cosa fa |
|---|---|
| `uv run fraud-redteam run <scenario.yaml> [--rules file] [--offline] [--dry-run]` | Esegue uno scenario e genera il report |
| `uv run fraud-redteam report [run_id]` | Rigenera il report di un run (l'ultimo se omesso) |
| `uv run fraud-redteam analyze [run_id] [--rounds N] [--model ...] [--no-verify]` | Claude come analista: spiega i varchi, propone regole, le verifica e le rivede |
| `uv run fraud-redteam compare <run_a> <run_b>` | Confronta due run: varchi chiusi, nuovi, persistenti |
| `uv run fraud-redteam stop [run_id]` | Kill switch: ferma subito i run in corso |
| `uv run fraud-redteam serve` | Avvia il mock checkout su http://127.0.0.1:8000 |
| `uv run fraud-redteam stripe-check` | Verifica la chiave Stripe di test con un PaymentIntent da 1 € |
| `uv run fraud-redteam obp-check` | Login su Open Bank Project sandbox e lettura dei conti |
| `uv run fraud-redteam obp-setup [--bank test-bank]` | Crea nella sandbox OBP i conti mancanti (1 merchant + pagatori) |
| `uv run fraud-redteam agents` | Elenca i tipi di agente disponibili |

Scenari in `config/scenarios/`: `demo.yaml`, `agentic.yaml`, `adaptive.yaml`, `live-demo.yaml` (regolamento reale su Stripe e OBP), `smoke.yaml`.

Regolamento live su sandbox, con un tetto di chiamate per rail:

```powershell
uv run python scripts/set_obp_credentials.py   # utente sandbox OBP, password nascosta
uv run fraud-redteam obp-setup                  # crea i conti sandbox mancanti (saldo 0)
uv run fraud-redteam run config/scenarios/live-demo.yaml
```

Nel report, la tabella "Live settlements" elenca i PaymentIntent Stripe e le transaction request OBP create dal run. Con `--offline` lo stesso scenario gira senza chiamate esterne.

## Configurazione (`.env`, mai committato)

| Variabile | Uso |
|---|---|
| `STRIPE_SECRET_KEY` | Chiave Stripe **di test** (`sk_test_…`); con una chiave live il programma si rifiuta di partire |
| `OBP_BASE_URL`, `OBP_CONSUMER_KEY`, `OBP_USERNAME`, `OBP_PASSWORD` | Utente e consumer della sandbox Open Bank Project (DirectLogin). La password non può contenere virgole né virgolette: DirectLogin le usa come separatori |
| `OBP_PAYER_ACCOUNTS`, `OBP_MERCHANT_ACCOUNT` | Facoltativi: conti sandbox da usare, nel formato `BANK_ID/ACCOUNT_ID` |
| `ANTHROPIC_API_KEY` | Per `analyze` (oppure `ant auth login`) |

## Vincoli di sicurezza (nel codice, modulo `safety`)

1. **Solo target autorizzati**: ogni client HTTP, compreso quello verso l'API di Claude, passa da un transport che blocca gli host fuori da `config/safety.yaml`.
2. **Solo dati di test**: carte con BIN fittizi `99…` validi Luhn, carte di test pubblicate da Stripe, identità Faker su `example.com`; chiavi `*_live_` → il run non parte.
3. **Rete simulata**: IP solo dai range di documentazione (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24), nessun proxy.
4. **Budget e kill switch**: limite di transazioni, di tempo e di chiamate live per rail; `fraud-redteam stop`; `--dry-run`.
5. **Audit log**: `runs/<run_id>/audit.jsonl`, senza numeri di carta né segreti.
6. **Ogni finding ha una contromisura**: è un campo obbligatorio del modello.
7. **Le regole proposte dall'AI non si applicano da sole**: vengono verificate in simulazione e scritte a parte, per la revisione di una persona.

## Limiti noti

- Il **low-and-slow** resta aperto anche con il ruleset rafforzato: ogni identità sembra un cliente normale, e per vederlo serve collegare le entità tra loro.
- I segnali agentici della simulazione sono puliti; nel traffico reale i tempi di checkout e le dichiarazioni dei client sono più rumorosi.
- Le proposte dell'analista dipendono dal modello e possono variare tra un'esecuzione e l'altra: per questo vengono sempre verificate prima di essere mostrate come miglioramento.

Architettura e scelte di progetto: [docs/ARCHITETTURA.md](docs/ARCHITETTURA.md). Risultati dei test del 5 dicembre: [RISULTATI_TEST.md](RISULTATI_TEST.md).
