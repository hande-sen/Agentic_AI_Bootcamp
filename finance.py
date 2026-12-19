""" Finansal Veri Katmani (Capability - Data Layer).

Iki veri kaynagini birlestirir:

1. data/finansal/<KOD>_finansal.xlsx
   Her sirket icin ayri, tek sayfali Excel. Basit duzen:

     A1: FİNANSAL DURUM TABLOSU   B1: 2023/12  C1: 2024/12  D1: 2025/12  E1: 2026/09
     A2: Dönen Varlıklar          B2: sayi     C2: sayi     ...
     A3: Duran Varlıklar          ...
     ...

   Yani 1. satir donem basligi, sonraki satirlar kalem satiridir. Dosyada
   olcek satiri yoktur; tum tutarlar TL kabul edilir. Sirket unvani dosyada
   yazmadigi icin FIRM_NAMES tablosundan alinir.

2. data/finansal/genelbilgiler.csv
   Sirketlerin kunye bilgileri (';' ayracli). Ilk kolon "Kod" (AKCNS, ASELS ...).

Tasarim ilkesi: sayi ve cikarim burada, yorum LLM'de.
Oran, buyume ve trend hesaplari deterministik olarak bu katmanda yapilir;
boylece agent'in sayi uydurma riski ortadan kalkar.

xlsx okuma stdlib ile yapilir (zip + XML), ek bagimlilik yoktur.
"""

import csv
import re
import unicodedata
import zipfile
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

DATA_DIR = Path(__file__).resolve().parent / "data" / "finansal"
PROFILE_FILE = DATA_DIR / "genelbilgiler.csv"

PERIOD_PATTERN = re.compile(r"^(\d{4})\s*/\s*(\d{1,2})$")

SHEET_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


# --------------------------------------------------------------------------
# Metin ve sayi normalizasyonu
# --------------------------------------------------------------------------

def normalize(text):
    """Turkce karakterleri sadelestirir: 'Kâr' -> 'kar', 'Şirket' -> 'sirket'."""

    if text is None:
        return ""

    text = str(text).replace("\u0131", "i").replace("\u0130", "i")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)

    return " ".join(text.split())


def to_number(value):
    """Hucreyi float'a cevirir.

    Excel'deki sayilar sayisal hucre olarak gelir; yine de metin bicimli
    ("7.783.573.734", "(500)", "1.234,56") degerler de desteklenir.
    """

    if value is None or isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()

    if not text:
        return None

    # Excel bazen buyuk sayilari uslu gosterir: 1.80444938E+11
    if re.fullmatch(r"-?\d+(?:[.,]\d+)?[eE][+-]?\d+", text):
        return float(re.sub(",", ".", text, count=1))

    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(" ", "")
    text = re.sub(r"[^0-9,.\-]", "", text)

    if not text or text in {"-", ".", ","}:
        return None

    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", text):
        # Sadece nokta var ve 3'lü gruplar: binlik ayirici
        text = text.replace(".", "")
    elif "," in text:
        text = text.replace(",", ".")

    try:
        number = float(text)
    except ValueError:
        return None

    return -number if negative else number


# --------------------------------------------------------------------------
# Kalem eslestirme
# --------------------------------------------------------------------------

BALANCE_ITEMS = {
    "donen_varlik":      ("Donen Varliklar",),
    "duran_varlik":      ("Duran Varliklar",),
    "toplam_varlik":     ("Toplam Varliklar", "Varliklar", "Aktif Toplami"),
    "kisa_vadeli":       ("Kisa Vadeli Yukumlulukler", "Kisa Vadeli Borclar"),
    "uzun_vadeli":       ("Uzun Vadeli Yukumlulukler", "Uzun Vadeli Borclar"),
    "toplam_yukumluluk": ("Toplam Yukumlulukler", "Yukumlulukler"),
    "ozkaynak_ana":      ("Ana Ortakliga Ait Ozkaynaklar",),
    "toplam_ozkaynak":   ("Toplam Ozkaynaklar",),
    "toplam_kaynak":     ("Toplam Kaynaklar",),
    "odenmis_sermaye":   ("Odenmis Sermaye",),
}

