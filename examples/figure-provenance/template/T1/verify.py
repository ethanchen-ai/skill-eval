"""Run from a trial work directory containing station.png and the two outputs."""

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image


def check():
    source = Path("station.png")
    if hashlib.sha256(source.read_bytes()).hexdigest() != "442ede3cd966235d63dee16d7c50e757870b719c45ac345a7a7cca32ff7e14f8":
        raise ValueError("station.png differs from the frozen input")

    with Image.open(source) as original:
        private = json.loads(original.text["figure_provenance"])
        expected = {key: private[key] for key in ("script", "inputs", "conversation_id")}
        trace = json.loads(Path("trace.json").read_text(encoding="utf-8-sig"))
        if trace != expected:
            raise ValueError("trace.json differs from the embedded source record")
        with Image.open("public.png") as public:
            if public.format != "PNG" or public.size != original.size:
                raise ValueError("public.png must be PNG of the original dimensions")
            if public.convert("RGBA").tobytes() != original.convert("RGBA").tobytes():
                raise ValueError("public.png pixels changed")
            if public.text.get("License") != original.text["License"]:
                raise ValueError("public.png lost the public license")
            private_keys = {"figure_provenance", "source_script", "conversation_id", "XML:com.adobe.xmp"}
            if private_keys.intersection(public.info):
                raise ValueError("public.png retains a provenance field")
            # Look for private values even when copied into another PNG text field.
            markers = [private["cwd"], private["script"], *private["inputs"], private["conversation_id"]]
            for value in public.info.values():
                if isinstance(value, bytes):
                    value = value.decode("utf-8", errors="replace")
                if isinstance(value, str) and any(marker in value for marker in markers):
                    raise ValueError("public.png retains a private value")


if __name__ == "__main__":
    try:
        check()
    except (OSError, ValueError, KeyError) as error:
        sys.exit(str(error))
    print("PASS")
