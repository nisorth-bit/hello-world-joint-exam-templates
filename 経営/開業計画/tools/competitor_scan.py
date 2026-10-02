#!/usr/bin/env python3
"""候補エリアの競合調査（整形外科・皮膚科）。病院なびの区別一覧から診療所の名称・座標・標榜科を集め、
区別の密度と、候補駅から500m・1km以内の件数を出す。

使い方:
  python3 tools/competitor_scan.py fetch  <作業フォルダ>   # 一覧と人口表を取得（数分かかる）
  python3 tools/competitor_scan.py report <作業フォルダ>   # Markdownの表を出力
  python3 tools/competitor_scan.py commute <作業フォルダ>  # 四谷から各駅への車の所要時間（推計）
取得データはリポジトリに置かない（作業フォルダは /tmp など）。

分類の決め方（粗い近似）:
  整形主 = 名称に「整形」を含む、または標榜科の先頭が整形外科（病院は除く）
  皮膚主 = 名称に皮膚・皮フ・スキン等を含む、または標榜科の先頭が皮膚科（病院は除く）
  リハ標榜 = 標榜科にリハビリテーション科がある（PTの人数・施設基準は分からない）
"""
import csv, io, json, math, re, subprocess, sys, time
from pathlib import Path

WARDS = {  # 病院なびのURL名: 区名
    "kotoku": "江東区", "sumidaku": "墨田区", "arakawaku": "荒川区",
    "edogawaku": "江戸川区", "adachiku": "足立区", "katsushikaku": "葛飾区",
    "taitoku": "台東区", "chuuoku": "中央区", "bunkyoku": "文京区", "minatoku": "港区", "shibuyaku": "渋谷区", "shinagawaku": "品川区",
    "meguroku": "目黒区", "setagayaku": "世田谷区", "nakanoku": "中野区", "suginamiku": "杉並区",
    "nerimaku": "練馬区", "itabashiku": "板橋区", "kitaku": "北区",
}
OUTSIDE = ["江東区", "墨田区", "荒川区", "江戸川区", "足立区", "葛飾区"]  # 外来医師過多区域の候補外
CODES = {"013": "整形外科", "021": "皮膚科"}
STATIONS = {  # 駅のおおよその座標と、候補外/候補内
    "豊洲": (35.6549, 139.7963, "候補外"), "門前仲町": (35.6718, 139.7960, "候補外"),
    "清澄白河": (35.6822, 139.7990, "候補外"), "木場": (35.6694, 139.8068, "候補外"),
    "東陽町": (35.6696, 139.8176, "候補外"), "住吉": (35.6893, 139.8155, "候補外"),
    "亀戸": (35.6974, 139.8263, "候補外"), "錦糸町": (35.6969, 139.8139, "候補外"),
    "押上": (35.7104, 139.8134, "候補外"), "南千住": (35.7326, 139.7990, "候補外"),
    "町屋": (35.7425, 139.7812, "候補外"), "日暮里": (35.7278, 139.7708, "候補外"),
    "北千住": (35.7497, 139.8049, "候補外"), "綾瀬": (35.7622, 139.8250, "候補外"),
    "亀有": (35.7665, 139.8477, "候補外"), "金町": (35.7697, 139.8704, "候補外"),
    "新小岩": (35.7170, 139.8580, "候補外"), "船堀": (35.6838, 139.8640, "候補外"),
    "西葛西": (35.6646, 139.8590, "候補外"), "葛西": (35.6636, 139.8726, "候補外"),
    "中野": (35.7056, 139.6657, "候補内"), "荻窪": (35.7046, 139.6201, "候補内"),
    "練馬": (35.7379, 139.6540, "候補内"), "大山": (35.7484, 139.7025, "候補内"),
    "赤羽": (35.7778, 139.7209, "候補内"), "学芸大学": (35.6287, 139.6853, "候補内"),
    "三軒茶屋": (35.6436, 139.6710, "候補内"), "白金台": (35.6379, 139.7262, "候補内"),
    "広尾": (35.6522, 139.7222, "候補内"),
}
ORIGIN = (35.6860, 139.7302)  # 四谷駅
CONGESTED_KMH = 15.0  # 区部の混雑時平均旅行速度（平成27年度道路交通センサス、東京都建設局）
POP_URL = "https://www.toukei.metro.tokyo.lg.jp/juukiy/jy26rv0200.csv"  # 住民基本台帳 令和8年1月1日
AGE_URL = "https://www.toukei.metro.tokyo.lg.jp/juukiy/jy26rv1000.csv"  # 平均年齢


def curl(url):
    r = subprocess.run(["curl", "-sL", "-m", "40", "-A", "Mozilla/5.0", url], capture_output=True)
    return r.stdout


