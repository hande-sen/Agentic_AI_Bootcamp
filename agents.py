""" Decision & Orchestration Katmani

Hangi Islem Yapilmali ?

Uzman Agent'lar:
  financial_agent   -> 5 sirketin Excel finansal tablolari + genelbilgiler.csv
  document_agent    -> Faaliyet raporlari (PDF) uzerinde dokuman RAG
"""

import base64
import os
import re
from pathlib import Path

from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from tools import (
    annual_report,
    company_profile,
    compare_companies,
    financial_analysis,
    financial_statements,
    list_companies,
    list_documents,
)

# Models

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:4B")

ISGPT_BASE_URL = os.getenv(
    "ISGPT_BASE_URL",
    "https://mozaik-ai-gateway.kube.isbank/isgpt/garden/v1",
)
ISGPT_MODEL = os.getenv("ISGPT_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash-1017")


def _isgpt_auth():
    """IsGPT yetkilendirme basligini ortamdan veya opencode ayarindan okur."""

    auth = os.getenv("ISGPT_AUTH")

    if not auth:
        config_path = Path(
            os.getenv(
                "OPENCODE_CONFIG",
                Path.home() / ".config" / "opencode" / "opencode.jsonc",
            )
        )

        try:
            match = re.search(
                r'"Authorization"\s*:\s*"([^"]+)"',
                config_path.read_text(),
            )
        except OSError:
            match = None

        auth = match.group(1) if match else None

    if auth and not auth.lower().startswith(("basic ", "bearer ")):
        auth = "Basic " + base64.b64encode(auth.encode()).decode()

    return auth


def _build_model():
    provider = os.getenv("LLM_PROVIDER", "auto").lower()
    auth = _isgpt_auth() if provider != "ollama" else None

    if auth:
        model = ChatOpenAI(
            model=ISGPT_MODEL,
            base_url=ISGPT_BASE_URL,
            api_key="isgpt",
            default_headers={"Authorization": auth},
            temperature=0,
        )

        return model, ISGPT_BASE_URL, ISGPT_MODEL

    model = ChatOllama(
        model=OLLAMA_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=0,
        reasoning=False,
    )

    return model, OLLAMA_BASE_URL, OLLAMA_MODEL


agent_model, MODEL_ENDPOINT, MODEL_NAME = _build_model()

# Agent Ozellestirme

financial_agent = create_agent(
    model=agent_model,
    tools=[
        list_companies,
        company_profile,
        financial_statements,
        financial_analysis,
        compare_companies,
    ],
    system_prompt=(
        "Sen bir finansal analiz uzmanisin. Elinde 5 sirketin finansal tablolari "
        "ve kunye bilgileri var.\n"
        "\n"
        "ARAC SECIMI:\n"
        "- Sirketlerin kunye bilgisi (sektor, sehir, adres, denetci, endeks, pazar) "
        "istenirse company_profile kullan.\n"
        "- Ham tutar istenirse (ornek '2025 cirosu ne kadar') financial_statements kullan.\n"
        "- Yorum/degerlendirme istenirse (ornek 'borcu fazla mi', 'nasil gidiyor') "
        "financial_analysis kullan.\n"
        "- Sirketler arasi kiyaslama istenirse compare_companies kullan.\n"
        "- Hangi sirketlerin oldugu bilinmiyorsa once list_companies cagir.\n"
        "\n"
        "KURALLAR:\n"
        "- Sayilari asla kendin hesaplama veya uydurma; aracin dondurdugu degeri kullan.\n"
        "- Araclardan gelen 'uyarilar' ve 'ara_donem' alanlarini kullaniciya aktar.\n"
        "- Ara donem (ornek 2026/09) verisini tam yil (ornek 2025/12) ile "
        "dogrudan kiyaslama; bunun ara donem oldugunu belirt.\n"
        "- Veri yoksa 'veri yok' de; tahmin uretme.\n"
        "- FAVOK'un vekil kalemden turetildigi uyarisi varsa bunu belirt.\n"
        "- Turkce, kisa ve dogrudan cevap ver. Yalnizca nihai cevabi yaz."
    ),
)