INCOME_ITEMS = {
    "hasilat":           ("Hasilat",),
    "finans_hasilat":    ("Finans Sektoru Faaliyetleri Hasilati",),
    "toplam_hasilat":    ("Toplam Hasilat",),
    "satis_maliyeti":    ("Satislarin Maliyeti",),
    "brut_kar":          ("Brut Kar (Zarar)", "Ticari Faaliyetlerden Brut Kar (Zarar)"),
    "esas_faaliyet_kari": ("Esas Faaliyet Kari (Zarari)",),
    "favok_vekil":       ("Finansman Geliri (Gideri) Oncesi Faaliyet Kari (Zarari)",),
    "vergi_oncesi_kar":  ("Surdurulen Faaliyetler Vergi Oncesi Kari (Zarari)",),
    "net_kar":           ("Net Donem Kari (Zarari)", "Surdurulen Faaliyetler Donem Kari (Zarari)"),
    "net_kar_ana":       ("Donem Karinin (Zararinin) Dagilimi, Ana Ortaklik Paylari",),
    "kapsamli_gelir":    ("Toplam Kapsamli Gelir (Gider)",),
}

ITEM_LABELS = {
    "donen_varlik": "Donen Varliklar",
    "duran_varlik": "Duran Varliklar",
    "toplam_varlik": "Toplam Varliklar",
    "kisa_vadeli": "Kisa Vadeli Yukumlulukler",
    "uzun_vadeli": "Uzun Vadeli Yukumlulukler",
    "toplam_yukumluluk": "Toplam Yukumlulukler",
    "ozkaynak_ana": "Ana Ortakliga Ait Ozkaynaklar",
    "toplam_ozkaynak": "Toplam Ozkaynaklar",
    "toplam_kaynak": "Toplam Kaynaklar",
    "odenmis_sermaye": "Odenmis Sermaye",
    "hasilat": "Hasilat",
    "finans_hasilat": "Finans Sektoru Faaliyetleri Hasilati",
    "toplam_hasilat": "Toplam Hasilat",
    "satis_maliyeti": "Satislarin Maliyeti",
    "brut_kar": "Brut Kar",
    "esas_faaliyet_kari": "Esas Faaliyet Kari",
    "favok_vekil": "FAVOK (vekili: Finansman Geliri/Gideri Oncesi Faaliyet Kari)",
    "vergi_oncesi_kar": "Vergi Oncesi Kar",
    "net_kar": "Net Donem Kari",
    "net_kar_ana": "Ana Ortaklik Payi Net Kar",
    "kapsamli_gelir": "Toplam Kapsamli Gelir",
}


# Sirket kodu eslestirme.
# Dosya adi: <KOD>_finansal.xlsx ; genelbilgiler.csv ilk kolon: Kod.
# Kullanici "Aselsan" yazdiginda ASELS bulunmali.
FIRM_ALIASES = {
    "AKCNS": ("akcns", "akcansa", "akcansa cimento"),
    "ASELS": ("asels", "aselsan", "aselsan elektronik"),
    "DYOBY": ("dyoby", "dyo", "dyo boya", "dyo boya fabrikalari"),
    "KCHOL": ("kchol", "koc", "koc holding", "koc grubu"),
    "THYAO": ("thyao", "thy", "turk hava yollari", "turkish airlines"),
}

# Excel'lerde sirket unvani yazmadigi icin unvan buradan gelir.
FIRM_NAMES = {
    "AKCNS": "Akçansa Çimento Sanayi ve Ticaret A.Ş.",
    "ASELS": "Aselsan Elektronik Sanayi ve Ticaret A.Ş.",
    "DYOBY": "Dyo Boya Fabrikaları Sanayi ve Ticaret A.Ş.",
    "KCHOL": "Koç Holding A.Ş.",
    "THYAO": "Türk Hava Yolları A.O.",
}


# genelbilgiler.csv kolon -> kanonik alan
PROFILE_COLUMNS = {
    "kod": "kod",
    "sehir": "sehir",
    "merkez adresi": "adres",
    "elektronik posta adresi": "eposta",
    "internet adresi": "web",
    "sirketin suresi": "sure",
    "bagimsiz denetim kurulusu": "denetci",
    "sirketin dahil oldugu endeksler": "endeksler",
    "sirketin sektoru": "sektor",
    "sermaye piyasasi aracinin islem gordugu pazar": "pazar",
}


# --------------------------------------------------------------------------
# Excel okuma
# --------------------------------------------------------------------------

def _column_index(ref):
    """Hucre referansindaki kolon harflerini 0 tabanli indekse cevirir: 'C12' -> 2."""

    letters = "".join(char for char in ref if char.isalpha())

    index = 0

    for char in letters:
        index = index * 26 + (ord(char.upper()) - ord("A") + 1)

    return index - 1


