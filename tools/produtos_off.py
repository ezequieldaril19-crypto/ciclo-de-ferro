# Monta data/produtos.json a partir das linhas do Brasil do export do Open Food Facts (ODbL)
# Uso: baixe o export (static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz), filtre as linhas com en:brazil e rode:
#   python3 tools/produtos_off.py br.tsv data/produtos.json AAAA-MM-DD   (e troque a data em PROD_URL no index.html)
import csv, sys, json, re, unicodedata
csv.field_size_limit(10**8)
src, out = sys.argv[1], sys.argv[2]
def num(x):
    try:
        v = float(x)
        return v if v == v else None
    except: return None
def nrm(s): return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
def fix_caps(s, title=False):
    letters = [ch for ch in s if ch.isalpha()]
    if len(letters) >= 4 and sum(ch.isupper() for ch in letters) / len(letters) > 0.8:
        s = s.lower()
        s = s.title() if title else s[:1].upper() + s[1:]
        s = re.sub(r"\b(De|Da|Do|Das|Dos|E|Com|Sem|Em|Para)\b", lambda m: m.group(0).lower(), s) if title else s
    return s
def clean_name(s):
    s = re.sub(r"\s+", " ", (s or "").replace(" ", " ")).strip(" -–,.;")
    parts = [x.strip() for x in s.split(" - ")]  # "Danone - Danone - Danone" vira "Danone"
    s = " - ".join(x for i, x in enumerate(parts) if x and x.lower() not in [y.lower() for y in parts[:i]])
    if len(s) < 3 or not re.search(r"[A-Za-zÀ-ÿ]{3}", s): return None
    return fix_caps(s)[:70].strip()
# Produto importado com nome em espanhol, francês ou inglês (muitos são de quem escaneou viajando): fica fora
# palavras que só existem em português (de, arroz, carne, chocolate etc. também são espanhol e não contam)
PT = set("com sem do da dos das pao queijo biscoito bolacha leite acucar feijao frango manteiga farinha suco iogurte molho recheado recheio castanha amendoim geleia bebida torrada tempero oleo macarrao bolo sabor morango uva abacaxi coco".split())
FOREIGN = set("con y sin leche galleta galletas manzana fresa frambuesa helado azucar queso pan jugo durazno naranja limon mantequilla salsa arandano platano pina pollo maiz trigo dulce molida vacuno porotos salvaje rojos rojo sabores et au aux avec sans lait fromage chocolat fraise pomme poulet sucre beurre the and with of flavor flavored chicken cheese milk sugar free cookies peanut butter strawberry".split())
def foreign(name, bc, scans):
    if bc.startswith(("789", "790", "2")): return False
    low = name.lower(); w = re.findall(r"[a-z]+", nrm(name))
    pt = sum(x in PT for x in w) + (1 if re.search(r"[ãõç]", low) else 0)
    fo = sum(x in FOREIGN for x in w) + (1 if re.search(r"[ñ¿¡èëîïûœ]|\b(l'|d')", low) else 0)
    if fo and fo >= pt: return True
    return not pt and scans < 20  # importado sem nada em português: só os bem conhecidos (Red Bull, Kinder...)
PACK = re.compile(r"(\s+(pacote|caixa|cx|frasco|garrafa|lata|pote|sach[eê]|vidro|squeeze|embalagem|pet|bandeja|pouch|tubo|saco|refil|unidade|un))*\s+\d+(?:[.,]\d+)?\s?(g|gr|grs|kg|ml|l|lt|litros?)\b\.?$", re.I)
def tidy(name, brand):
    n = PACK.sub("", name).strip(" -–,.;")
    if brand and len(n) > len(brand) + 3 and nrm(n).endswith(" " + nrm(brand)): n = n[: -len(brand)].strip(" -–,.;")
    return n if len(n) >= 3 else name
