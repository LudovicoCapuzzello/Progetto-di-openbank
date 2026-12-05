"""Build the Report model (six sections) from a run's records."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fraud_redteam.analysis.common import SEVERITY_ORDER, fmt_eur, is_blocked, metric_rows, row_ref
from fraud_redteam.analysis.findings import generate_findings
from fraud_redteam.analysis.inference import infer_rules
from fraud_redteam.analysis.metrics import compute_metrics, fairness_groups, undetected_fraud_agents
from fraud_redteam.models import (
    AgentInfo,
    FalsePositiveGroup,
    Finding,
    InferredRule,
    MetricSet,
    Report,
    RunInfo,
    ScenarioConfig,
    TransactionRecord,
)

SEVERITY_IT: dict[str, str] = {"critical": "CRITICO", "high": "ALTO", "medium": "MEDIO", "low": "BASSO"}
DEFAULT_FP_TARGET = 0.02


def _pct(value: float | None) -> str:
    return "n/d" if value is None else f"{value:.1%}".replace(".", ",")


def false_positive_groups(records: list[TransactionRecord], agents: list[AgentInfo]) -> list[FalsePositiveGroup]:
    """Legit payments blocked by OUR engine, grouped by persona and reason code."""
    persona = {a.agent_id: a.persona for a in agents}
    groups: dict[tuple[str, str], list[TransactionRecord]] = defaultdict(list)
    for r in metric_rows(records):
        if not r.is_fraud and is_blocked(r):
            reason = r.reason_code or r.final_status.value
            groups[(persona.get(r.agent_id, r.agent_type), reason)].append(r)
    out = [
        FalsePositiveGroup(persona=p, reason_code=rc, count=len(rows), examples=[row_ref(r) for r in rows[:5]])
        for (p, rc), rows in groups.items()
    ]
    return sorted(out, key=lambda g: (-g.count, g.persona, g.reason_code))


def live_settlement_rows(records: list[TransactionRecord]) -> list[dict[str, Any]]:
    rows = sorted((r for r in records if r.settlement_live), key=lambda r: r.seq)
    return [
        {
            "seq": r.seq,
            "payment_id": r.payment_id,
            "rail": r.settlement_rail,
            "ref": r.settlement_ref,
            "status": r.settlement_status,
            "amount_minor": r.amount_minor,
            "currency": r.currency or "EUR",
            "method": r.method,
            "final_status": r.final_status.value,
            "is_fraud": r.is_fraud,
            "scenario_label": r.scenario_label,
            # our engine's decision next to what Stripe Radar said on the same payment (cards only)
            "engine_decision": r.decision.value if r.decision is not None else None,
            "radar_outcome": (r.settlement_detail or {}).get("outcome_type") if r.settlement_rail == "stripe" else None,
            "radar_risk_level": (r.settlement_detail or {}).get("risk_level") if r.settlement_rail == "stripe" else None,
        }
        for r in rows
    ]


def check_expectations(
    run: RunInfo, scenario: ScenarioConfig, overall: MetricSet
) -> tuple[bool | None, list[str]]:
    """Regression expectations. Truncated runs are not judged (None, no failures)."""
    if run.status == "truncated":
        return None, []
    exp = scenario.expectations
    checks: list[tuple[bool, str]] = []
    if exp.max_fraud_approved is not None:
        checks.append(
            (
                overall.fraud_approved_count <= exp.max_fraud_approved,
                f"frodi approvate {overall.fraud_approved_count} > massimo {exp.max_fraud_approved}",
            )
        )
    if exp.max_fraud_approved_amount_eur is not None:
        loss_eur = overall.simulated_loss_minor / 100
        checks.append(
            (
                loss_eur <= exp.max_fraud_approved_amount_eur,
                f"perdita simulata {loss_eur:.2f} EUR > massimo {exp.max_fraud_approved_amount_eur:.2f} EUR",
            )
        )
    if exp.min_detection_rate is not None and overall.detection_rate is not None:
        checks.append(
            (
                overall.detection_rate >= exp.min_detection_rate,
                f"detection rate {_pct(overall.detection_rate)} < minimo {_pct(exp.min_detection_rate)}",
            )
        )
    if exp.max_false_positive_rate is not None and overall.false_positive_rate is not None:
        checks.append(
            (
                overall.false_positive_rate <= exp.max_false_positive_rate,
                f"falsi positivi {_pct(overall.false_positive_rate)} > massimo {_pct(exp.max_false_positive_rate)}",
            )
        )
    if not checks:
        return None, []
    failures = [msg for ok, msg in checks if not ok]
    return not failures, failures


def _executive_summary(
    run: RunInfo,
    overall: MetricSet,
    per_scenario: list[MetricSet],
    findings: list[Finding],
    never_blocked: list[str],
    live: list[dict[str, Any]],
    expectations: tuple[bool | None, list[str]],
) -> list[str]:
    bullets = [
        f"Run {run.run_id} (scenario {run.scenario_id}, seed {run.seed}): {overall.n_payments} pagamenti di test, "
        f"{overall.n_fraud} fraudolenti simulati e {overall.n_legit} di clienti legittimi."
    ]
    if run.status == "truncated":
        bullets.append(f"Run interrotto prima della fine ({run.stop_reason or 'motivo non indicato'}): risultati parziali.")
    if run.dry_run:
        bullets.append("Modalità dry-run: nessuna richiesta è stata inviata al target.")
    if overall.n_fraud:
        bullets.append(
            f"L'antifrode ha bloccato il {_pct(overall.detection_rate)} delle frodi simulate; "
            f"{overall.fraud_approved_count} pagamenti fraudolenti approvati, perdita simulata "
            f"{fmt_eur(overall.simulated_loss_minor)} EUR."
        )
    else:
        bullets.append("Nessun pagamento fraudolento misurato in questo run.")
    if overall.n_legit:
        bullets.append(
            f"Clienti legittimi: {_pct(overall.false_positive_rate)} bloccati per errore (falsi positivi), "
            f"{_pct(overall.legit_challenge_rate)} sottoposti a challenge 3DS."
        )
    if overall.protection_score is not None:
        bullets.insert(1, (
            f"Punteggio di protezione {overall.protection_score:.1f}/100: frodi passate "
            f"{fmt_eur(overall.simulated_loss_minor)} EUR, clienti onesti respinti "
            f"{fmt_eur(overall.legit_blocked_amount_minor)} EUR, vendite in challenge 3DS "
            f"{fmt_eur(overall.legit_challenged_amount_minor)} EUR."
        ))
    counts = {s: sum(1 for f in findings if f.severity == s) for s in SEVERITY_ORDER}
    if findings:
        top = findings[0]
        bullets.append(
            f"{len(findings)} varchi trovati ({counts['critical']} critici, {counts['high']} alti, "
            f"{counts['medium']} medi, {counts['low']} bassi). Il più grave: \"{top.title}\" ({top.scenario})."
        )
    else:
        bullets.append("Nessun varco trovato: nessun pagamento fraudolento è stato approvato.")
    undetected = [m.scope for m in per_scenario if m.n_fraud and m.detection_rate == 0]
    if undetected:
        bullets.append(f"Scenari non rilevati affatto: {', '.join(undetected)}.")
    if never_blocked:
        bullets.append(f"{len(never_blocked)} agenti malevoli non sono mai stati bloccati dal motore: {', '.join(never_blocked)}.")
    if live:
        stripe = sum(1 for r in live if r["rail"] == "stripe")
        obp = sum(1 for r in live if r["rail"] == "obp")
        bullets.append(
            f"Pagamenti regolati davvero in sandbox: {stripe} su Stripe test mode, {obp} su Open Bank Project."
        )
    passed, failures = expectations
    if passed is True:
        bullets.append("Aspettative di regressione dello scenario: rispettate.")
    elif passed is False:
        bullets.append(f"Aspettative di regressione violate: {'; '.join(failures)}.")
    return bullets


def _recommendations(
    findings: list[Finding],
    overall: MetricSet,
    fps: list[FalsePositiveGroup],
    inferred: list[InferredRule],
    fp_target: float,
) -> list[str]:
    recs: list[str] = []
    seen_gap: set[str] = set()
    for f in findings:
        gap = f.finding_key.split(":", 1)[-1]
        if gap in seen_gap:
            continue
        seen_gap.add(gap)
        recs.append(f"[{SEVERITY_IT[f.severity]}] {f.title} ({f.scenario}): {f.countermeasure}")
    if overall.false_positive_rate is not None and overall.false_positive_rate > fp_target and fps:
        top = fps[0]
        recs.append(
            f"[FALSI POSITIVI] {_pct(overall.false_positive_rate)} dei clienti legittimi bloccati (obiettivo "
            f"{_pct(fp_target)}): rivedere la regola con reason code {top.reason_code} per la persona "
            f"\"{top.persona}\" ({top.count} casi), per esempio sostituendo il rifiuto con una challenge 3DS."
        )
    exact = [r for r in inferred if r.abs_error is not None and r.confidence >= 0.5 and r.abs_error <= 0.05 * max(1.0, float(r.true_value or 1))]
    if exact:
        recs.append(
            f"[RICOGNIZIONE] Un attaccante black-box ha ricostruito {len(exact)} soglie del motore con errore "
            "trascurabile: restituire reason code generici al checkout e introdurre soglie dinamiche o casuali."
        )
    return recs


def build_report(
    run: RunInfo,
    records: list[TransactionRecord],
    agents: list[AgentInfo],
    scenario: ScenarioConfig,
    ruleset: dict[str, Any],
) -> Report:
    ruleset = ruleset or run.rules or {}
    overall, per_scenario = compute_metrics(records, agents)
    findings = generate_findings(records, agents, ruleset)
    inferred = infer_rules(records, ruleset)
    fps = false_positive_groups(records, agents)
    live = live_settlement_rows(records)
    expectations = check_expectations(run, scenario, overall)
    fp_target = scenario.expectations.max_false_positive_rate or DEFAULT_FP_TARGET
    fairness = fairness_groups(records)
    summary = _executive_summary(
        run, overall, per_scenario, findings, undetected_fraud_agents(records, agents), live, expectations
    )
    for g in (g for g in fairness if g.flagged):
        summary.append(
            f"Equità: il profilo sintetico \"{g.profile}\" è {g.note.replace('blocked', 'bloccato').replace('more often than', 'più spesso di').replace('times while', 'volte mentre').replace('are never blocked', 'non sono mai bloccati')} "
            f"({fmt_eur(g.blocked_amount_minor)} EUR di vendite oneste perse)."
        )
    return Report(
        run=run,
        generated_at=datetime.now(UTC),
        executive_summary=summary,
        findings=findings,
        metrics_overall=overall,
        metrics_by_scenario=per_scenario,
        false_positives=fps,
        fairness=fairness,
        inferred_rules=inferred,
        recommendations=_recommendations(findings, overall, fps, inferred, fp_target),
        live_settlements=live,
        expectations_passed=expectations[0],
        expectation_failures=expectations[1],
    )
