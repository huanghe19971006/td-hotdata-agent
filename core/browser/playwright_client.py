from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from playwright.sync_api import Browser, BrowserContext, Error as PlaywrightError
from playwright.sync_api import Page, TimeoutError as PlaywrightTimeoutError, sync_playwright


T = TypeVar("T")

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
)

DEFAULT_LAUNCH_ARGS = (
    "--disable-gpu",
    "--disable-dev-shm-usage",
    "--no-first-run",
    "--no-default-browser-check",
    "--no-sandbox",
)


def run_with_playwright_page(
    *,
    url: str,
    timeout_seconds: int,
    action: Callable[[Page], T],
    wait_until: str = "domcontentloaded",
    locale: str = "en-US",
    user_agent: str = DEFAULT_USER_AGENT,
    browser_channel: str | None = None,
    launch_args: tuple[str, ...] = DEFAULT_LAUNCH_ARGS,
    timeout_error_prefix: str,
    runtime_error_prefix: str,
) -> T:
    timeout_ms = max(25, timeout_seconds) * 1000
    try:
        with sync_playwright() as playwright:
            launch_options: dict[str, Any] = {
                "headless": True,
                "args": list(launch_args),
            }
            if browser_channel:
                launch_options["channel"] = browser_channel
            browser: Browser = playwright.chromium.launch(**launch_options)
            try:
                context: BrowserContext = browser.new_context(
                    locale=locale,
                    user_agent=user_agent,
                )
                try:
                    page = context.new_page()
                    page.goto(url, wait_until=wait_until, timeout=timeout_ms)
                    return action(page)
                finally:
                    context.close()
            finally:
                browser.close()
    except PlaywrightTimeoutError as exc:
        raise RuntimeError(f"{timeout_error_prefix} after {timeout_seconds}s.") from exc
    except PlaywrightError as exc:
        detail = " ".join(str(exc).split())[:300]
        raise RuntimeError(f"{runtime_error_prefix}. {detail}") from exc
