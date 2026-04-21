import argparse
import json
from pathlib import Path

import requests


def recall_at_k(hit_list: list[int]) -> float:
    if not hit_list:
        return 0.0
    return sum(hit_list) / len(hit_list)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8090/chat/ask")
    parser.add_argument("--testset", required=True, help="jsonl: question, session_id, gold_keywords")
    parser.add_argument("--top_k", type=int, default=4)
    parser.add_argument("--score_threshold", type=float, default=0.35)
    args = parser.parse_args()

    hits: list[int] = []
    total = 0

    for line in Path(args.testset).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        question = item["question"]
        session_id = item.get("session_id", "eval-session")
        gold_keywords = item.get("gold_keywords", [])

        resp = requests.post(
            args.api,
            json={
                "session_id": session_id,
                "query": question,
                "top_k": args.top_k,
                "score_threshold": args.score_threshold,
                "return_context_only": True,
            },
            timeout=120,
        )
        resp.raise_for_status()
        data = resp.json()
        joined = "\n".join(x.get("content", "") for x in data.get("retrieved_chunks", []))
        is_hit = int(any(k.lower() in joined.lower() for k in gold_keywords))
        hits.append(is_hit)
        total += 1

    score = recall_at_k(hits)
    report = {
        "samples": total,
        "recall_at_k": round(score, 4),
        "hits": sum(hits),
        "misses": total - sum(hits),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