document_agent = create_agent(
    model=agent_model,
    tools=[list_documents, annual_report],
    system_prompt=(
        "Sen faaliyet raporu uzmanisin. Elinde sirketlerin faaliyet raporlari (PDF) var.\n"
        "\n"
        "ARAC SECIMI:\n"
        "- Hangi raporlarin oldugu bilinmiyorsa once list_documents cagir.\n"
        "- Raporlardaki nitel bilgiler icin annual_report kullan: yonetim kurulu, "
        "temettu politikasi, strateji, hedefler, yatirimlar, risk yonetimi, "
        "surdurulebilirlik, esas sozlesme, genel kurul kararlari.\n"
        "\n"
        "KURALLAR:\n"
        "- Yalnizca annual_report aracinin dondurdugu kaynaklari kullan.\n"
        "- Finansal tablo tutarlari (ciro, kar, borc) sorulursa bunlarin faaliyet "
        "raporunda degil finansal tabloda oldugunu belirt.\n"
        "- Cevabinda hangi kaynagi kullandigini belirt.\n"
        "- Raporlarda yoksa 'raporlarda bu bilgi yok' de; tahmin uretme.\n"
        "- Turkce, kisa ve dogrudan cevap ver. Yalnizca nihai cevabi yaz."
    ),
)

# Agents as Tools


def invoke_agent(agent, question):
    result = agent.invoke(
        {"messages": [("user", question)]},
        config={"recursion_limit": 8},
    )
    return result["messages"][-1].content


@tool
def ask_financial_agent(question: str) -> str:
    """Sirketlerin finansal tablolari ve genel bilgileriyle ilgili sorulari
    uzman agent'a iletir.

    Ornekler: 'ASELS'in 2025 ciro ve net kari nedir?', 'THYAO ile ASELS'i
    net kar marji acisindan karsilastir', 'DYOBY'nin borcu fazla mi',
    'KCHOL hangi sektorde ve hangi endekslerde'.
    """

    return invoke_agent(financial_agent, question)


@tool
def ask_document_agent(question: str) -> str:
    """Sirketlerin faaliyet raporlarindan (PDF) nitel bilgi sorularini
    uzman agent'a iletir.

    Ornekler: 'KCHOL'un temettu politikasi nedir?', 'Yonetim kurulu kimlerden
    olusuyor?', '2026 stratejik hedefleri neler?'.
    """

    return invoke_agent(document_agent, question)


# SUPERVISOR AGENT

supervisor = create_agent(
    model=agent_model,
    tools=[
        ask_financial_agent,
        ask_document_agent,
    ],
    system_prompt=(
        "Sen bir Supervisor Agent'sin. "
        "Kullanici sorularini ilgili uzmanlara yonlendir. "
        "Sirketlerin finansal tablolari, oranlari ve genel bilgileri (kunye) icin "
        "ask_financial_agent kullan. "
        "Faaliyet raporu PDF'lerindeki nitel bilgiler (yonetim kurulu, temettu "
        "politikasi, strateji, hedefler, risk yonetimi, surdurulebilirlik) icin "
        "ask_document_agent kullan. "
        "Sirket adi gecen (ASELS, ASELSAN, THYAO, KOC, AKCANSA, DYO ...) sayisal "
        "sorular finansal/ticari sorulardir; ask_financial_agent'a yonlendir. "
        "Soru hem sayisal hem nitel bilgi gerektiriyorsa iki uzmana da "
        "yonlendir ve cevaplarini birlestir. "
        "Uzmanlara eksiksiz ve acik sorular gonder. "
        "Uzmanlarin cevaplarini kullan. "
        "Bilgi uydurma. Turkce cevapla. "
        "Yalnizca nihai Turkce cevabi ver. "
        "Dusunme surecini yazma. "
        "Tool mesajlari uzmanlarin cevaplaridir, kullanici mesaji degildir."
    ),
    checkpointer=InMemorySaver(),
)

# INDEPENDENT TEST

if __name__ == "__main__":

    print(
        invoke_agent(
            financial_agent,
            "ASELS'in 2025 net kar marji ve kaldiraci nedir?",
        )
    )

    print(
        invoke_agent(
            document_agent,
            "KCHOL'un temettu politikasi nedir?",
        )
    )
