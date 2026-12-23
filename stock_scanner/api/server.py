"""Runs the web application on this computer."""

import webbrowser

import uvicorn
from fastapi import FastAPI


class _Server(uvicorn.Server):
    """A server that can open the browser as soon as it accepts requests."""

    def __init__(self, config: uvicorn.Config, *, open_browser: bool) -> None:
        super().__init__(config)
        self._url = f"http://{config.host}:{config.port}"
        self._open_browser = open_browser

    async def startup(self, *arguments: object, **options: object) -> None:
        await super().startup(*arguments, **options)
        print(f"The app runs at {self._url}. Stop it with Ctrl+C.", flush=True)
        if self._open_browser:
            webbrowser.open(self._url)


def serve(app: FastAPI, host: str, port: int, *, open_browser: bool) -> None:
    """Serve the application until it is stopped with Ctrl+C.

    Raises:
        SystemExit: If the port is in use.
    """
    # log_config=None keeps the application's own logging. No access log: the header
    # asks for the status every second while a scan runs.
    config = uvicorn.Config(app, host=host, port=port, log_config=None, access_log=False)
    _Server(config, open_browser=open_browser).run()
