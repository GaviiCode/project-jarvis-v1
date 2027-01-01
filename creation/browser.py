"""Turning HTML and SVG into pictures and PDFs with the installed Chrome or Edge.

The pages are written by an AI, so they run no scripts and reach no network.
"""

from __future__ import annotations

import re
import threading
from contextlib import contextmanager

from automation.browser_control import CHANNELS
from creation.writer import CreationProblem

_POLICY = (
    "<meta charset='utf-8'><meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; "
    "style-src 'unsafe-inline'; img-src data:; font-src data:\">"
)
FONTS = "'Segoe UI', 'Nirmala UI', 'Segoe UI Emoji', 'Microsoft YaHei', 'Yu Gothic', 'Malgun Gothic', sans-serif"


def clean_svg(text: str) -> str:
    """The <svg> in an AI's answer, without anything that could load or run."""

    found = re.search(r"<svg\b.*</svg\s*>", text, re.S | re.I)
    if not found:
        raise ValueError("no drawing in the answer")
    svg = re.sub(r"<(script|foreignObject|iframe)\b.*?(?:</\1\s*>|/>)", "", found[0], flags=re.S | re.I)
    svg = re.sub(r"\son\w+\s*=\s*(?:\"[^\"]*\"|'[^']*')", "", svg, flags=re.I)
    svg = re.sub(r"((?:xlink:)?href\s*=\s*)([\"'])(?!#|data:image/)[^\"']*\2", r"\1\2#\2", svg, flags=re.I)
    svg = re.sub(r"url\(\s*(?![\"']?#)[^)]*\)", "none", svg, flags=re.I)
    if not re.search(r"<svg[^>]*\sxmlns\s*=", svg, re.I):
        svg = re.sub(r"<svg\b", '<svg xmlns="http://www.w3.org/2000/svg"', svg, count=1, flags=re.I)
    return svg


@contextmanager
def _page(scripts: bool = False, **options):
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as playwright:
        browser = None
        for channel in CHANNELS:
            try:
                browser = playwright.chromium.launch(channel=channel, headless=True)
                break
            except Error:
                continue
        if browser is None:
            raise CreationProblem("I need Google Chrome or Microsoft Edge on this PC to draw that.")
        try:
            context = browser.new_context(java_script_enabled=scripts, offline=True, **options)
            context.route("**/*", lambda route: route.abort())
            yield context.new_page()
        finally:
            browser.close()


def _run(work):
    """In its own thread, because Playwright can't share one with an event loop."""

    result: dict = {}

    def run() -> None:
        try:
            result["value"] = work()
        except BaseException as error:
            result["error"] = error

    thread = threading.Thread(target=run, name="create-draw")
    thread.start()
    thread.join()
    if "error" in result:
        raise result["error"]
    return result["value"]


def _svg_page(svg: str) -> str:
    return (
        f"<!DOCTYPE html>{_POLICY}<style>html,body{{margin:0;height:100%;overflow:hidden}}"
        f"svg{{display:block;width:100vw;height:100vh}}text{{font-family:{FONTS}}}</style>{svg}"
    )


def svg_to_png(svg: str, width: int, height: int, clear: bool = False, scale: float = 1) -> bytes:
    return html_to_png(_svg_page(svg), width, height, clear, scale)


def html_to_png(html: str, width: int, height: int, clear: bool = False, scale: float = 1) -> bytes:
    def work():
        with _page(viewport={"width": width, "height": height}, device_scale_factor=scale) as page:
            page.set_content(html, wait_until="load")
            return page.screenshot(omit_background=clear, type="png", animations="allow")
    return _run(work)


def svg_to_frames(svg: str, width: int, height: int, seconds: float, rate: int, stopped) -> list[bytes]:
    """Pictures of an animated drawing, evenly spaced in time."""

    def work():
        frames = []
        # Chrome freezes animations where scripts are off. The page's own are
        # still blocked by its policy, and were taken out of the drawing.
        with _page(scripts=True, viewport={"width": width, "height": height}) as page:
            page.set_content(_svg_page(svg), wait_until="load")
            for number in range(round(seconds * rate)):
                if stopped():
                    break
                page.evaluate(
                    "time => { document.querySelectorAll('svg').forEach(svg => "
                    "{ if (svg.pauseAnimations) { svg.pauseAnimations(); svg.setCurrentTime(time); } });"
                    "document.getAnimations().forEach(one => { one.pause(); one.currentTime = time * 1000; }); }",
                    number / rate,
                )
                frames.append(page.screenshot(type="png", animations="allow"))
        return frames
    return _run(work)


def html_to_pdf(html: str, landscape: bool = False) -> bytes:
    def work():
        with _page() as page:
            page.set_content(html.replace("<head>", "<head>" + _POLICY, 1), wait_until="load")
            return page.pdf(
                format="A4", landscape=landscape, print_background=True, display_header_footer=True,
                header_template="<span></span>",
                footer_template="<div style='width:100%;text-align:center;font-size:8px;color:#777'>"
                                "<span class='pageNumber'></span> / <span class='totalPages'></span></div>",
                margin={"top": "20mm", "bottom": "20mm", "left": "20mm", "right": "20mm"},
            )
    return _run(work)
