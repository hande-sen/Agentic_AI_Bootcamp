# Sirket Finansal & Faaliyet Raporu Asistani
Merhaba,
Agentic AI Bootcamp final projesidir.
Bu uygulama, birden fazla sirketin
finansal tablolarini ve kurumsal bilgilerini analiz eden, kullanicinin dogal
dil sorularini uzman agent'lara yonlendiren ve dogrulanmis sayisal sonuclar
uzerinden Turkce yanit ureten bir **coklu agent (multi-agent)** asistanidir.

Veriler KAP platformundan alınmış ve finansal bilgiler içeren excellerin üzerinde açıklama, 
gereksiz başlıklar gibi veriler silerek veri basitleştirerek kullanmıştır.

Code generation için Softtech şirketi tarafından geliştirilmiş MantisCLI ve OpencodeCLI kullanılmıştır.

## Cozulen Problem

Finansal analistler ve yatirimcilar, sirket bilgilerini farkli kaynaklardan
(Excel finansal tablolar, kunye/CSV dosyalari, faaliyet raporlari) toplamak,
hesaplamak ve yorumlamak zorundadir. Bu surec:

- kaynaklar arasinda manuel gecis gerektirdigi icin zaman alir,
- oran/hesaplama hatalarina aciktir,
- LLM'in sayilari "uydurma" (hallucination) riskini tasir.

Bu proje, soruyu anlayip **dogru uzman agent'a yonlendiren** bir Supervisor
Agent ile bu problemi cozer. Sayisal degerler LLM tarafindan hesaplanmaz;
onceden hazirlanmis, dogrulanmis araclardan (tool) alinir. Boylece hem hizli
hem de tutarli bir analiz deneyimi sunulur.

> Neden basit bir LLM cagrisi yetmiyor? Cunku dogru araci secmek, farkli
> sirketleri ortak bir metrikte karsilastirmak ve ara donem/tam yil gibi
> veri tuzaklarini yonetmek icin **planlama, arac kullanimi (tool calling)
> ve cok adimli akil yurutme** gerekir. Bu proje tam olarak bu ihtiyaca
> yonelik bir agentic mimari kullanir.

## Mimari

```
Kullanici
   |
   v
Supervisor Agent  (yonlendirme / orkestrasyon + hafiza)
   |
   +--> ask_financial_agent  (Finansal Uzman Agent)
   |        |
   |        +--> list_companies
   |        +--> company_profile
   |        +--> financial_statements
   |        +--> financial_analysis
   |        +--> compare_companies
   |
   +--> ask_document_agent   (Dokuman RAG Uzman Agent)
            |
            +--> list_documents
            +--> annual_report   (PDF + embedding + retrieval)
```

- **Supervisor Agent**: Kullanici sorusunu analiz eder, uygun uzman agent'a
  devreder (agents-as-tools deseni) ve nihai Turkce yaniti birlestirir.
  `InMemorySaver` ile gorsel/session hafizasi kullanir.
- **Finansal Uzman Agent**: Excel finansal tablolari ve `genelbilgiler.csv`
  uzerinde calisir. Ham tutar, oran, buyume, risk ve karsilastirma sorularini
  dogru araca yonlendirir.
- **Dokuman RAG Agent**: Faaliyet raporu PDF'lerinden anlamsal arama
  (sentence-transformers + cosine similarity) ile nitel bilgi getirir;
  yonetim kurulu, temettu politikasi, strateji ve risk yonetimi gibi
  sorulari yanitlar. `sentence-transformers` yoksa otomatik olarak saf
  Python TF-IDF yedegine gecer, yani ek kurulum olmadan da calisir.

### Agentic Yetenekler

| Yetenek | Uygulama |
| --- | --- |
| Planlama / yonlendirme | Supervisor Agent + uzman agent secimi |
| Tool calling | LangChain `@tool` ile 5 finansal arac |
| Cok adimli akil yurutme | Uzman agent'in arac secimi ve zincirleme cagri |
| Hafiza | LangGraph `InMemorySaver` (thread tabanli) |
| Coklu agent koordinasyonu | Supervisor -> Uzman agent (agents-as-tools) |
| RAG | PDF okuma, chunk'lama, embedding, top-k retrieval |
| Degerlendirme | `evaluate.py` ile routing/answer/reasoning/latency testleri |

## Kullanilan Temel Teknolojiler