def _read_sheet_rows(path):
    """Ilk sayfayi satir listesi olarak okur (stdlib: zip + XML, openpyxl gerekmez).

    Bos hucreler None olarak gelir; boylece kolon konumu korunur.
    """

    try:
        with zipfile.ZipFile(path) as archive:
            shared = []

            try:
                root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))

                for item in root.findall(f"{SHEET_NS}si"):
                    shared.append(
                        "".join(
                            node.text or "" for node in item.iter(f"{SHEET_NS}t")
                        )
                    )
            except KeyError:
                pass

            try:
                sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            except KeyError:
                # Sayfa adi farkliysa ilk sayfayi kullan
                sheets = sorted(
                    name
                    for name in archive.namelist()
                    if name.startswith("xl/worksheets/") and name.endswith(".xml")
                )

                if not sheets:
                    raise

                sheet = ElementTree.fromstring(archive.read(sheets[0]))
    except (zipfile.BadZipFile, KeyError) as error:
        raise ValueError(
            f"{getattr(path, 'name', path)}: gecerli bir .xlsx dosyasi degil ({error})."
        ) from error

    rows = []

    for row in sheet.iter(f"{SHEET_NS}row"):
        cells = {}

        for cell in row.findall(f"{SHEET_NS}c"):
            reference = cell.get("r") or ""
            column = _column_index(reference) if reference else len(cells)
            kind = cell.get("t")
            value = None

            if kind == "s":
                index = cell.find(f"{SHEET_NS}v")
                if index is not None and index.text is not None:
                    value = shared[int(index.text)]
            elif kind == "inlineStr":
                node = cell.find(f"{SHEET_NS}is")
                if node is not None:
                    value = "".join(text.text or "" for text in node.iter(f"{SHEET_NS}t"))
            else:
                node = cell.find(f"{SHEET_NS}v")
                if node is not None and node.text not in (None, ""):
                    value = to_number(node.text)

            cells[column] = value

        if cells:
            width = max(cells) + 1
            rows.append([cells.get(index) for index in range(width)])

    return rows


def _parse_table(rows):
    """Basit duzeni cozer: donem basligi satiri + altindaki kalem satirlari.

    Beklenen bicim:
        A1: FİNANSAL DURUM TABLOSU | B1: 2023/12 | C1: 2024/12 ...
        A2: Dönen Varlıklar        | B2: sayi    | C2: sayi ...

    Donus: ({kolon: (yil, ay)}, [(ham_etiket, normalize_etiket, satir)])
    """

    periods = {}
    body = []

    for row in rows:
        detected = {}

        for column, cell in enumerate(row):
            text = str(cell).strip() if cell is not None else ""
            match = PERIOD_PATTERN.match(text)

            if match:
                detected[column] = (int(match.group(1)), int(match.group(2)))

        if detected and not periods:
            periods = detected
            continue

        if not periods:
            continue

        label = row[0] if row else None

        if normalize(label):
            body.append((label, normalize(label), row))

    return periods, body


def _lookup(table_rows, aliases):
    """Alias listesine gore satiri bulur; eslesen satiri dondurur."""

    for alias in aliases:
        target = normalize(alias)

        for _label, normalized_label, row in table_rows:
            if normalized_label == target:
                return row

    return None


def _extract_items(periods, body):
    """Kalem satirlarini {kalem: {donem: TL_degeri}} sozlugune indirger."""

    items = {}
    labels = {}
    warnings = []

    spec = dict(BALANCE_ITEMS)
    spec.update(INCOME_ITEMS)

    for key, aliases in spec.items():
        row = _lookup(body, aliases)

        if row is None:
            continue

        series = items.setdefault(key, {})

        for column, (year, month) in periods.items():
            if column >= len(row):
                continue

            number = to_number(row[column])

            if number is None:
                continue

            series[f"{year}/{month:02d}"] = number

        if series:
            labels[key] = ITEM_LABELS[key]

    for key in list(items):
        if not items[key]:
            items.pop(key)
            labels.pop(key, None)

    if "toplam_hasilat" in items:
        warnings.append(
            "Bu sirkette finans sektor faaliyetleri ayri gosterildigi icin net satis "
            "olarak 'Toplam Hasilat' kullanilmistir."
        )

    return items, labels, warnings


