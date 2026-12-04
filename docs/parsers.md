# Capture parsers

Baseline grades an uploaded capture by handing it to a platform parser. AIX is the parser that ships today. Linux, Windows and other platforms can be added without changing the upload API.

## What a parser does

A parser lives under `services/shared/parsers/` and has three things:

- `platform`, a short id such as `aix`
- `detect(filename, payload)`, which returns true when the file belongs to that platform
- `parse(filename, payload, config=None)`, which returns the analysis document the rest of the product already stores

The registry is `services/shared/parsers/registry.py`. Built-in parsers register themselves the first time something asks for the list. An extra parser is added by calling `register`.

```python
from services.shared.parsers import register

class LinuxParser:
    platform = "linux"
    label = "Linux"

    def detect(self, filename, payload):
        text = payload.decode("utf-8", errors="replace")
        return "linux" in text.lower() and not text.startswith("AIX ")

    def parse(self, filename, payload, *, config=None):
        return {"platform": self.platform, "raw_sections": {"collection": payload.decode("utf-8", errors="replace")}}

register(LinuxParser())
```

`GET /api/v1/settings/parsers` lists the registered platforms. Upload keeps using the AIX path until a deployment wires `detect_parser` in front of the grader. The AIX parser itself is the reference implementation.

## AIX behaviour

`services/shared/parsers/aix.py` delegates to the assessment engine.

1. Appendix A markers win. A line `##### [Cnn]` or `##### [Vnn]` starts a command section.
2. If those markers are absent, an aix-snapit capture is read from `####` style dividers (a command line, a banner of `#`, `*` or `-`, then the output).
3. A collector `.tar.gz` that contains diagnostic JSON is recognised as an archive. When the archive also contains command text, that text is graded. A JSON-only archive is left for the JSON analysis path.
4. The raw command text is kept on the analysis so the upload screen can preview the file.

Thresholds, include and exclude, and the original score on an already uploaded analysis are unchanged by a later rulebook edit. A new upload uses the rulebook selected for that asset, then the client's default rulebook, then the platform default.
