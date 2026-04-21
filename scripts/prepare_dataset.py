import argparse
import json
import re
from pathlib import Path


def normalize_text(s: str) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s


def valid_sample(item: dict) -> bool:
    convs = item.get("conversations")
    if not isinstance(convs, list) or len(convs) < 2:
        return False
    for turn in convs:
        if turn.get("from") not in {"user", "assistant"}:
            return False
        if not normalize_text(turn.get("value", "")):
            return False
    return True


def dedupe(samples: list[dict]) -> list[dict]:
    seen = set()
    output = []
    for s in samples:
        key = json.dumps(s.get("conversations", []), ensure_ascii=False, sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        output.append(s)
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="原始 JSON 文件")
    parser.add_argument("--output", required=True, help="清洗后输出 JSON 文件")
    args = parser.parse_args()

    src = Path(args.input)
    dst = Path(args.output)
    data = json.loads(src.read_text(encoding="utf-8"))

    cleaned = []
    for i, item in enumerate(data):
        if not valid_sample(item):
            continue
        item["id"] = str(item.get("id") or i + 1)
        for turn in item["conversations"]:
            turn["value"] = normalize_text(turn["value"])
        cleaned.append(item)

    cleaned = dedupe(cleaned)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "input_count": len(data),
                "output_count": len(cleaned),
                "removed": len(data) - len(cleaned),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
