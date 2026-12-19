""" Multi-Agent mimarisinin Yetenek (Capability) Katmani.

Agent'in karar mekanizmasindan bagimsiz, tek isi yapan araclar:

  Sirket kunye bilgisi  -> genelbilgiler.csv
  Finansal tablo        -> <KOD>_finansal.xlsx
  Finansal analiz       -> oran / buyume / risk
  Sirket karsilastirma  -> ortak metrikte siralama
  Faaliyet raporu       -> PDF dokuman RAG

Tool'lar hesaplanmis ve dogrulanmis veri dondurur; yorum LLM'e birakilir.
"""

import json
from functools import lru_cache

from langchain_core.tools import tool

import finance


@lru_cache(maxsize=1)
def get_rag():
    """RAG modulunu ilk ihtiyacta yukler (agir bagimliliklar lazy kalsin)."""

    import rag

    return rag


def _dump(data):
    """Ciktiyi LLM'in okudugu JSON metnine cevirir."""

    return json.dumps(data, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------
# Finansal tablo tool'lari
# --------------------------------------------------------------------------

@tool
def list_companies() -> str:
    """Finansal verisi olan sirketleri listeler (kod, sektor, sehir, donem).

    Hangi sirketlerin verisi oldugu bilinmiyorsa ilk bunu cagir.
    """

    return _dump(finance.list_companies())


@tool
def company_profile(company: str) -> str:
    """Sirketin kunye bilgilerini genelbilgiler.csv'den getirir.

    Sektor, sehir, adres, e-posta, web, bagimsiz denetim kurulusu,
    dahil oldugu endeksler ve islem gordugu pazar.

    company: Kod (ASELS, THYAO) veya ad ("Aselsan", "Koc Holding").
    """

    return _dump(finance.company_profile(company))


@tool
def financial_statements(company: str) -> str:
    """Sirketin ham finansal tablosunu (kalem x donem) TL cinsinden dondurur.

    Belirli bir kalemin belirli donemdeki tutari istenirse bu tool kullanilir.
    """

    return _dump(finance.financial_statements(company))


@tool
def financial_analysis(company: str) -> str:
    """Sirketin finansal tablosundan oran, buyume ve risk cikarimi yapar.

    Net/brut/FAVOK marji, kaldirac, cari oran, ROE, ROA, ciro buyumesi
    ve risk bulgulari. "Nasil gidiyor", "borcu fazla mi", "karliligi nedir"
    gibi degerlendirme sorularinda kullanilir.
    """

    return _dump(finance.financial_analysis(company))


@tool
def compare_companies(metric: str, companies: str = "") -> str:
    """Sirketleri ortak bir metrikte karsilastirir ve buyukten kucuge siralar.

    metric: net_satis, brut_kar, favok, net_kar, toplam_varlik, ozkaynak,
            net_marj, brut_marj, favok_marj, kaldirac, cari_oran, roe, roa,
            ciro_buyume
    companies: Virgulle ayrilmis kod/ad listesi ("ASELS,THYAO"). Bos ise hepsi.

    "Hangisinin kari daha yuksek", "ciroda kim lider" sorularinda kullanilir.
    """

    codes = [name.strip() for name in companies.split(",") if name.strip()] or None

    return _dump(finance.compare_companies(metric, codes))


# --------------------------------------------------------------------------
# Dokuman / faaliyet raporu tool'lari
# --------------------------------------------------------------------------

@tool
def list_documents() -> str:
    """Faaliyet raporu (PDF) olan dokumanlari listeler."""

    return _dump(get_rag().list_documents())


@tool
def annual_report(question: str) -> str:
    """Sirketlerin faaliyet raporlarindan (PDF) ilgili kaynak parcalarini getirir.

    Finansal tabloda olmayan nitel bilgiler icin kullanilir: yonetim kurulu,
    temettu politikasi, strateji, yatirimlar, risk yonetimi, surdurulebilirlik,
    esas sozlesme hukümleri, genel kurul kararlari gibi.

    Donen kaynaklardan cevabi uzman agent sentezler; kaynak disina cikilmaz.

    question: Dogal dilde soru. Ornek: "KCHOL 2026 temettu politikasi nedir?"
    """

    rag = get_rag()

    try:
        evidence = rag.retrieve(question)
    except (FileNotFoundError, ValueError, ImportError) as error:
        return _dump({"hata": f"Dokuman RAG kullanilamadi: {error}"})

    return _dump(
        {
            "kaynaklar": evidence,
            "not": (
                "Yalnizca bu kaynaklari kullan. Bilgi yoksa 'raporlarda bu bilgi "
                "yok' de, tahmin uretme. Cevabinda kaynak dosya adini belirt."
            ),
        }
    )


if __name__ == "__main__":

    print("--- SIRKETLER ---")
    print(list_companies.invoke({}))

    print("\n--- KUNYE ---")
    print(company_profile.invoke({"company": "Aselsan"}))

    print("\n--- ANALIZ ---")
    print(financial_analysis.invoke({"company": "THY"}))

    print("\n--- KARSILASTIRMA ---")
    print(compare_companies.invoke({"metric": "net_marj"}))

    print("\n--- DOKUMANLAR ---")
    print(list_documents.invoke({}))

    print("\n--- FAALIYET RAPORU ---")
    print(annual_report.invoke({"question": "Temettu politikasi hakkinda ne yaziyor?"}))
