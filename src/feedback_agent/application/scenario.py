"""The noisy product-feedback call the $0 demo plays.

Agent lines are injected into the scripted pipeline. Caller and bystander
spans are walked by the demo use case and sent through the isolator.
"""

from pydantic import BaseModel, ConfigDict

from feedback_agent.domain.enums import SpeakerRole
from feedback_agent.domain.models import SpokenSpan


class ScenarioBeat(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    role: SpeakerRole
    spans: tuple[SpokenSpan, ...] = ()
    agent_holding_floor: bool = False


AGENT_REPLIES: tuple[str, ...] = (
    "Hi, this is the product feedback line. How has the mobile banking app been for you?",
    "The transfer flow sounding smooth is good to hear. "
    "On a scale of one to five, how satisfied are you?",
    "What is the main thing we should fix?",
    "A login screen that freezes after fingerprint is a real problem. "
    "Should we follow up with you?",
    "Thank you. I have what I need, and I will not keep a recording.",
)

SCENARIO: tuple[ScenarioBeat, ...] = (
    ScenarioBeat(role=SpeakerRole.AGENT),
    ScenarioBeat(
        role=SpeakerRole.CALLER,
        spans=(
            SpokenSpan(text="I have used the mobile banking app for three months."),
            SpokenSpan(text="The transfer flow is smooth."),
        ),
    ),
    ScenarioBeat(role=SpeakerRole.AGENT),
    ScenarioBeat(
        role=SpeakerRole.CALLER,
        spans=(SpokenSpan(text="Four.", short=True),),
    ),
    ScenarioBeat(role=SpeakerRole.AGENT),
    ScenarioBeat(
        role=SpeakerRole.BYSTANDER,
        agent_holding_floor=True,
        spans=(SpokenSpan(text="Pass the salt", background=True),),
    ),
    ScenarioBeat(
        role=SpeakerRole.CALLER,
        spans=(
            SpokenSpan(text="The login screen freezes after fingerprint."),
            SpokenSpan(text="I have to force quit the app."),
            SpokenSpan(text="Order 4821 is ready", background=True),
        ),
    ),
    ScenarioBeat(role=SpeakerRole.AGENT),
    ScenarioBeat(
        role=SpeakerRole.CALLER,
        spans=(
            SpokenSpan(text="Please follow up by email."),
            SpokenSpan(text="I would give it a four."),
        ),
    ),
    ScenarioBeat(role=SpeakerRole.AGENT),
)
