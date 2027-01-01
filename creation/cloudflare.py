"""Pictures from Cloudflare Workers AI, which has a free amount every day."""

from __future__ import annotations

import base64
import io
import math
import os
import re
from pathlib import Path

import httpx
from dotenv import dotenv_values

from creation.writer import Job

API = "https://api.cloudflare.com/client/v4/accounts"
MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
SECONDS = 120
# Up to this size a picture costs the least. The sides are multiples of 32.
PIXELS = 1024 * 1024
# The largest picture the model takes for editing.
INPUT_SIDE = 512
ENV = Path(__file__).resolve().parents[1] / ".env"

_found_account: dict[str, str] = {}


def keys() -> tuple[str, str]:
    """(account id, token), read each time so that a pasted key works without a restart."""

    saved = dotenv_values(ENV)

    def value(name: str) -> str:
        text = str(saved.get(name) or os.environ.get(name) or "").strip()
        return "" if text.lower().startswith("your_") else text

    return value("CLOUDFLARE_ACCOUNT_ID"), value("CLOUDFLARE_API_TOKEN")


def available(job: Job) -> bool:
    return not job.stays_local and bool(keys()[1])


def _account(client: httpx.Client, account: str, token: str) -> str:
    """The account id, looked up when only the token was given."""

    if not account and token not in _found_account:
        try:
            found = client.get(API).json().get("result") or []
            if len(found) == 1:
                _found_account[token] = str(found[0]["id"])
        except (httpx.HTTPError, ValueError, KeyError, AttributeError):
            pass
    account = account or _found_account.get(token, "")
    return account if re.fullmatch(r"[0-9a-fA-F]{32}", account) else ""


def size(width: int, height: int) -> tuple[int, int]:
    scale = math.sqrt(PIXELS / (width * height))
    return tuple(max(256, int(side * scale) // 32 * 32) for side in (width, height))


def _why(reply: httpx.Response) -> str:
    try:
        errors = reply.json().get("errors") or []
        words = " ".join(f"{one.get('code', '')} {one.get('message', '')}" for one in errors).lower()
    except (ValueError, AttributeError):
        words = ""
    print(f"[CREATE] Cloudflare refused: {reply.status_code} {words[:200]}")
    if reply.status_code == 429 or "3036" in words or "neurons" in words:
        return "Cloudflare's free pictures are used up for today"
    if reply.status_code in (401, 403) or "authentication" in words:
        return "Cloudflare refused the API token. It needs the Workers AI permissions"
    if "nsfw" in words or "flagged" in words or "3030" in words:
        return "Cloudflare's filter refused that picture"
    return "Cloudflare couldn't make the picture just now"


def picture(job: Job, what: str, width: int, height: int, original: bytes | None = None) -> tuple[bytes | None, str]:
    """The picture, or None and the reason. With ``original``, that picture is changed."""

    from PIL import Image

    account, token = keys()
    width, height = size(width, height)
    # Sent as a form even without a picture in it.
    form = {"prompt": (None, what[:2000]), "width": (None, str(width)), "height": (None, str(height))}
    if original:
        image = Image.open(io.BytesIO(original)).convert("RGB")
        image.thumbnail((INPUT_SIDE, INPUT_SIDE))
        small = io.BytesIO()
        image.save(small, "PNG")
        form["input_image_0"] = ("picture.png", small.getvalue(), "image/png")

    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=SECONDS) as client:
        account = _account(client, account, token)
        if not account:
            return None, "Cloudflare needs your account ID. Add CLOUDFLARE_ACCOUNT_ID to the .env file"
        for attempt in (1, 2):
            job.check()
            try:
                reply = client.post(f"{API}/{account}/ai/run/{MODEL}", files=form)
            except httpx.HTTPError as error:
                print(f"[CREATE] Cloudflare failed: {type(error).__name__}")
                continue
            if reply.status_code >= 500 and attempt == 1:
                continue
            if reply.status_code != 200:
                return None, _why(reply)
            try:
                data = base64.b64decode(reply.json()["result"]["image"])
                Image.open(io.BytesIO(data)).verify()
            except Exception as error:
                print(f"[CREATE] Cloudflare sent no usable picture: {type(error).__name__}")
                break
            print("[CREATE] Made by Cloudflare.")
            return data, ""
    return None, "Cloudflare couldn't make the picture just now"
