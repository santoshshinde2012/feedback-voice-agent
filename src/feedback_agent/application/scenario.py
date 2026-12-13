"""The three $0 demo calls. Each script is independent of the audio route.

Agent lines are passed into the scripted pipeline. Caller and bystander
spans are walked by the demo use case and sent through the isolator.
"""

from pydantic import BaseModel, ConfigDict

from feedback_agent.domain.enums import DemoScenarioId, SpeakerRole
from feedback_agent.domain.models import SpokenSpan


class ScenarioBeat(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    role: SpeakerRole
    spans: tuple[SpokenSpan, ...] = ()
    agent_line: str = ""
    agent_holding_floor: bool = False


class DemoScenario(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    scenario_id: DemoScenarioId
    beats: tuple[ScenarioBeat, ...]


def _agent(line: str) -> ScenarioBeat:
    return ScenarioBeat(role=SpeakerRole.AGENT, agent_line=line)


def _caller(*spans: SpokenSpan) -> ScenarioBeat:
    return ScenarioBeat(role=SpeakerRole.CALLER, spans=spans)


def _bystander(*spans: SpokenSpan, holding: bool = False) -> ScenarioBeat:
    return ScenarioBeat(
        role=SpeakerRole.BYSTANDER,
        spans=spans,
        agent_holding_floor=holding,
    )


_NOISY_CAFE = DemoScenario(
    scenario_id=DemoScenarioId.NOISY_CAFE,
    beats=(
        _agent(
            "Hi, this is the product feedback line. How has the mobile banking app been for you?"
        ),
        _caller(
            SpokenSpan(text="I am calling from a loud café about the mobile banking app."),
            SpokenSpan(text="The transfer flow is smooth."),
        ),
        _agent(
            "The transfer flow sounding smooth is good to hear. "
            "On a scale of one to five, how satisfied are you?"
        ),
        _caller(SpokenSpan(text="Four.", short=True)),
        _agent("What is the main thing we should fix?"),
        _bystander(SpokenSpan(text="Pass the salt", background=True), holding=True),
        _caller(
            SpokenSpan(text="The login screen freezes after fingerprint."),
            SpokenSpan(text="I have to force quit the app."),
            SpokenSpan(text="Order 4821 is ready", background=True),
        ),
        _agent(
            "A login screen that freezes after fingerprint is a real problem. "
            "Should we follow up with you?"
        ),
        _caller(
            SpokenSpan(text="Please follow up by email."),
            SpokenSpan(text="I would give it a four."),
            SpokenSpan(text="I have used the app for three months."),
        ),
        _agent("Thank you. I have what I need, and I will not keep a recording."),
    ),
)

_OPEN_OFFICE = DemoScenario(
    scenario_id=DemoScenarioId.OPEN_OFFICE,
    beats=(
        _agent("Hi, this is product feedback. How are the workspace analytics going?"),
        _caller(
            SpokenSpan(text="The analytics dashboards are great."),
            SpokenSpan(text="Sharing a workspace view is easy."),
        ),
        _agent("Good to hear. On a scale of one to five, how satisfied are you?"),
        _caller(SpokenSpan(text="Four.", short=True)),
        _agent("What should we build next?"),
        _bystander(
            SpokenSpan(text="Ping me when the standup ends", background=True),
            holding=True,
        ),
        _caller(
            SpokenSpan(text="Please add a workspace export for analytics."),
            SpokenSpan(text="Teams could share the view without a screenshot."),
        ),
        _agent("A workspace export is a clear request. May we follow up?"),
        _caller(
            SpokenSpan(text="Please follow up by email."),
            SpokenSpan(text="I would give it a four."),
        ),
        _agent("Thank you. I have the request, and I will not keep a recording."),
    ),
)

_QUIET_CHECKOUT = DemoScenario(
    scenario_id=DemoScenarioId.QUIET_CHECKOUT,
    beats=(
        _agent("Hi, this is product feedback. How was checkout today?"),
        _caller(
            SpokenSpan(text="Checkout was fast."),
            SpokenSpan(text="The purchase flow is great."),
        ),
        _agent("Fast checkout is good to hear. On a scale of one to five, how satisfied are you?"),
        _caller(SpokenSpan(text="Five.")),
        _agent("Anything we should change?"),
        _caller(SpokenSpan(text="Nothing else to add.")),
        _agent("Wonderful. I have what I need, and I will not keep a recording."),
    ),
)

_BY_ID: dict[DemoScenarioId, DemoScenario] = {
    script.scenario_id: script for script in (_NOISY_CAFE, _OPEN_OFFICE, _QUIET_CHECKOUT)
}


def scenario_for(scenario_id: DemoScenarioId) -> DemoScenario:
    script = _BY_ID.get(scenario_id)
    if script is None:
        raise ValueError(f"unknown scenario {scenario_id}")
    return script


def _agent_lines(script: DemoScenario) -> tuple[str, ...]:
    return tuple(beat.agent_line for beat in script.beats if beat.role is SpeakerRole.AGENT)


# The noisy-café lines stay the default scripted replies for pipeline contract tests.
AGENT_REPLIES: tuple[str, ...] = _agent_lines(_NOISY_CAFE)
SCENARIO: tuple[ScenarioBeat, ...] = _NOISY_CAFE.beats
