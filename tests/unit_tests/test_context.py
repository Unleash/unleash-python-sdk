import json
import uuid
from datetime import datetime, timezone

from yggdrasil_engine.engine import UnleashEngine

from UnleashClient._context import _ContextEnricher
from UnleashClient._evaluator import _Evaluator
from UnleashClient.config import UnleashConfig

URL = "http://localhost:4242/api"
APP_NAME = "pytest"


def build_enricher(**kwargs) -> _ContextEnricher:
    return _ContextEnricher(UnleashConfig(URL, APP_NAME, **kwargs))


def test_static_context_is_merged_in():
    enricher = build_enricher(api_key="project:production.hash")

    context = enricher.build({})

    assert context["appName"] == APP_NAME
    assert context["environment"] == "production"


def test_environment_is_default_without_an_api_key():
    context = build_enricher().build({})

    assert context["environment"] == "default"


def test_caller_overrides_the_static_context():
    enricher = build_enricher(api_key="project:production.hash")

    context = enricher.build({"environment": "qa", "appName": "other"})

    assert context["environment"] == "qa"
    assert context["appName"] == "other"


def test_no_context_at_all():
    enricher = build_enricher()

    context = enricher.build(None)

    assert context["appName"] == APP_NAME
    assert "currentTime" in context
    assert context["properties"] == {}


def test_base_context_properties_are_retained_in_root():
    enricher = build_enricher()

    context = enricher.build({"userId": "1234"})

    assert "userId" in context


def test_context_moves_properties_fields_to_properties():
    enricher = build_enricher()

    context = enricher.build({"myContext": "1234"})

    assert "myContext" in context["properties"]


def test_existing_properties_are_retained_when_custom_context_properties_are_in_the_root():
    enricher = build_enricher()

    context = enricher.build(
        {"myContext": "1234", "properties": {"yourContext": "1234"}}
    )

    assert "myContext" in context["properties"]
    assert "yourContext" in context["properties"]


def test_properties_win_over_the_root_on_a_name_clash():
    enricher = build_enricher()

    context = enricher.build(
        {"myContext": "root", "properties": {"myContext": "nested"}}
    )

    assert context["properties"]["myContext"] == "nested"


def test_current_time_is_added_when_missing():
    enricher = build_enricher()

    context = enricher.build({})

    assert datetime.fromisoformat(context["currentTime"]).tzinfo is timezone.utc


def test_a_supplied_current_time_is_kept_and_isoformatted():
    enricher = build_enricher()
    current_time = datetime.fromisoformat("1834-02-20").replace(tzinfo=timezone.utc)

    context = enricher.build({"currentTime": current_time})

    assert context["currentTime"] == current_time.isoformat()


def test_values_are_stringified():
    enricher = build_enricher()
    identifier = uuid.uuid4()

    context = enricher.build({"userId": 99999, "score": 1.5, "traceId": identifier})

    assert context["userId"] == "99999"
    assert context["properties"]["score"] == "1.5"
    assert context["properties"]["traceId"] == str(identifier)


def test_the_supplied_context_is_not_mutated():
    enricher = build_enricher()
    original = {"myContext": "1234"}

    enricher.build(original)

    assert original == {"myContext": "1234"}


def test_none_values_are_omitted_rather_than_stringified():
    enricher = build_enricher()

    context = enricher.build(
        {"userId": None, "custom": None, "properties": {"p": None, "q": "1"}}
    )

    assert "userId" not in context
    assert context["properties"] == {"q": "1"}


def test_falsy_values_that_are_not_none_are_kept():
    enricher = build_enricher()

    context = enricher.build(
        {"userId": 0, "flag": False, "name": "", "properties": {"zero": 0}}
    )

    assert context["userId"] == "0"
    assert context["properties"]["flag"] == "False"
    assert context["properties"]["name"] == ""
    assert context["properties"]["zero"] == "0"


def test_none_properties_are_treated_as_no_properties():
    enricher = build_enricher()

    context = enricher.build({"properties": None, "myContext": "1234"})

    assert context["properties"] == {"myContext": "1234"}


def test_none_properties_alone_yield_empty_properties():
    context = build_enricher().build({"properties": None})

    assert context["properties"] == {}


def test_a_none_in_properties_does_not_hide_the_root_value():
    enricher = build_enricher()

    context = enricher.build({"myContext": "root", "properties": {"myContext": None}})

    assert context["properties"]["myContext"] == "root"


def test_none_does_not_override_the_static_context():
    enricher = build_enricher(api_key="project:production.hash")

    context = enricher.build({"environment": None, "appName": None})

    assert context["environment"] == "production"
    assert context["appName"] == APP_NAME


def test_a_none_current_time_is_replaced_by_the_default():
    context = build_enricher().build({"currentTime": None})

    assert datetime.fromisoformat(context["currentTime"]).tzinfo is timezone.utc


def test_the_supplied_properties_are_not_mutated():
    enricher = build_enricher()
    original = {"myContext": "root", "properties": {"p": None}}

    enricher.build(original)

    assert original == {"myContext": "root", "properties": {"p": None}}


def _toggle(name, strategies):
    return {
        "name": name,
        "type": "release",
        "enabled": True,
        "stale": False,
        "strategies": strategies,
        "variants": [],
    }


FLEXIBLE_ROLLOUT = _toggle(
    "rollout",
    [
        {
            "name": "flexibleRollout",
            "parameters": {
                "rollout": "50",
                "stickiness": "default",
                "groupId": "rollout",
            },
            "constraints": [],
        }
    ],
)

NOT_IN_CONSTRAINT = _toggle(
    "notIn",
    [
        {
            "name": "default",
            "parameters": {},
            "constraints": [
                {
                    "contextName": "userId",
                    "operator": "NOT_IN",
                    "values": ["None"],
                    "inverted": False,
                    "caseInsensitive": False,
                }
            ],
        }
    ],
)


def build_evaluator() -> _Evaluator:
    config = UnleashConfig(URL, APP_NAME)
    engine = UnleashEngine()
    engine.take_state(
        json.dumps({"version": 1, "features": [FLEXIBLE_ROLLOUT, NOT_IN_CONSTRAINT]})
    )
    return _Evaluator(engine=engine, enricher=_ContextEnricher(config), config=config)


def test_a_none_user_id_falls_back_to_session_id_stickiness():
    evaluator = build_evaluator()
    session_ids = [str(n) for n in range(100)]

    with_none = [
        evaluator.is_enabled("rollout", {"userId": None, "sessionId": s})
        for s in session_ids
    ]
    without = [evaluator.is_enabled("rollout", {"sessionId": s}) for s in session_ids]

    assert with_none == without
    assert True in without and False in without


def test_a_none_user_id_is_absent_for_a_not_in_constraint():
    evaluator = build_evaluator()

    assert evaluator.is_enabled("notIn", {"userId": None}) == evaluator.is_enabled(
        "notIn", {}
    )
    assert evaluator.is_enabled("notIn", {"userId": None}) is True
