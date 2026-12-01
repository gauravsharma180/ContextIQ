"""Retrieval evaluation: hit@k and MRR on a labelled question set, plus the
distance distribution that tells you where to set MAX_DISTANCE.

Usage (from backend/, with the same .env as the API):
    python -m scripts.eval_retrieval scripts/eval_questions.example.json --k 4

Question file format (JSON list):
    [{"question": "...", "filename": "FoodFlow_Architecture.pdf", "page": 4},
     {"question": "something the docs do not cover", "filename": null}]
A null filename marks a question with no support (used to tune the threshold).
"""
import argparse
import json
import statistics
from pathlib import Path

from app.core.config import get_settings
from app.db.session import get_db
from app.services import vector_service
from app.services.container import get_embedder


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("questions", type=Path)
    parser.add_argument("--k", type=int, default=get_settings().default_top_k)
    args = parser.parse_args()

    items = json.loads(args.questions.read_text())
    db = next(get_db())
    embedder = get_embedder()

    hits, reciprocal_ranks, supported_best, unsupported_best = 0, [], [], []
    labelled = 0
    print(f"{'hit':<4} {'rank':<5} {'best_d':<7} question")
    for item in items:
        results = vector_service.search(db, embedder, item["question"], args.k)
        best = results[0].distance if results else float("nan")
        if item.get("filename") is None:
            unsupported_best.append(best)
            print(f"{'-':<4} {'-':<5} {best:<7.3f} {item['question']}  (no support expected)")
            continue
        labelled += 1
        supported_best.append(best)
        rank = next(
            (
                i + 1
                for i, r in enumerate(results)
                if r.filename == item["filename"] and (item.get("page") in (None, r.page_number))
            ),
            None,
        )
        if rank:
            hits += 1
            reciprocal_ranks.append(1 / rank)
        else:
            reciprocal_ranks.append(0.0)
        print(f"{'Y' if rank else 'N':<4} {rank or '-':<5} {best:<7.3f} {item['question']}")

    print()
    if labelled:
        print(f"hit@{args.k}: {hits}/{labelled} = {hits / labelled:.2%}")
        print(f"MRR@{args.k}: {statistics.mean(reciprocal_ranks):.3f}")
    if supported_best:
        print(f"best distance, supported questions:   max {max(supported_best):.3f}  median {statistics.median(supported_best):.3f}")
    if unsupported_best:
        print(f"best distance, unsupported questions: min {min(unsupported_best):.3f}  median {statistics.median(unsupported_best):.3f}")
        if supported_best and max(supported_best) < min(unsupported_best):
            mid = (max(supported_best) + min(unsupported_best)) / 2
            print(f"Ranges separate cleanly: a MAX_DISTANCE around {mid:.2f} keeps all supported questions.")
        elif supported_best:
            print("Ranges overlap: no threshold separates them. Keep the LLM's INSUFFICIENT_EVIDENCE check as "
                  "the second line of defence, or improve retrieval (chunking, model, reranking).")
    print(f"current MAX_DISTANCE = {get_settings().max_distance}")


if __name__ == "__main__":
    main()
