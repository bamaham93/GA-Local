from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from delivery.models import (
    LoadRecommendationBatch,
    LoadRecommendationItem,
    LoadRecommendationScoringProfile,
)
from delivery.validators import LoadValidator, get_item_effective_length, item_key
from django.utils import timezone
from inventory.models import Shed, TruckLoad


@dataclass
class CandidateEvaluation:
    shed: Shed
    recommended: bool
    score: int
    suggested_deck: str
    severity: str
    messages: list[str]
    validation_snapshot: list[dict]


def candidate_queryset():
    return Shed.objects.filter(
        status__in=[Shed.Status.TO_ORDER, Shed.Status.ORDERED],
        load__isnull=True,
        contained_in_shed__isnull=True,
    ).exclude(
        po_shipping_link__received_quantity__gt=0
    ).prefetch_related("options", "option_links__option")


def simulate_load_with_shed(load: TruckLoad, shed: Shed, deck: str) -> list:
    validator = LoadValidator()
    return validator.validate_load(
        load,
        extra_items=[shed],
        deck_overrides={**_current_deck_overrides(load), item_key(shed): deck},
    )


def generate_load_recommendations(load: TruckLoad, user=None, include_rejected=None):
    profile = LoadRecommendationScoringProfile.get_default()
    if include_rejected is None:
        include_rejected = profile.show_rejected_candidates

    batch = LoadRecommendationBatch.objects.create(
        load=load,
        scoring_profile=profile,
        scoring_snapshot=profile.scoring_snapshot(),
        generated_by=user if getattr(user, "is_authenticated", False) else None,
    )

    items = []
    for shed in candidate_queryset():
        evaluation = _evaluate_candidate(load, shed, profile)
        if evaluation.recommended or include_rejected or profile.show_rejected_candidates:
            items.append(_build_item(batch, evaluation))
        else:
            items.append(_build_item(batch, evaluation))

    LoadRecommendationItem.objects.bulk_create(items)
    return batch


def _build_item(batch, evaluation: CandidateEvaluation) -> LoadRecommendationItem:
    return LoadRecommendationItem(
        batch=batch,
        shed=evaluation.shed,
        recommended=evaluation.recommended,
        score=evaluation.score,
        suggested_deck=evaluation.suggested_deck,
        severity=evaluation.severity,
        messages=evaluation.messages,
        validation_snapshot=evaluation.validation_snapshot,
    )


def _evaluate_candidate(
    load: TruckLoad, shed: Shed, profile: LoadRecommendationScoringProfile
) -> CandidateEvaluation:
    evaluations = [
        _evaluate_candidate_on_deck(load, shed, "lower", profile),
        _evaluate_candidate_on_deck(load, shed, "top", profile),
    ]
    return max(evaluations, key=lambda result: result.score)


def _evaluate_candidate_on_deck(
    load: TruckLoad, shed: Shed, deck: str, profile: LoadRecommendationScoringProfile
) -> CandidateEvaluation:
    results = simulate_load_with_shed(load, shed, deck)
    snapshot = [
        {
            "code": result.code,
            "message": result.message,
            "severity": result.severity,
            "rule_name": result.rule_name,
        }
        for result in results
    ]
    hard_failures = [result for result in results if result.severity == "hard_fail"]
    warnings = [result for result in results if result.severity == "warning"]
    messages = [result.message for result in results]

    score = _base_score(shed, profile)
    score += _space_score(load, shed, deck, profile)
    score += len(warnings) * profile.warning_penalty
    if hard_failures:
        score += profile.hard_failure_penalty
    if deck == "top" and _requires_top_deck_exception(load, shed):
        score += profile.top_deck_exception_penalty

    if not messages:
        messages = [_positive_reason(load, shed, deck)]
    elif not hard_failures:
        messages.insert(0, f"Recommended with caution for the {deck} deck.")

    severity = "hard_fail" if hard_failures else "warning" if warnings else "success"
    return CandidateEvaluation(
        shed=shed,
        recommended=not hard_failures,
        score=score,
        suggested_deck=deck if not hard_failures else "",
        severity=severity,
        messages=messages,
        validation_snapshot=snapshot,
    )


def _base_score(shed: Shed, profile: LoadRecommendationScoringProfile) -> int:
    score = 0
    if shed.customer_code:
        score += profile.customer_shed_weight
    else:
        score += profile.gaga_to_order_weight

    if shed.order_date:
        score += max((timezone.localdate() - shed.order_date).days, 0) * profile.order_age_weight
    return score


def _space_score(
    load: TruckLoad, shed: Shed, deck: str, profile: LoadRecommendationScoringProfile
) -> int:
    deck_length = _configured_deck_length(deck, load)
    used = _deck_used(load, deck)
    length = get_item_effective_length(shed)
    remaining_after = deck_length - used - length
    score = int(length * profile.space_utilization_weight)
    if remaining_after >= 0:
        score += profile.clean_deck_fit_weight
    if Decimal("0") < remaining_after < Decimal("4"):
        score += profile.awkward_leftover_space_penalty
    return score


def _positive_reason(load: TruckLoad, shed: Shed, deck: str) -> str:
    deck_length = _configured_deck_length(deck, load)
    used = _deck_used(load, deck)
    length = get_item_effective_length(shed)
    remaining = deck_length - used - length
    return (
        f"Recommended: fits remaining {deck} deck space with "
        f"{max(remaining, Decimal('0'))} feet remaining."
    )


def _requires_top_deck_exception(load: TruckLoad, shed: Shed) -> bool:
    return _deck_used(load, "top") + get_item_effective_length(shed) > _configured_deck_length("top", load)


def _configured_deck_length(deck: str, load=None) -> Decimal:
    from delivery.models import LoadRule

    if load and (load.item_configs or {}).get("_trailer"):
        from delivery.services.load_visualization import deck_lengths

        return deck_lengths(load.item_configs)[deck]
    rule = LoadRule.objects.filter(
        enabled=True, rule_type=LoadRule.RuleType.DECK_CAPACITY, config__deck=deck
    ).first()
    if rule:
        return Decimal(str(rule.config.get("usable_length", "10" if deck == "top" else "43")))
    return Decimal("10" if deck == "top" else "43")


def _deck_used(load: TruckLoad, deck: str) -> Decimal:
    used = Decimal("0")
    for shed in load.shed_set.filter(contained_in_shed__isnull=True).prefetch_related("options"):
        if shed.planner_assigned_deck == deck:
            used += get_item_effective_length(shed)
    return used


def _current_deck_overrides(load: TruckLoad) -> dict:
    overrides = {}
    for shed in load.shed_set.filter(contained_in_shed__isnull=True):
        if shed.planner_assigned_deck:
            overrides[item_key(shed)] = shed.planner_assigned_deck
    return overrides
