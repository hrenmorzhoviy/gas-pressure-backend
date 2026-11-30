import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import app


def mark_binary_uploads(value):
    # FastAPI uses OpenAPI 3.1's contentMediaType. The Axios generator uses format.
    if isinstance(value, dict):
        if value.get("type") == "string" and value.get("contentMediaType") == "application/octet-stream":
            value["format"] = "binary"
        for child in value.values():
            mark_binary_uploads(child)
    elif isinstance(value, list):
        for child in value:
            mark_binary_uploads(child)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scripts/export_gas_openapi.py <output.json>")
    schema = app.openapi()
    schema["paths"] = {path: spec for path, spec in schema["paths"].items() if path.startswith("/api/gases")}
    mark_binary_uploads(schema)
    Path(sys.argv[1]).write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