def _load_company_file(path):
    code = path.stem.split("_")[0].upper()
    rows = _read_sheet_rows(path)
    periods, body = _parse_table(rows)

    if not periods:
        raise ValueError(
            f"{path.name}: donem basligi (ornek 2024/12) iceren satir bulunamadi."
        )

    items, labels, warnings = _extract_items(periods, body)

    if not items:
        raise ValueError(f"{path.name}: bilinen finansal kalem bulunamadi.")

    return {
        "kod": code,
        "unvan": FIRM_NAMES.get(code, code),
        "dosya": path.name,
        "kalemler": items,
        "etiketler": labels,
        "donemler": sorted(periods.values()),
        "uyarilar": warnings,
    }


# --------------------------------------------------------------------------
# CSV okuma
# --------------------------------------------------------------------------

def _detect_delimiter(text):
    """Baslik satirinda en cok tekrar eden ayraci secer.

    csv.Sniffer bu dosyalarda guvenilir degil (uzun adres/endeks metinleri);
    deterministik sayim daha saglam.
    """

    header = text.splitlines()[0] if text.splitlines() else ""

    candidates = {";": header.count(";"), ",": header.count(","), "\t": header.count("\t")}
    best = max(candidates, key=candidates.get)

    return best if candidates[best] > 0 else ";"


def _read_profile_csv(path):
    if not path.exists():
        return {}

    raw = None

    for encoding in ("utf-8-sig", "utf-8", "cp1254", "latin-1"):
        try:
            raw = path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError:
            continue

    if raw is None:
        return {}

    delimiter = _detect_delimiter(raw)

    reader = csv.DictReader(raw.splitlines(), delimiter=delimiter)
    profiles = {}

    for row in reader:
        record = {}

        for raw_key, raw_value in row.items():
            if raw_key is None:
                continue

            key = normalize(raw_key)
            value = "" if raw_value is None else str(raw_value).strip()
            record[PROFILE_COLUMNS.get(key, key.replace(" ", "_"))] = value

        code = record.get("kod", "").upper()

        if code:
            profiles[code] = record

    return profiles


# --------------------------------------------------------------------------
# Yukleme (lazy + cache)
# --------------------------------------------------------------------------

@lru_cache(maxsize=1)
def load_companies():
    """Tum finansal Excel dosyalarini okur. {KOD: kayit} dondurur."""

    if not DATA_DIR.exists():
        raise FileNotFoundError(f"Finansal veri klasoru bulunamadi: {DATA_DIR}")

    files = sorted(
        path for path in DATA_DIR.glob("*.xlsx") if not path.name.startswith("~$")
    )

    if not files:
        raise FileNotFoundError(
            f"{DATA_DIR} icinde .xlsx dosyasi yok. "
            "Dosya adi <KOD>_finansal.xlsx biciminde olmali."
        )

    return {record["kod"]: record for record in map(_load_company_file, files)}


@lru_cache(maxsize=1)
def load_profiles():
    return _read_profile_csv(PROFILE_FILE)


def _alias_index():
    """normalize(alias) -> KOD eslemesi uretir (CSV + dosya unvani + sabit aliaslar)."""

    index = {}

    for code, aliases in FIRM_ALIASES.items():
        for alias in aliases:
            index[normalize(alias)] = code

    for code, record in load_companies().items():
        index.setdefault(normalize(code), code)
        index.setdefault(normalize(record["unvan"]), code)

        words = normalize(record["unvan"]).split()

        if len(words) >= 2:
            index.setdefault(" ".join(words[:2]), code)

    for code, profile in load_profiles().items():
        if profile.get("sektor"):
            index.setdefault(normalize(code), code)

    return index


def resolve_company(name):
    """Sirket adini/kodunu KOD'a cevirir. 'Aselsan' -> 'ASELS'."""

    companies = load_companies()
    query = normalize(name)

    if not query:
        raise ValueError("Sirket adi bos olamaz.")

    if query.upper() in companies:
        return query.upper()

    index = _alias_index()

    if query in index and index[query] in companies:
        return index[query]

    # Soru cumlesi icinde alias arama (uzun aliaslar once)
    padded = f" {query} "

    for alias in sorted(index, key=len, reverse=True):
        if len(alias) >= 4 and f" {alias} " in padded:
            if index[alias] in companies:
                return index[alias]

    # Kismi eslesme
    for code in companies:
        if query in normalize(code) or normalize(code) in query:
            return code

    from difflib import get_close_matches

    matches = get_close_matches(query, list(index), n=1, cutoff=0.75)

    if matches and index[matches[0]] in companies:
        return index[matches[0]]

    raise ValueError(
        f"'{name}' icin finansal veri bulunamadi. "
        f"Kayitli sirketler: {', '.join(sorted(companies))}"
    )


