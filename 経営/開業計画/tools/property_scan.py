"""日経メディカル開業サポートの区別の物件一覧を取得し、駅名と面積で絞り込む。

使い方: python3 tools/property_scan.py [作業フォルダ]
east_area_competitor_research.md §9 の表の元データ。掲載情報の集計で、空き状況は確認していない。
"""
import html
import json
import math
import os
import re
import subprocess
import sys
import time

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"
BASE = "https://nm-kaigyo.nikkeihr.co.jp"
WARDS = ["koto", "sumida", "arakawa", "adachi", "edogawa"]
STATIONS = ["東陽町", "南砂町", "南千住", "北千住", "曳舟", "東向島"]
KEYS = ["物件タイプ", "募集科目", "所在地", "最寄駅", "現状", "所在階", "面積", "賃料", "月額賃料合計"]
STOP = ["地図を見る", "建物構造", "敷金/保証金", "礼金", "共益費／管理費", "契約期間", "償却／更新料", "地図", "問い合わせ"]


def curl(url, data=None):
    cmd = ["curl", "-sL", "-b", "jar.txt", "-c", "jar.txt", "-A", UA, url]
    for k, v in (data or {}).items():
        cmd += ["--data-urlencode", f"{k}={v}"]
    return subprocess.run(cmd, capture_output=True).stdout.decode("utf-8", "ignore")


def text(t):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", "\n", t))


def list_ids(ward):
    t = curl(f"{BASE}/property/tokyo/designated_{ward}/")
    hidden = {}
    for tag in re.findall(r'<input[^>]*type="hidden"[^>]*>', t):
        n = re.search(r'name="([^"]*)"', tag)
        v = re.search(r'value="([^"]*)"', tag)
        if n:
            hidden[n.group(1)] = html.unescape(v.group(1)) if v else ""
    # 3番目の「N件」がその区の掲載件数
    total = int(re.findall(r"([\d,]+)\s*件", re.sub(r"<[^>]+>", "", t))[2].replace(",", ""))
    ids = set(re.findall(r'href="/property/(\d+)/"', t))
    for page in range(2, math.ceil(total / 10) + 1):
        tt = curl(f"{BASE}/property/list/", dict(hidden, hdnActionName="changePage", hdnPage=page))
        ids |= set(re.findall(r'href="/property/(\d+)/"', tt))
        time.sleep(1)
    return sorted(ids), total


def detail(pid, ward):
    t = curl(f"{BASE}/property/{pid}/")
    time.sleep(0.7)
    b = text(t)
    lines = [x.strip() for x in b.split("\n") if x.strip()]
    start = lines.index("クリニック開業物件情報") if "クリニック開業物件情報" in lines else 0
    seg = lines[start:]
    r = {"id": pid, "ward": ward}
    m = re.search(r"<title>(.*?)</title>", t, re.S)
    r["title"] = html.unescape(m.group(1)).split("｜")[0].strip() if m else ""
    upd = re.findall(r"更新日：([\d/]+)\s*([^\n]*)", b[: b.find("クリニック開業物件情報")])
    r["upd"], r["co"] = upd[-1] if upd else ("", "")
    for k in KEYS:
        if k in seg:
            j = seg.index(k)
            vals = []
            for x in seg[j + 1 : j + 4]:
                if x in KEYS or x in STOP:
                    break
                vals.append(x)
            r[k] = " ".join(vals)
    r["st"] = re.sub(r"（[^）]*）", "", r.get("最寄駅", "")).replace(" PR", "")
    a = re.search(r"([\d.]+)坪(?:～([\d.]+)坪)?", r.get("面積", ""))
    r["tsubo"] = float(a.group(2) or a.group(1)) if a else 0
    return r


def main():
    os.chdir(sys.argv[1] if len(sys.argv) > 1 else ".")
    props = []
    for w in WARDS:
        ids, total = list_ids(w)
        print(w, total, len(ids))
        props += [detail(i, w) for i in ids]
    json.dump(props, open("props.json", "w"), ensure_ascii=False, indent=1)
    for r in props:
        if any(s in r["st"] for s in STATIONS) or r["tsubo"] >= 60:
            print(r["id"], r["ward"], r["title"][:40], r["st"][:40], r.get("面積", "").split(" (")[0],
                  r.get("現状", ""), r.get("所在階", ""), r.get("賃料", "")[:22], r["upd"], r["co"], sep=" | ")


if __name__ == "__main__":
    main()
