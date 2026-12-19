from time import perf_counter
from uuid import uuid4

from agents import MODEL_ENDPOINT, MODEL_NAME, supervisor


def main():

    config = {"configurable": {"thread_id": str(uuid4())}, "recursion_limit": 12}

    print("Sirket Finansal & Faaliyet Raporu Asistani")
    print("(cikis icin 'exit' yaz)")

    while True:
        question = input("\nUser: ").strip()

        if question.lower() == "exit":
            break

        if not question:
            continue

        started = perf_counter()
        used_agents = []

        try:
            for event in supervisor.stream(
                {"messages": [("user", question)]},
                config=config,
                stream_mode="updates",
            ):
                for _node, update in event.items():
                    for message in update.get("messages", []):
                        for call in getattr(message, "tool_calls", []):
                            print(f"\nDELEGATION: {call['name']}")

                            if call["name"].startswith("ask_"):
                                used_agents.append(call["name"])

                        if message.type == "tool":
                            print(f"COMPLETED: {message.name}")
                        elif message.type == "ai" and not message.tool_calls:
                            print(f"\nAssistant: {message.content}")

        except Exception as error:
            message = str(error)

            if "Connection refused" in message or "ConnectError" in message:
                print(
                    f"ERROR: LLM sunucusuna baglanilamadi ({MODEL_ENDPOINT}, "
                    f"model: {MODEL_NAME}). Sunucuyu baslatip modelin yuklu "
                    "oldugundan emin olun."
                )
                print(f"Teknik detay: {message}")
            else:
                print(f"ERROR: {message}")

        else:
            source = ", ".join(dict.fromkeys(used_agents)) or "supervisor"
            print(f"SOURCE: {source}")
            print(f"Latency: {perf_counter() - started:.2f} seconds")


if __name__ == "__main__":
    main()


"""ORNEK SORULAR

Finansal (Excel):
  Aselsan'in 2025 cirosu ve net kari ne kadar?
  Turk Hava Yollari ile Aselsan'i net kar marji acisindan karsilastir.
  Dyo Boya'nin borcu fazla mi, kaldirac kac?
  Koc Holding hangi sehirde ve hangi endekslerde?

Faaliyet raporu (PDF):
  Koc Holding'in temettu politikasi nedir?
  Yonetim kurulu kimlerden olusuyor?
  2026 stratejik hedefleri neler?

Coklu uzman:
  Aselsan'in 2025 net kari nedir ve Koc Holding'in temettu politikasi ne?
"""
