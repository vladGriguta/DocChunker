from __future__ import annotations

import json


def write_json(file_path: str, data: dict | list[dict]) -> None:
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