- **Python 3.11+**
- **LangChain** (`create_agent`, `@tool`) - agent ve arac tanimlari
- **LangGraph** (`InMemorySaver`) - agent hafizasi / thread yonetimi
- **Ollama** (`ChatOllama`, `qwen3:4B`) - yerel LLM secenegi
- **OpenAI-uyumlu gateway** (`ChatOpenAI`) - kurumsal IsGPT modeli
- **Streamlit** - web arayuzu
- **pypdf**, **ollama** - RAG katmani; **sentence-transformers** (opsiyonel)
  anlamsal embedding, yoksa saf Python TF-IDF yedegi
- **csv / zipfile / xml.etree** - harici kutuphane gerektirmeyen Excel ve CSV okuma

## Veri Seti

`data/` klasoru altinda:

```
data/
├── finansal/
│   ├── ASELS_finansal.xlsx
│   ├── THYAO_finansal.xlsx
│   ├── KCHOL_finansal.xlsx
│   ├── AKCNS_finansal.xlsx
│   ├── DYOBY_finansal.xlsx
│   └── genelbilgiler.csv        # sektor, sehir, endeks, denetci vb.
└── dokuman/
    └── KCHOL_2026_faaliyet_raporu.pdf   # RAG kaynagi (yeni PDF eklenebilir)
```

Finansal tablolar kalem x donem (TL) formatindadir. Uygulama hem tam yil
(ornek `2025/12`) hem de ara donem (ornek `2026/09`) verisini ayirt eder ve
ara donemin tam yil ile dogrudan kiyaslanmamasi gerektigini belirtir.

## Sirket Adi -> Kod Cozumleme

Kullanici sorularinda sirket adi serbest yazilabilir ("Aselsan", "THY",
"Koc Holding", "Dyo Boya"). Finansal dosyalar ve `genelbilgiler.csv` sirket
**koduyla** calistigi icin, araclara gitmeden once ad kodlanir:
`finance.resolve_company()` (bkz. `finance.py:529`).

Cozumleme sirasi:

1. **Normalizasyon** (`finance.py:47`): Turkce karakterler sadelesir, kucuk
   harfe cevrilir, noktalama temizlenir. Ornek: `"Koç Holding"` -> `"koc holding"`.
2. **Dogrudan kod eslesmesi**: sorgu zaten kod ise (`ASELS`) kabul edilir.
3. **Alias indeksi** (`finance.py:504`): `FIRM_ALIASES` sabitleri
   (`finance.py:169`), Excel unvanlari (`FIRM_NAMES`) ve CSV'deki kodlar
   birlestirilir.
4. **Soru cumlesi icinde alias arama**: normalize edilmis cumle icinde
   gecen alias'lar (uzun olan once) denenir.
5. **Kismi eslesme**: kod ile sorgu metni karsilikli olarak birbirini
   iceriyorsa eslesir.
6. **Yazim hatasi toleransi**: `difflib.get_close_matches` ile (cutoff 0.75)
   en yakin alias secilir.
7. Bulunamazsa tahmin uretilmez; kayitli sirket listesini iceren kontrollu
   bir hata dondurulur (`finance.py:566`).

| Sorudaki ifade | Kod |
| --- | --- |
| `Aselsan`, `ASELSAN`, `Aselsan Elektronik` | `ASELS` |
| `THY`, `Türk Hava Yolları`, `Turkish Airlines` | `THYAO` |
| `Koç`, `Koç Holding`, `Koç Grubu` | `KCHOL` |
| `Akçansa`, `Akçansa Çimento` | `AKCNS` |
| `Dyo`, `Dyo Boya`, `Dyo Boya Fabrikaları` | `DYOBY` |

Yeni sirket eklemek icin `data/finansal/<KOD>_finansal.xlsx` dosyasini
koymak, `genelbilgiler.csv` satirini eklemek ve gerekirse `FIRM_ALIASES` /
`FIRM_NAMES` tablolarina kodu yazmak yeterlidir.

## Hizli Baslangic

Ollama ile en kisa yol (Python 3.11+):

```bash
git clone <repo-url> && cd agentic_odev
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ollama pull qwen3:4B
ollama serve
# ayri terminalde:
streamlit run streamlit_app.py
```