rows = keep = 0; drop = {}
best = {}
with open(src, encoding="utf-8", errors="replace") as fh:
    rd = csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
    for r in rd:
        rows += 1
        if "en:brazil" not in (r.get("countries_tags") or ""): drop["fora do Brasil"] = drop.get("fora do Brasil", 0) + 1; continue
        name = clean_name(r.get("product_name") or r.get("generic_name"))
        if not name: drop["sem nome"] = drop.get("sem nome", 0) + 1; continue
        k = num(r.get("energy-kcal_100g"))
        if k is None:
            kj = num(r.get("energy_100g")); k = kj / 4.184 if kj is not None else None
        p, c, f = num(r.get("proteins_100g")), num(r.get("carbohydrates_100g")), num(r.get("fat_100g"))
        if None in (k, p, c, f): drop["tabela incompleta"] = drop.get("tabela incompleta", 0) + 1; continue
        alc = num(r.get("alcohol_100g")) or 0
        if not (0 <= p <= 100 and 0 <= c <= 100 and 0 <= f <= 100 and 0 <= k <= 900 and p + c + f <= 105):
            drop["valor impossível"] = drop.get("valor impossível", 0) + 1; continue
        calc = 4*p + 4*c + 9*f + 7*min(alc, 60)
        if (k > 20 and abs(k - calc) > max(30, 0.3*k)) or (k <= 20 and calc > 45):
            drop["kcal não bate com os macros"] = drop.get("kcal não bate com os macros", 0) + 1; continue
        fib = num(r.get("fiber_100g")); fib = round(fib, 1) if fib is not None and 0 <= fib <= 80 else None
        na = num(r.get("sodium_100g"))
        if na is None and num(r.get("salt_100g")) is not None: na = num(r.get("salt_100g")) / 2.5
        na = round(na * 1000) if na is not None and 0 <= na <= 40 else None
        por = num(r.get("serving_quantity")); por = round(por) if por and 1 <= por <= 1500 else None
        bc = re.sub(r"\D", "", r.get("code") or ""); bc = bc if 8 <= len(bc) <= 14 else ""
        brand = (r.get("brands") or "").split(",")[0].strip()
        brand = fix_caps(brand, True)[:32] if brand and len(brand) >= 2 else ""
        if not bc: drop["sem código de barras"] = drop.get("sem código de barras", 0) + 1; continue
        if foreign(name, bc, num(r.get("unique_scans_n")) or 0): drop["nome em outra língua"] = drop.get("nome em outra língua", 0) + 1; continue
        name = tidy(name, brand)
        scans = num(r.get("unique_scans_n")) or 0
        rec = [name, brand, round(k), round(p, 1), round(c, 1), round(f, 1), fib, na, bc, por, scans, []]
        key = (nrm(name), nrm(brand))  # mesmo nome e marca: fica o mais escaneado (o outro costuma ser erro de digitação)
        if key in best and best[key][10] >= scans: drop["duplicado"] = drop.get("duplicado", 0) + 1; best[key][11].append(bc); continue
        if key in best: drop["duplicado"] = drop.get("duplicado", 0) + 1; rec[11] = best[key][11] + [best[key][8]]  # o código do outro continua achando este
        best[key] = rec
seen = set(); uniq = []
for x in sorted(best.values(), key=lambda x: (-x[10], x[0])):
    if x[8] in seen: drop["duplicado"] = drop.get("duplicado", 0) + 1; continue
    seen.add(x[8]); uniq.append(x)
items = uniq
# "Nestle" e "Nestlé": a marca fica com a grafia mais usada
from collections import Counter
spell = {}
for x in items:
    if x[1]: spell.setdefault(nrm(x[1]).replace(" ", ""), Counter())[x[1]] += 1
for x in items:
    if x[1]: x[1] = spell[nrm(x[1]).replace(" ", "")].most_common(1)[0][0]
brands = sorted({x[1] for x in items if x[1]}, key=nrm)
bi = {b: i + 1 for i, b in enumerate(brands)}
data = {"v": 1, "src": "Open Food Facts (openfoodfacts.org), licença ODbL", "date": sys.argv[3] if len(sys.argv) > 3 else "",
        "b": [""] + brands,
        "f": [[x[0], bi.get(x[1], 0), x[2], x[3], x[4], x[5], x[6], x[7], x[8], x[9]] + ([" ".join(b for b in x[11] if b != x[8])] if x[11] else []) for x in items]}
json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"linhas lidas: {rows} | produtos na base: {len(items)} | marcas: {len(brands)}")
print("descartados:", json.dumps(drop, ensure_ascii=False))
