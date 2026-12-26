"""Stand-ins for the tests of the alerts."""


class FakeNotifier:
    """Keeps the messages instead of showing them; raises instead if told so."""

    def __init__(self) -> None:
        self.shown: list[tuple[str, str]] = []
        self.error: Exception | None = None

    def notify(self, title: str, text: str) -> None:
        if self.error is not None:
            raise self.error
        self.shown.append((title, text))
