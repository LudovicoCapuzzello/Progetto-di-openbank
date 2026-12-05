"""Engine metrics: detection rate, false positives, precision, time-to-detect, simulated loss.

Only payment rows count (action_kind == "pay", not warm-up) and rows whose final status
is in EXCLUDED_FROM_METRICS (dry run, error, ...) are dropped from every numerator and
denominator. Only blocks by OUR engine (BLOCKED_BY_ENGINE) are detections or false
positives: issuer and rail declines are neither.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import mean

from fraud_redteam.analysis.common import is_approved, is_blocked, metric_rows, ratio
from fraud_redteam.models import AgentInfo, MetricSet, TransactionRecord


def _time_to_detect(rows: list[TransactionRecord]) -> tuple[dict[str, tuple[int, float]], list[str]]:
    """Per fraud agent: (attempts up to and including the first engine block, simulated seconds).

    Returns the detected agents and, separately, the fraud agents never blocked.
    """
    by_agent: dict[str, list[TransactionRecord]] = defaultdict(list)
    for r in rows:
        # Row labels are the ground truth (they honour label_override), not AgentInfo.
        if r.is_fraud:
            by_agent[r.agent_id].append(r)
    detected: dict[str, tuple[int, float]] = {}
    never: list[str] = []
    for agent_id in sorted(by_agent):
        agent_rows = by_agent[agent_id]
        first_ts = agent_rows[0].sim_ts
        for i, r in enumerate(agent_rows):
            if is_blocked(r):
                detected[agent_id] = (i + 1, (r.sim_ts - first_ts).total_seconds())
                break
        else:
            never.append(agent_id)
    return detected, never


def _metric_set(scope: str, rows: list[TransactionRecord]) -> MetricSet:
    fraud = [r for r in rows if r.is_fraud]
    legit = [r for r in rows if not r.is_fraud]
    fraud_blocked = sum(1 for r in fraud if is_blocked(r))
    legit_blocked = sum(1 for r in legit if is_blocked(r))
    fraud_approved = [r for r in fraud if is_approved(r)]
    detected, _ = _time_to_detect(rows)
    return MetricSet(
        scope=scope,
        n_payments=len(rows),
        n_fraud=len(fraud),
        n_legit=len(legit),
        detection_rate=ratio(fraud_blocked, len(fraud)),
        end_to_end_block_rate=ratio(len(fraud) - len(fraud_approved), len(fraud)),
        false_positive_rate=ratio(legit_blocked, len(legit)),
        legit_challenge_rate=ratio(sum(1 for r in legit if r.three_ds_passed is not None), len(legit)),
        precision=ratio(fraud_blocked, fraud_blocked + legit_blocked),
        fraud_approved_count=len(fraud_approved),
        simulated_loss_minor=sum(r.amount_minor or 0 for r in fraud_approved),
        time_to_detect_attempts=mean(a for a, _ in detected.values()) if detected else None,
        time_to_detect_sim_seconds=mean(s for _, s in detected.values()) if detected else None,
        live_settlements=sum(1 for r in rows if r.settlement_live),
    )


def compute_metrics(
    records: list[TransactionRecord], agents: list[AgentInfo]
) -> tuple[MetricSet, list[MetricSet]]:
    """Overall metrics and one MetricSet per scenario_label (sorted by label)."""
    del agents  # labels come from the rows (ground truth with label_override)
    rows = metric_rows(records)
    overall = _metric_set("overall", rows)
    by_label: dict[str, list[TransactionRecord]] = defaultdict(list)
    for r in rows:
        by_label[r.scenario_label].append(r)
    per_scenario = [_metric_set(label, by_label[label]) for label in sorted(by_label)]
    return overall, per_scenario


def undetected_fraud_agents(records: list[TransactionRecord], agents: list[AgentInfo]) -> list[str]:
    """Fraud agents with payment attempts that the engine never blocked (time-to-detect = infinity)."""
    del agents
    _, never = _time_to_detect(metric_rows(records))
    return never
