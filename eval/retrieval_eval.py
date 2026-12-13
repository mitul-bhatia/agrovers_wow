#!/usr/bin/env python3
"""Measure retrieval quality of the Agrovers RAG engine.

Each line in eval/questions.jsonl is a farmer question with the knowledge base
module that should answer it. The engine retrieves the top 3 chunks and the
question counts as a hit when any of them comes from an expected module.

Run from the backend directory:

    python ../eval/retrieval_eval.py
    python ../eval/retrieval_eval.py --k 5 --json

This is a document-level hit rate: it measures whether the right knowledge base
module is retrieved, not whether every sentence in the answer is correct.
"""

import argparse
import json
import os
import sys
from collections import defaultdict

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.join(os.path.dirname(EVAL_DIR), "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

QUESTIONS_PATH = os.path.join(EVAL_DIR, "questions.jsonl")


def load_questions(path):
    questions = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                questions.append(json.loads(line))
    return questions


def evaluate(engine, questions, k):
    rows = []
    for question in questions:
        results = engine.retrieve_with_sources(
            query=question["question"],
            parameter=question["parameter"],
            language=question["language"],
            k=k,
        )
        modules = [result.get("module_name") for result in results]
        expected = set(question["expected_modules"])

        rank = None
        for position, module in enumerate(modules, start=1):
            if module in expected:
                rank = position
                break

        rows.append(
            {
                "id": question["id"],
                "language": question["language"],
                "parameter": question["parameter"],
                "expected": sorted(expected),
                "retrieved": modules,
                "rank": rank,
                "hit_at_1": rank == 1,
                "hit_at_k": rank is not None,
            }
        )
    return rows


def summarize(rows, k):
    total = len(rows)
    hits_1 = sum(1 for row in rows if row["hit_at_1"])
    hits_k = sum(1 for row in rows if row["hit_at_k"])
    reciprocal_rank = sum((1.0 / row["rank"]) for row in rows if row["rank"])

    by_parameter = defaultdict(lambda: {"total": 0, "hit_at_k": 0, "hit_at_1": 0})
    for row in rows:
        bucket = by_parameter[row["parameter"]]
        bucket["total"] += 1
        bucket["hit_at_1"] += int(row["hit_at_1"])
        bucket["hit_at_k"] += int(row["hit_at_k"])

    by_language = defaultdict(lambda: {"total": 0, "hit_at_k": 0})
    for row in rows:
        bucket = by_language[row["language"]]
        bucket["total"] += 1
        bucket["hit_at_k"] += int(row["hit_at_k"])

    return {
        "k": k,
        "questions": total,
        "hit_at_1": hits_1,
        "hit_at_1_rate": round(hits_1 / total, 3) if total else 0.0,
        "hit_at_k": hits_k,
        "hit_at_k_rate": round(hits_k / total, 3) if total else 0.0,
        "mrr": round(reciprocal_rank / total, 3) if total else 0.0,
        "by_parameter": {key: dict(value) for key, value in sorted(by_parameter.items())},
        "by_language": {key: dict(value) for key, value in sorted(by_language.items())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--questions", default=QUESTIONS_PATH, help="labelled question set (JSONL)")
    parser.add_argument("--k", type=int, default=3, help="chunks retrieved per question (default: 3)")
    parser.add_argument("--json", action="store_true", help="print JSON only")
    args = parser.parse_args()

    from app.services.rag_engine import RAGEngine

    engine = RAGEngine()
    if not engine.is_ready():
        print("FAISS index not loaded, cannot evaluate. Run the preprocessing script first.")
        return 2

    questions = load_questions(args.questions)
    rows = evaluate(engine, questions, args.k)
    summary = summarize(rows, args.k)

    if args.json:
        print(json.dumps({"summary": summary, "rows": rows}, indent=2, ensure_ascii=False))
        return 0

    print(f"{'id':<16}{'lang':<6}{'param':<16}{'rank':<6}retrieved")
    for row in rows:
        modules = ", ".join(module or "-" for module in row["retrieved"])
        print(f"{row['id']:<16}{row['language']:<6}{row['parameter']:<16}{str(row['rank'] or '-'):<6}{modules}")

    print()
    print(f"questions:      {summary['questions']}")
    print(f"hit@1:          {summary['hit_at_1']}/{summary['questions']}  ({summary['hit_at_1_rate']:.1%})")
    print(f"hit@{summary['k']}:          {summary['hit_at_k']}/{summary['questions']}  ({summary['hit_at_k_rate']:.1%})")
    print(f"MRR:            {summary['mrr']}")
    print()
    print("by parameter:")
    for parameter, stats in summary["by_parameter"].items():
        print(f"  {parameter:<18}hit@{summary['k']} {stats['hit_at_k']}/{stats['total']}   hit@1 {stats['hit_at_1']}/{stats['total']}")
    print("by language:")
    for language, stats in summary["by_language"].items():
        print(f"  {language:<18}hit@{summary['k']} {stats['hit_at_k']}/{stats['total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
