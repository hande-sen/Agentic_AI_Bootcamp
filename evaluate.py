""" Automated evaluation: routing + answer + reasoning + latency.

Her test bagimsiz thread_id ile calisir.
"""

from time import perf_counter
from uuid import uuid4

from agents import supervisor


TESTS = [
    {
        "question": "ASELSAN hangi sehirde ve hangi endekslerde islem goruyor?",
        "agents": ["ask_financial_agent"],
        "expected": ["Ankara"],
    },
    {
        "question": "AKCNSA'nin 2025 net kari ne kadar?",
        "agents": ["ask_financial_agent"],
        "expected": ["726"],
    },
    {
        "question": "THYAO ile ASELS'i net kar marji acisindan karsilastir.",
        "agents": ["ask_financial_agent"],
        "expected": ["marj"],
    },
    {
        "question": "DYOBY'nin borcu fazla mi, kaldirac orani kac?",
        "agents": ["ask_financial_agent"],
        "expected": ["kaldıraç"],
    },
    {
        "question": "KCHOL'un temettu politikasi nedir?",
        "agents": ["ask_document_agent"],
        "expected": ["temettü"],
    },
    {
        "question": "KCHOL faaliyet raporunda 2026 stratejik hedefleri neler?",
        "agents": ["ask_document_agent"],
        "expected": ["strateji"],
    },
    {
        "question": "ASELS'in 2025 net kari nedir ve KCHOL'un temettu politikasi ne?",
        "agents": ["ask_financial_agent", "ask_document_agent"],
        "expected": ["temettü"],
    },
]


def evaluate(test):

    started = perf_counter()

    result = supervisor.invoke(
        {"messages": [("user", test["question"])]},
        config={"configurable": {"thread_id": str(uuid4())}, "recursion_limit": 12},
    )

    called = [
        call["name"]
        for message in result["messages"]
        for call in getattr(message, "tool_calls", [])
    ]

    answer = str(result["messages"][-1].content)

    # Turkce karakterler modele gore farkli yazilabilir: "kaldıraç" / "kaldirac"
    def fold(text):
        return (
            text.casefold()
            .replace("ı", "i").replace("ş", "s").replace("ğ", "g")
            .replace("ü", "u").replace("ö", "o").replace("ç", "c")
        )

    haystack = fold(answer)

    return {
        "routing": set(called) == set(test["agents"]),
        "answer": all(fold(word) in haystack for word in test["expected"]),
        "reasoning": " thinking" not in answer and "</think>" not in answer,
        "delegations": len(called),
        "called": sorted(set(called)),
        "latency": round(perf_counter() - started, 2),
    }


def main():

    results = []

    for test in TESTS:
        print(f"\nQUESTION: {test['question']}")

        try:
            result = evaluate(test)
        except Exception as error:
            print(f"ERROR: {error}")
            result = {
                "routing": False,
                "answer": False,
                "reasoning": False,
                "delegations": 0,
                "called": [],
                "latency": None,
            }

        result["passed"] = result["routing"] and result["answer"] and result["reasoning"]
        results.append(result)
        print(result)

    print("\n===== EVALUATION REPORT =====")

    for metric in ["routing", "answer", "reasoning", "passed"]:
        score = sum(result[metric] for result in results) / len(results) * 100
        print(f"{metric.upper()}: {score:.2f}%")

    latencies = [r["latency"] for r in results if r["latency"] is not None]

    if latencies:
        print(f"AVERAGE LATENCY: {sum(latencies) / len(latencies):.2f}s")

    print(f"TOTAL DELEGATIONS: {sum(r['delegations'] for r in results)}")


if __name__ == "__main__":
    main()
