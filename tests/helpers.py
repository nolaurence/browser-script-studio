import os

os.environ["ANONYMIZED_TELEMETRY"] = "false"

from browser_use import BrowserConfig


def headless_config(**kwargs):
    # Keep test Chromium isolated from any browser listening on the studio port.
    return BrowserConfig(**{**kwargs, "headless": True, "chrome_remote_debugging_port": 0})