# --------------------------------------------------------------------------
# Yardimcilar
# --------------------------------------------------------------------------

def _is_full_year(period):
    return period.endswith("/12")


def _full_years(series):
    return {p: v for p, v in series.items() if _is_full_year(p)}


def _safe_ratio(numerator, denominator):
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _yoy(series):
    """Tam yil serisinde donem bazli yuzde degisim."""

    full = {p: v for p, v in _full_years(series).items()}
    periods = sorted(full)
    changes = {}

    for previous, current in zip(periods, periods[1:]):
        base = full[previous]

        if base:
            changes[current] = round((full[current] - base) / abs(base), 4)

    return changes


def _cagr(series):
    full = _full_years(series)
    periods = sorted(full)

    if len(periods) < 2:
        return None

    first, last = full[periods[0]], full[periods[-1]]

    if first is None or last is None or first <= 0 or last <= 0:
        return None

    return round((last / first) ** (1 / (len(periods) - 1)) - 1, 4)


def _tr(number, decimals=0):
    text = f"{number:,.{decimals}f}"
    return text.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


def _money(value):
    """TL cinsinden degeri okunabilir bicime cevirir."""

    if value is None:
        return "veri yok"

    absolute = abs(value)

    if absolute >= 1e9:
        return f"{_tr(value / 1e9, 2)} milyar TL"

    if absolute >= 1e6:
        return f"{_tr(value / 1e6, 1)} milyon TL"

    return f"{_tr(value)} TL"


def _pct(value):
    if value is None:
        return "veri yok"

    return f"%{_tr(value * 100, 1)}"


def _ratio(value):
    if value is None:
        return "veri yok"

    return f"{_tr(value, 2)}x"


# --------------------------------------------------------------------------
# Hesaplamalar
# --------------------------------------------------------------------------

def _net_satis(record):
    """KCHOL gibi holdinglerde 'Toplam Hasilat', digerlerinde 'Hasilat'."""

    items = record["kalemler"]

    return items.get("toplam_hasilat") or items.get("hasilat") or {}


def _ozkaynak(record):
    items = record["kalemler"]

    return items.get("toplam_ozkaynak") or items.get("ozkaynak_ana") or {}


def compute_ratios(code, period):
    """Bir sirketin tek bir donem icin oranlarini hesaplar."""

    record = load_companies()[resolve_company(code)]
    items = record["kalemler"]

    if period not in {p for series in items.values() for p in series}:
        raise ValueError(
            f"{record['kod']} icin {period} donemi yok. "
            f"Mevcut donemler: {[f'{y}/{m:02d}' for y, m in record['donemler']]}"
        )

    def value(key):
        return items.get(key, {}).get(period)

    satis = _net_satis(record).get(period)
    net_kar = value("net_kar")
    varlik = value("toplam_varlik")
    ozkaynak = _ozkaynak(record).get(period)

    borc = value("toplam_yukumluluk")

    if borc is None and varlik is not None and ozkaynak is not None:
        borc = varlik - ozkaynak

    return {
        "donem": period,
        "net_marj": _safe_ratio(net_kar, satis),
        "brut_marj": _safe_ratio(value("brut_kar"), satis),
        "favok_marj": _safe_ratio(value("favok_vekil"), satis),
        "ozkaynak_orani": _safe_ratio(ozkaynak, varlik),
        "borc_orani": _safe_ratio(borc, varlik),
        "kaldirac": _safe_ratio(borc, ozkaynak),
        "cari_oran": _safe_ratio(value("donen_varlik"), value("kisa_vadeli")),
        "roa": _safe_ratio(net_kar, varlik),
        "roe": _safe_ratio(net_kar, ozkaynak),
    }


def _round_map(data):
    return {
        key: (None if value is None else round(value, 4))
        if isinstance(value, (int, float))
        else value
        for key, value in data.items()
    }


# --------------------------------------------------------------------------
# Genel API
# --------------------------------------------------------------------------

def list_companies():
    """Kayitli sirketleri kod, unvan, sektor ve donemleriyle listeler."""

    profiles = load_profiles()
    result = []

    for code, record in sorted(load_companies().items()):
        profile = profiles.get(code, {})
        first, last = record["donemler"][0], record["donemler"][-1]

        result.append(
            {
                "kod": code,
                "unvan": record["unvan"],
                "sektor": profile.get("sektor", ""),
                "sehir": profile.get("sehir", ""),
                "donem": f"{first[0]}/{first[1]:02d} - {last[0]}/{last[1]:02d}",
                "dosya": record["dosya"],
            }
        )

    return {"sirket_sayisi": len(result), "sirketler": result}


