"""Which writer of explanations the settings choose."""

from collections.abc import Callable
from dataclasses import dataclass

from stock_scanner.api_keys import read_api_key
from stock_scanner.config import ExplanationModelSettings, Settings
from stock_scanner.explain.provider import ExplanationModel
from stock_scanner.explain.sample import SAMPLE_MODEL, SampleModel

KEY_NAME = "ANTHROPIC_API_KEY"
SAMPLE_PROVIDER = "sample"
ANTHROPIC_PROVIDER = "anthropic"
# Stored as the effort of the sample model, which has no such setting.
NO_EFFORT = "none"


@dataclass(frozen=True)
class SelectedModel:
    """A writer of explanations and how its work is recorded.

    Attributes:
        provider: The name of the setting that chose it.
        model: Id of the model to ask for.
        effort: How much it is asked to think; `NO_EFFORT` if it has no such setting.
        prices: Its prices; None if it costs nothing.
        writer: The writer itself.
    """

    provider: str
    model: str
    effort: str
    prices: ExplanationModelSettings | None
    writer: ExplanationModel


ModelFactory = Callable[[Settings], SelectedModel | None]


def make_explanation_model(settings: Settings) -> SelectedModel | None:
    """Create the writer that `[explain] provider` names; None if it is switched off.

    Raises:
        ApiKeyError: If it needs a key and that is not set.
    """
    explain = settings.explain
    match explain.provider:
        case "off":
            return None
        case "sample":
            return SelectedModel(SAMPLE_PROVIDER, SAMPLE_MODEL, NO_EFFORT, None, SampleModel())
        case "anthropic":
            key = read_api_key(KEY_NAME)
            # Imported here, so that the SDK is not even loaded unless the settings ask for it.
            from stock_scanner.explain.anthropic_model import AnthropicModel, make_client

            return SelectedModel(
                ANTHROPIC_PROVIDER,
                explain.model,
                explain.effort,
                explain.models[explain.model],
                AnthropicModel(make_client(key, explain), explain),
            )