Ilk dokuman sorusunda embedding modeli indirilir, bu yuzden ilk yanit
biraz yavas olabilir. Kurumsal IsGPT gateway kullanacaksaniz asagidaki
"Ortam Degiskenleri" bolumundeki degiskenleri tanimlayin.

## Kurulum

1. Depoyu klonlayin:

   ```bash
   git clone <repo-url>
   cd agentic_odev
   ```

2. Sanal ortam olusturun ve bagimliliklari kurun:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -U pip
   pip install -r requirements.txt
   ```

   Daha kaliteli anlamsal dokuman aramasi icin (opsiyonel, torch indirir):

   ```bash
   pip install -r requirements-rag.txt
   ```

3. LLM saglayicisini secin (asagidaki "Ortam Degiskenleri" bolumune bakin).

### Ortam Degiskenleri

Uygulama varsayilan olarak calisan bir Ollama sunucusu arar. Kurumsal
IsGPT gateway'i kullanmak icin yetkilendirme bilgisi ortamdan okunur.

```bash
# Yerel Ollama (varsayilan)
export LLM_PROVIDER=ollama
export OLLAMA_BASE_URL=http://localhost:11434
export OLLAMA_MODEL=qwen3:4B

# Kurumsal IsGPT gateway
export LLM_PROVIDER=isgpt
export ISGPT_BASE_URL=https://<gateway-adresi>/v1
export ISGPT_MODEL=deepseek-ai/DeepSeek-V4.1-Flash-1017
export ISGPT_AUTH="<kullanici:sifre veya token>"
```

> **Guvenlik:** API anahtarlari ve kimlik bilgileri **kaynak koda yazilmaz**.
> Degerler yalnizca ortam degiskenlerinden okunur. Hazir sablonu kopyalayin:
>
> ```bash
> cp .env.example .env
> set -a; source .env; set +a
> ```
>
> `.env` dosyasi `.gitignore` ile depo disi tutulur; `.env.example` surumlenir.

### Ollama Modelini Indirme

```bash
ollama pull qwen3:4B
ollama serve
```

- `qwen3:4B` agent, finansal akil yurutme ve dokuman RAG cevaplari icin
  kullanilir (IsGPT saglayicisi secilirse Ollama gerekmez).
- `sentence-transformers` **opsiyoneldir**. Kuruluysa `Qwen/Qwen3-Embedding-0.6B`
  ile anlamsal embedding kullanilir. Kurulu degilse veya model indirilemezse
  RAG otomatik olarak **saf Python TF-IDF** yedegine gecer; uygulama yine
  calisir (yalnizca retrieval kalitesi bir miktar duser).
- `rag.py` komut satirini tek basina denemek isterseniz Ollama modeli:
  `ollama pull gemma3:4b`.

Farkli model/klasor/backend kullanmak icin:

```bash
export RAG_EMBED_MODEL=Qwen/Qwen3-Embedding-0.6B
export RAG_DOC_DIR=/tam/yol/data/dokuman
export RAG_BACKEND=auto     # auto | tfidf
export RAG_LLM_MODEL=gemma3:4b
```

## Calistirma

### Komut Satiri Arayuzu

```bash
python main.py
```

```
Sirket Finansal & Faaliyet Raporu Asistani
(cikis icin 'exit' yaz)

User: ASELS'in 2025 net kar marji ve kaldiraci nedir?

DELEGATION: ask_financial_agent
COMPLETED: ask_financial_agent

Assistant: ...
SOURCE: ask_financial_agent
Latency: 3.42 seconds
```

`SOURCE` satiri yanitin hangi uzman agent'tan donduruldugunu gosterir;
birden fazla uzman kullanildiysa virgulle ayrilir. Streamlit arayuzunde de
yanitin altinda "Yanit kaynagi" olarak gosterilir.

### Web Arayuzu (Streamlit)

```bash
streamlit run streamlit_app.py
```

Ardindan tarayicida `http://localhost:8501` adresini acin.

### Otomatik Degerlendirme

```bash
python evaluate.py
```

Cikti routing, answer, reasoning ve latency metriklerinin yuzdesini ve
ortalama gecikmeyi raporlar:

```
===== EVALUATION REPORT =====
ROUTING: 100.00%
ANSWER: 75.00%
REASONING: 100.00%
PASSED: 75.00%
AVERAGE LATENCY: 4.12s
TOTAL DELEGATIONS: 4
```