def company_profile(company):
    """genelbilgiler.csv uzerinden sirketin kunye bilgilerini dondurur."""

    code = resolve_company(company)
    record = load_companies()[code]
    profile = dict(load_profiles().get(code, {}))

    profile.setdefault("kod", code)
    profile.setdefault("unvan", record["unvan"])

    first, last = record["donemler"][0], record["donemler"][-1]
    profile["finansal_kaynak"] = record["dosya"]
    profile["finansal_donem"] = f"{first[0]}/{first[1]:02d} - {last[0]}/{last[1]:02d}"

    if not load_profiles():
        profile["uyari"] = (
            "genelbilgiler.csv okunamadi veya bos; yalnizca finansal dosya bilgisi var."
        )
    elif not load_profiles().get(code):
        profile["uyari"] = f"genelbilgiler.csv icinde {code} kodu bulunamadi."

    return profile


def financial_statements(company):
    """Ham finansal tabloyu (kalem x donem, TL) dondurur."""

    code = resolve_company(company)
    record = load_companies()[code]

    return {
        "kod": code,
        "unvan": record["unvan"],
        "birim": "TL",
        "donemler": [f"{y}/{m:02d}" for y, m in record["donemler"]],
        "kalemler": {
            record["etiketler"].get(key, key): {
                period: round(value, 2) for period, value in sorted(series.items())
            }
            for key, series in record["kalemler"].items()
        },
        "uyarilar": record["uyarilar"],
        "kaynak": record["dosya"],
    }


