"""Pictures of the planned load, drawn by the browser for the PDF guide and email.

Shed shapes are worked out only in the browser (docs/shed-geometry.md), so the server
cannot draw them. The page fetches ``load_drawing``, draws it with the Designer's
models and posts the pictures back with the plan's key. A picture is used only while
that key still matches the saved plan. Without one, the schematic drawing is used.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from io import BytesIO

from delivery.services.clamp_decisions import POLICY
from delivery.services.load_models import load_models
from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from PIL import Image, UnidentifiedImageError

PREFIX = "data:image/jpeg;base64,"
MAX_BYTES = 1_200_000  # each; Django's limit for a whole form is 2.5 MB
MAX_SIDE = 2400
SALT = "delivery.load-picture"


class StalePlan(Exception):
    """The load changed after the browser drew it."""


class BadPicture(Exception):
    """Not a picture this server will put in a PDF or email."""


def picture_frame(visualization):
    """What the side and top pictures must show, in feet. Both cover the same length."""
    top, lower = visualization["decks"]
    boxes = [(deck, box) for deck in (top, lower) for box in deck["boxes"]]
    highest = max(
        [deck["height_inches"] / 12 for deck in (top, lower)]
        + [
            (box.get("ground_height_inches") or deck["height_inches"] + 43.2) / 12
            for deck, box in boxes
        ]
    )
    farthest = max(
        top["length"] + lower["length"], top["used"], top["length"] + lower["used"]
    )
    widest = max([8.5] + [float(box.get("width") or 8) for _, box in boxes])
    return {
        "x_from": -4,
        "x_to": farthest + 3,
        "height": highest + 3,
        "half_width": widest / 2 + 2,  # room for door sizes outside the walls
    }


def load_drawing(load, visualization=None):
    """Everything the browser needs to draw the saved plan, and the plan's key."""
    if visualization is None:
        from delivery.views import _build_review_plan

        *_, visualization = _build_review_plan(load)
    drawing = {
        **load_models(load),
        "plan": visualization,
        "clamp_policy": POLICY,
        "frame": picture_frame(visualization),
        "title": f"Load {load.year}-{load.load_number}",
    }
    content = json.dumps(drawing, cls=DjangoJSONEncoder, sort_keys=True)
    return {**drawing, "key": hashlib.sha256(content.encode()).hexdigest()}


def read_picture(value) -> bytes:
    """Check a posted picture and save it again, which drops anything but pixels."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        raise BadPicture
    try:
        raw = base64.b64decode(value[len(PREFIX) :], validate=True)
    except (binascii.Error, ValueError) as error:
        raise BadPicture from error
    if not 0 < len(raw) <= MAX_BYTES:
        raise BadPicture
    try:
        picture = Image.open(BytesIO(raw), formats=("JPEG",))
        if not (0 < picture.width <= MAX_SIDE and 0 < picture.height <= MAX_SIDE):
            raise BadPicture
        output = BytesIO()
        picture.convert("RGB").save(output, format="JPEG", quality=90)
    except (OSError, UnidentifiedImageError, ValueError, SyntaxError) as error:
        raise BadPicture from error
    return output.getvalue()


def accept_pictures(load, posted, names, *, key):
    """Pictures posted with ``key``, if the plan has not changed since."""
    if posted.get("key") != key:
        raise StalePlan
    return {name: read_picture(posted.get(name)) for name in names}


def sign_picture(load, key, picture) -> str:
    """Tie an approved preview picture to this load and plan until it is sent."""
    digest = hashlib.sha256(picture).hexdigest()
    return signing.dumps([load.pk, key, digest], salt=SALT)


def signed_picture(load, key, encoded, signature):
    """The picture shown in the preview, or raise if it or the plan changed."""
    try:
        picture = base64.b64decode(encoded, validate=True)
        signed_load, signed_key, digest = signing.loads(signature, salt=SALT)
    except (signing.BadSignature, binascii.Error, TypeError, ValueError) as error:
        raise BadPicture from error
    if signed_load != load.pk or digest != hashlib.sha256(picture).hexdigest():
        raise BadPicture
    if signed_key != key:
        raise StalePlan
    return picture