### Tek Tek Araclari Test Etme

```bash
python tools.py
python agents.py
```

## Ornek Sorular

Finansal (Excel + kunye):

- `ASELSAN hangi sehirde ve hangi endekslerde islem goruyor?`
- `AKCNSA'nin 2025 net kari ne kadar?`
- `THYAO ile ASELS'i net kar marji acisindan karsilastir.`
- `DYOBY'nin borcu fazla mi, kaldirac orani kac?`
- `Hangi sirketin 2025 cirosu en yuksek?`

Dokuman RAG (faaliyet raporu PDF):

- `KCHOL'un temettu politikasi nedir?`
- `Koc Holding faaliyet raporunda surdurulebilirlik nasil ele alinmis?`
- `Yonetim kurulu kimlerden olusuyor?`

Coklu uzman (finansal + dokuman):

- `ASELS'in 2025 net kari nedir ve KCHOL'un temettu politikasi ne?`

## Hata Durumlari ve Dayaniklilik

- LLM sunucusuna ulasilamazsa kullaniciya anlasilir bir baglanti hatasi
  mesaji ve teknik detay gosterilir (`main.py`, `streamlit_app.py`).
- Bilinmeyen sirket adlari alias eslestirmesiyle cozulur; bulunamazsa arac
  kontrollu bir hata/uyari dondurur.
- Sayilar LLM'e hesaplattirilmaz; araclardan gelen dogrulanmis degerler
  kullanilir ve "veri yok" durumunda tahmin uretilmez.
- Ara donem / tam yil ayrimi ve FAVOK vekil kalem uyarilari yanita tasinir.
- Dokuman klasoru/PDF yoksa veya `sentence-transformers` kurulu degilse RAG
  kontrollu mesaj doner; ikinci durumda otomatik TF-IDF yedegine gecerek
  calismaya devam eder.

## Proje Yapisi

```
agentic_odev/
├── agents.py          # Supervisor + uzman agent tanimlari, model secimi
├── tools.py           # Agent'in kullandigi finansal tool'lar
├── finance.py         # Excel/CSV okuma, oran ve karsilastirma hesaplari
├── rag.py             # PDF dokuman RAG katmani
├── main.py            # Komut satiri arayuzu
├── streamlit_app.py   # Web arayuzu
├── evaluate.py        # Otomatik degerlendirme
├── requirements.txt   # Temel Python bagimliliklari
├── requirements-rag.txt  # Opsiyonel anlamsal embedding (sentence-transformers)
├── .env.example       # Ortam degiskenleri sablonu
├── docs/screenshots/  # Uygulama ekran goruntuleri ve ornek oturumlar
└── data/              # Finansal tablolar, kunye ve PDF dokumanlar
```

## Ekran Goruntuleri

![Uygulama ekran goruntusu](docs/screenshots/uygulama.png)

Uygulamanin gercek sorulara verdigi yanitlari gosteren ornek oturumlar
`docs/screenshots/` altindaki PDF'lerdedir:

| Ornek oturum | Dosya |
| --- | --- |
| ASELS vs THYAO net kar marji karsilastirmasi | [`cevaplar_1.pdf`](<docs/screenshots/Sirket Finansal & Faaliyet Raporu Asistani_cevaplar_1.pdf>) |
| ASELSAN ciro sorusu (ara donem / tam yil ayrimi) | [`cevaplar_2.pdf`](<docs/screenshots/Sirket Finansal & Faaliyet Raporu Asistani_cevaplar_2.pdf>) |
| DYO Boya durum degerlendirmesi | [`cevaplar_3.pdf`](<docs/screenshots/Sirket Finansal & Faaliyet Raporu Asistani_cevaplar_3.pdf>) |
| Koc Holding surdurulebilirlik (faaliyet raporu / RAG) | [`cevaplar_4.pdf`](<docs/screenshots/Sirket Finansal & Faaliyet Raporu Asistani_cevaplar_4.pdf>) |
| Is Bankasi (ISCTR) sorgusu - kayitli olmayan sirket icin kontrollu hata | [`cevaplar_5.pdf`](<docs/screenshots/Sirket Finansal & Faaliyet Raporu Asistani_cevaplar_5.pdf>) |

Dokuman halindeki toplu goruntuler: [`ekran_görüntüleri.docx`](<docs/screenshots/ekran_görüntüleri.docx>).