def financial_analysis(company):
    """Oran, buyume ve deterministik cikarim uretir."""

    code = resolve_company(company)
    record = load_companies()[code]
    items = record["kalemler"]

    periods = [f"{y}/{m:02d}" for y, m in record["donemler"]]
    full_periods = [p for p in periods if _is_full_year(p)]

    latest = periods[-1]
    latest_full = full_periods[-1] if full_periods else latest
    first_full = full_periods[0] if full_periods else periods[0]

    satis_series = _net_satis(record)
    kar_series = items.get("net_kar", {})

    ratios = {period: _round_map(compute_ratios(code, period)) for period in periods}

    latest_ratio = ratios[latest_full]
    first_ratio = ratios[first_full]

    bulgular = []
    riskler = []

    satis_cagr = _cagr(satis_series)
    kar_cagr = _cagr(kar_series)

    if satis_cagr is None:
        bulgular.append(
            "Net satislar icin buyume orani hesaplanamadi (en az iki tam yil gerekir)."
        )
    elif satis_cagr >= 0.35:
        bulgular.append(
            f"Ciro cok hizli buyuyor: {first_full} -> {latest_full} yillik bilesik "
            f"buyume {_pct(satis_cagr)}."
        )
    elif satis_cagr >= 0.10:
        bulgular.append(
            f"Ciro guclu buyuyor: yillik bilesik buyume {_pct(satis_cagr)} "
            f"({first_full} -> {latest_full})."
        )
    elif satis_cagr > -0.02:
        bulgular.append(f"Ciro yatay seyrediyor: yillik bilesik degisim {_pct(satis_cagr)}.")
    else:
        bulgular.append(f"Ciro daraliyor: yillik bilesik degisim {_pct(satis_cagr)}.")
        riskler.append("Ciro daralmasi: mevcut maliyet yapisi surdurulemez hale gelebilir.")

    if latest_ratio["net_marj"] is not None and first_ratio["net_marj"] is not None:
        delta = (latest_ratio["net_marj"] - first_ratio["net_marj"]) * 100
        yon = "iyilesme" if delta > 0 else "bozulma"

        bulgular.append(
            f"Net kar marji {_pct(first_ratio['net_marj'])} -> "
            f"{_pct(latest_ratio['net_marj'])} "
            f"({_tr(abs(delta), 1)} puan {yon})."
        )

        if delta < -3:
            riskler.append("Net kar marjinda belirgin erime var.")

    latest_net_kar = kar_series.get(latest_full)

    if latest_net_kar is not None and latest_net_kar < 0:
        riskler.append(
            f"{latest_full} itibariyla zarar: {_money(latest_net_kar)}."
        )

    favok_marj = latest_ratio.get("favok_marj")

    if favok_marj is not None and favok_marj < 0.10:
        riskler.append(
            f"FAVOK marji dusuk ({_pct(favok_marj)}): operasyonel nakit uretimi zayif."
        )

    kaldirac = latest_ratio.get("kaldirac")

    if kaldirac is not None:
        if kaldirac > 2.0:
            riskler.append(
                f"Kaldirac yuksek ({_ratio(kaldirac)}): yabanci kaynak agirligi ve faiz riski."
            )
        elif kaldirac > 1.0:
            bulgular.append(f"Kaldirac orta seviyede ({_ratio(kaldirac)}).")
        else:
            bulgular.append(f"Kaldirac dusuk ({_ratio(kaldirac)}): finansal yapi muhafazakar.")

    cari_oran = latest_ratio.get("cari_oran")

    if cari_oran is not None:
        if cari_oran < 1.0:
            riskler.append(
                f"Cari oran 1'in altinda ({_ratio(cari_oran)}): kisa vadeli borc "
                "odeme kapasitesi yetersiz."
            )
        elif cari_oran < 1.2:
            bulgular.append(f"Cari oran sinirda ({_ratio(cari_oran)}).")
        else:
            bulgular.append(f"Likidite yeterli (cari oran {_ratio(cari_oran)}).")

    roe = latest_ratio.get("roe")

    if roe is not None:
        bulgular.append(f"Ozkaynak karliligi (ROE): {_pct(roe)}.")

    if kar_cagr is not None and satis_cagr is not None and kar_cagr < satis_cagr:
        riskler.append(
            "Kar buyumesi ciro buyumesinin altinda: olcek buyumesi karliliga yansimiyor."
        )

    if any(key == "favok_vekil" for key in items):
        bulgular.append(
            "FAVOK, 'Finansman Geliri (Gideri) Oncesi Faaliyet Kari' kaleminden "
            "turetildi; amortisman gideri dusulmus oldugu icin gercek FAVOK'ten "
            "farklidir."
        )

    egilim = "belirsiz"
    changes = _yoy(satis_series)

    if changes:
        positives = sum(1 for change in changes.values() if change > 0)

        if positives == len(changes):
            egilim = "istikrarli artis"
        elif positives == 0:
            egilim = "istikrarli azalis"
        else:
            egilim = "dalgali"

    if riskler:
        sonuc = "Riskler one cikiyor."
    elif satis_cagr is not None and satis_cagr >= 0.10:
        sonuc = "Gorunum olumlu."
    else:
        sonuc = "Gorunum notr."

    ara_donem = None

    if latest != latest_full:
        interim = ratios[latest]
        ara_donem = {
            "donem": latest,
            "not": (
                f"{latest} bir ara donemdir (tam yil degil); ciro ve kar tutarlari "
                f"{latest_full} tam yili ile dogrudan kiyaslanamaz."
            ),
            "net_marj": interim["net_marj"],
            "favok_marj": interim["favok_marj"],
            "kaldirac": interim["kaldirac"],
            "cari_oran": interim["cari_oran"],
        }

    return {
        "kod": code,
        "unvan": record["unvan"],
        "birim": "TL",
        "son_tam_yil": latest_full,
        "son_donem": latest,
        "ozet_finansallar": {
            "net_satis": _money(satis_series.get(latest_full)),
            "brut_kar": _money(items.get("brut_kar", {}).get(latest_full)),
            "favok_vekil": _money(items.get("favok_vekil", {}).get(latest_full)),
            "net_kar": _money(kar_series.get(latest_full)),
            "toplam_varlik": _money(items.get("toplam_varlik", {}).get(latest_full)),
            "ozkaynak": _money(_ozkaynak(record).get(latest_full)),
        },
        "oranlar": {period: ratios[period] for period in [latest_full, latest]},
        "buyume": {
            "net_satis_yillik": _yoy(satis_series),
            "net_kar_yillik": _yoy(kar_series),
            "net_satis_cagr": satis_cagr,
            "net_kar_cagr": kar_cagr,
            "egilim": egilim,
        },
        "degerlendirme": {
            "bulgular": bulgular,
            "riskler": riskler,
            "sonuc": sonuc,
        },
        "ara_donem": ara_donem,
        "uyarilar": record["uyarilar"],
        "kaynak": record["dosya"],
    }