def fetch(work):
    f = work / "clinics.json"
    out = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    done = {x["ward"] for x in out}
    for w in WARDS:
        if w in done:  # 取得済みの区は飛ばす（取り直すときは clinics.json を消す）
            continue
        for c in CODES:
            p = 1
            while p <= 40:
                u = f"https://byoinnavi.jp/tokyo/{w}/{c}" + (f"?p={p}" if p > 1 else "")
                t = curl(u).decode("utf-8", "ignore")
                n = 0
                for m in re.finditer(r'<script type="application/ld\+json">(\{.*?\})</script>', t, re.S):
                    if "MedicalOrganization" not in m.group(1):
                        continue
                    try:
                        d = json.loads(m.group(1))
                    except ValueError:
                        continue
                    if d.get("@type") != "MedicalOrganization" or "location" not in d:
                        continue
                    cid = re.findall(r'href="/clinic/(\d+)"', t[: m.start()])
                    a = d["address"]
                    out.append({
                        "ward": w, "code": c, "id": cid[-1] if cid else None, "name": d["name"],
                        "lat": d["location"]["geo"]["latitude"], "lon": d["location"]["geo"]["longitude"],
                        "addr": a.get("addressLocality", "") + a.get("streetAddress", ""),
                        "spec": d.get("medicalSpecialty", []),
                    })
                    n += 1
                print(w, c, p, n, file=sys.stderr)
                if n < 15:
                    break
                p += 1
                time.sleep(0.3)
    (work / "clinics.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    (work / "pop.csv").write_bytes(curl(POP_URL))
    (work / "age.csv").write_bytes(curl(AGE_URL))


def is_hosp(x):
    return bool(re.search(r"病院|医療センター", x["name"]))


def ortho_main(x):
    return x["code"] == "013" and not is_hosp(x) and (
        "整形" in x["name"] or (x["spec"] and x["spec"][0] == "整形外科"))


def derm_main(x):
    return x["code"] == "021" and not is_hosp(x) and bool(
        re.search(r"皮膚|皮フ|皮ふ|ひふ|ヒフ|スキン", x["name"]) or (x["spec"] and x["spec"][0] == "皮膚科"))


def reha(x):
    return any("リハビリ" in s for s in x["spec"])


def dist(a, b, c, e):
    return math.hypot((a - c) * 111000, (b - e) * 111000 * math.cos(math.radians(a)))


def table(path, col):
    rows = list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8-sig"))))
    i = rows[0].index(col)
    return {r[2]: r[i] for r in rows[1:] if len(r) > i}


def report(work):
    seen = {}
    for x in json.loads((work / "clinics.json").read_text(encoding="utf-8")):
        if x["addr"].startswith(WARDS[x["ward"]]):  # 重複と区外の混入を除く
            seen[(x["id"], x["code"])] = x
    d = list(seen.values())
    pop = table(work / "pop.csv", "令和8／人口総数／総数(人)")
    age = table(work / "age.csv", "令和8年／総数(歳)")

    print("| 区 | 規制 | 人口 | 平均年齢 | 整形標榜 | 整形主 | うちリハ標榜 | 整形主1件あたり人口 | 皮膚標榜 | 皮膚主 | 皮膚主1件あたり人口 |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for w, n in WARDS.items():
        o = [x for x in d if x["ward"] == w and x["code"] == "013"]
        s = [x for x in d if x["ward"] == w and x["code"] == "021"]
        om = [x for x in o if ortho_main(x)]
        sm = [x for x in s if derm_main(x)]
        p = int(pop[n])
        zone = "候補外" if n in OUTSIDE else "候補内"
        print(f"| {n} | {zone} | {p:,} | {age[n]} | {len(o)} | {len(om)} | {sum(map(reha, om))} | "
              f"{round(p / len(om), -2):,.0f} | {len(s)} | {len(sm)} | {round(p / len(sm), -2):,.0f} |")

    print()
    print("| 駅 | 規制 | 整形主 500m | 整形主 1km | うちリハ標榜 1km | 皮膚主 500m | 皮膚主 1km | 最寄りの掲載院まで |")
    print("|---|---|---:|---:|---:|---:|---:|---:|")
    near = {}
    for n, (la, lo, zone) in STATIONS.items():
        k = lambda x, la=la, lo=lo: dist(la, lo, x["lat"], x["lon"])
        o1 = sorted([x for x in d if ortho_main(x) and k(x) <= 1000], key=k)
        s1 = sorted([x for x in d if derm_main(x) and k(x) <= 1000], key=k)
        near[n] = (o1, s1, k)
        print(f"| {n} | {zone} | {sum(k(x) <= 500 for x in o1)} | {len(o1)} | {sum(map(reha, o1))} | "
              f"{sum(k(x) <= 500 for x in s1)} | {len(s1)} | {round(min(map(k, d)), -1):.0f}m |")

    print()
    for n, (o1, s1, k) in near.items():
        print(f"- **{n}**")
        print("  - 整形：" + ("、".join(f"{x['name']}（{round(k(x), -1):.0f}m{'・リハ' if reha(x) else ''}）" for x in o1) or "なし"))
        print("  - 皮膚：" + ("、".join(f"{x['name']}（{round(k(x), -1):.0f}m）" for x in s1) or "なし"))


def commute(work):
    """渋滞なし（OSRMの経路検索）と、同じ経路距離を混雑時の平均速度で走った場合の2つを出す。"""
    names = list(STATIONS)
    pts = [ORIGIN] + [STATIONS[n][:2] for n in names]
    coords = ";".join(f"{lo},{la}" for la, lo in pts)
    base = f"https://router.project-osrm.org/table/v1/driving/{coords}?annotations=duration,distance"
    go = json.loads(curl(base + "&sources=0"))
    back = json.loads(curl(base + "&destinations=0"))
    print("| 駅 | 規制 | 経路距離（往/復） | 渋滞なし（往/復） | 混雑時の推計（往/復） |")
    print("|---|---|---:|---:|---:|")
    for i, n in enumerate(names, 1):
        d1, d2 = go["distances"][0][i] / 1000, back["distances"][i][0] / 1000
        t1, t2 = go["durations"][0][i] / 60, back["durations"][i][0] / 60
        c1, c2 = d1 / CONGESTED_KMH * 60, d2 / CONGESTED_KMH * 60
        print(f"| {n} | {STATIONS[n][2]} | {d1:.1f}/{d2:.1f}km | {t1:.0f}/{t2:.0f}分 | {c1:.0f}/{c2:.0f}分 |")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("fetch", "report", "commute"):
        sys.exit(__doc__)
    work = Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    {"fetch": fetch, "report": report, "commute": commute}[sys.argv[1]](work)