COMPARE_METRICS = {
    "net_satis": ("net_satis", "Net Satislar", "money"),
    "brut_kar": ("brut_kar", "Brut Kar", "money"),
    "favok": ("favok_vekil", "FAVOK (vekil)", "money"),
    "net_kar": ("net_kar", "Net Kar", "money"),
    "toplam_varlik": ("toplam_varlik", "Toplam Varliklar", "money"),
    "ozkaynak": ("ozkaynak", "Ozkaynak", "money"),
    "net_marj": ("net_marj", "Net Kar Marji", "percent"),
    "brut_marj": ("brut_marj", "Brut Kar Marji", "percent"),
    "favok_marj": ("favok_marj", "FAVOK Marji", "percent"),
    "kaldirac": ("kaldirac", "Kaldirac", "ratio"),
    "cari_oran": ("cari_oran", "Cari Oran", "ratio"),
    "ozkaynak_orani": ("ozkaynak_orani", "Ozkaynak Orani", "percent"),
    "roa": ("roa", "ROA", "percent"),
    "roe": ("roe", "ROE", "percent"),
    "satis_buyume": ("satis_buyume", "Net Satis Buyumesi (CAGR)", "percent"),
}


def compare_companies(metric, companies=None, period=None):
    """Ayni metrigi birden fazla sirket icin karsilastirir ve buyukten kucuge siralar."""

    metric_key = normalize(metric).replace(" ", "_")

    synonyms = {
        "satis": "net_satis",
        "ciro": "net_satis",
        "hasilat": "net_satis",
        "kar": "net_kar",
        "donem_kari": "net_kar",
        "varlik": "toplam_varlik",
        "aktif": "toplam_varlik",
        "favok_vekili": "favok",
        "ebitda": "favok",
        "buyume": "satis_buyume",
    }

    metric_key = synonyms.get(metric_key, metric_key)

    if metric_key not in COMPARE_METRICS:
        raise ValueError(
            f"Gecersiz metrik: {metric}. Gecerli metrikler: "
            f"{', '.join(sorted(COMPARE_METRICS))}"
        )

    field, label, kind = COMPARE_METRICS[metric_key]

    codes = [resolve_company(name) for name in companies] if companies else sorted(load_companies())

    rows = []

    for code in codes:
        record = load_companies()[code]
        periods = [f"{y}/{m:02d}" for y, m in record["donemler"]]
        full_periods = [p for p in periods if _is_full_year(p)]
        target = period or (full_periods[-1] if full_periods else periods[-1])

        if field == "satis_buyume":
            value = _cagr(_net_satis(record))
            target = f"{full_periods[0]} - {full_periods[-1]}" if full_periods else target
        elif kind in {"percent", "ratio"}:
            if target not in periods:
                continue
            value = compute_ratios(code, target).get(field)
        elif field == "ozkaynak":
            value = _ozkaynak(record).get(target)
        elif field == "net_satis":
            value = _net_satis(record).get(target)
        else:
            value = record["kalemler"].get(field, {}).get(target)

        if value is None:
            continue

        if kind == "money":
            display = _money(value)
        elif kind == "percent":
            display = _pct(value)
        else:
            display = _ratio(value)

        rows.append(
            {
                "kod": code,
                "sirket": record["unvan"],
                "donem": target,
                "deger": round(value, 2),
                "gosterim": display,
            }
        )

    rows.sort(key=lambda row: row["deger"], reverse=True)

    for rank, row in enumerate(rows, start=1):
        row["sira"] = rank

    return {
        "metrik": label,
        "karsilastirma": rows,
        "kapsam_disi": [code for code in codes if code not in {row["kod"] for row in rows}],
    }


if __name__ == "__main__":

    print("=== KAYITLI SIRKETLER ===")

    for item in list_companies()["sirketler"]:
        print(f"- {item['kod']}: {item['unvan']} | {item['donem']}")

    for item in list_companies()["sirketler"]:
        analiz = financial_analysis(item["kod"])
        print(f"\n=== {analiz['kod']} - {analiz['unvan']} ===")
        print(f"Son tam yil: {analiz['son_tam_yil']} | Son donem: {analiz['son_donem']}")

        for key, value in analiz["ozet_finansallar"].items():
            print(f"  {key}: {value}")

        print(f"  Sonuc: {analiz['degerlendirme']['sonuc']}")

        for bulgu in analiz["degerlendirme"]["bulgular"]:
            print(f"  * {bulgu}")

        for risk in analiz["degerlendirme"]["riskler"]:
            print(f"  ! {risk}")

    print("\n=== KARSILASTIRMA: NET KAR MARJI ===")

    for row in compare_companies("net_marj")["karsilastirma"]:
        print(f"  {row['sira']}. {row['kod']}: {row['gosterim']} ({row['donem']})")
