"""開業計画 36か月資金繰りモデル（1.35億案）

使い方: python3 cf_model.py > ../clinic_plan_2026_cf_appendix.md
前提は clinic_plan_2026.md §3〜§5 と同一。数値を変えたら本文も更新すること。
単位: 万円
"""

R = 0.025 / 12          # 年2.5%
LOAN = {"設備": (8000, 180), "運転": (3500, 120)}  # 元金, 総回数（据置含む）
CASH0 = 4000            # 開院時利用可能現金
DEP = 65                # 減価償却（月）
RENEW = 10              # 更新資金留保（月）
TAX = 0.30              # 正の税引前利益への単純留保
FIXED_BASE = 970        # 医師会社負担350＋代診25を含む
DOCTOR_MARKET = 350
EARLY_CUT = 52          # 1〜3か月目の看護・事務段階採用

CASES = {
    "標準": dict(ins=1108.1, self_pay=115.0, var=99.8),
    "保守": dict(ins=676.9, self_pay=45.5, var=52.4),
}
RAMP = {
    "従来": [.35, .45, .55, .65, .75, .80, .85, .90, .95, 1, 1, 1],
    "遅い": [.25 + .05 * i for i in range(12)] + [.80 + .02 * i for i in range(1, 11)],
}


def pmt(principal, n):
    return principal * R / (1 - (1 + R) ** -n)


def ramp(kind, t):
    seq = RAMP[kind]
    return seq[t - 1] if t <= len(seq) else 1.0


def run(case, doctor, kind, grace=12, carry=False, cash0=CASH0, months=36):
    c = CASES[case]
    total = c["ins"] + c["self_pay"]
    vr = c["var"] / total
    pay = {k: pmt(p, n - grace) for k, (p, n) in LOAN.items()}
    bal = {k: float(p) for k, (p, _) in LOAN.items()}
    cash, ins_hist, loss, rows = cash0, [], 0.0, []
    for t in range(1, months + 1):
        k = ramp(kind, t)
        ins, sp = c["ins"] * k, c["self_pay"] * k
        rev = ins + sp
        ins_hist.append(ins)
        receipt = 0.25 * ins + sp + (0.75 * ins_hist[t - 3] if t >= 3 else 0)
        d = doctor(t) if callable(doctor) else doctor
        fixed = FIXED_BASE - DOCTOR_MARKET + d - (EARLY_CUT if t <= 3 else 0)
        interest = sum(bal[x] * R for x in bal)
        principal = 0.0
        if t > grace:
            for x in bal:
                p = pay[x] - bal[x] * R
                bal[x] -= p
                principal += p
        pretax = rev - rev * vr - fixed - DEP - interest
        if carry:
            if pretax < 0:
                loss, tax = loss - pretax, 0.0
            else:
                used = min(loss, pretax)
                loss -= used
                tax = TAX * (pretax - used)
        else:
            tax = TAX * max(0.0, pretax)
        cf = receipt - rev * vr - fixed - interest - principal - tax - RENEW
        cash += cf
        rows.append((t, rev, receipt, rev * vr, fixed, interest, principal, tax, cf, cash, sum(bal.values())))
    return rows


def staged(y1, y2, y3=DOCTOR_MARKET):
    return lambda t: y1 if t <= 12 else y2 if t <= 24 else y3


SCENARIOS = [
    ("A 標準・市場350・従来立上げ", "標準", DOCTOR_MARKET, "従来", 12),
    ("B 標準・段階180→265→350・従来立上げ", "標準", staged(180, 265), "従来", 12),
    ("C 保守・会社負担70・従来立上げ", "保守", 70, "従来", 12),
    ("D 標準・市場350・遅い立上げ", "標準", DOCTOR_MARKET, "遅い", 12),
    ("E 標準・段階180→265→350・遅い立上げ", "標準", staged(180, 265), "遅い", 12),
    ("F 標準・段階100→180→350・遅い立上げ", "標準", staged(100, 180), "遅い", 12),
    ("G 標準・段階100→180→350・遅い立上げ・据置24か月", "標準", staged(100, 180), "遅い", 24),
]


def main():
    print("# 開業計画 36か月資金繰り付表（1.35億案）\n")
    print("`tools/cf_model.py` で生成。単位：万円。税は繰越欠損なしの単純留保（保守的）。")
    print("利用可能現金＝税留保・更新資金10万/月を控除後。負数は無対策では継続できないことを示す。\n")
    print("## 要約\n")
    print("| シナリオ | 3月 | 6月 | 12月 | 24月 | 36月 | 最低点 |")
    print("|---|---:|---:|---:|---:|---:|---|")
    for name, case, doc, kind, grace in SCENARIOS:
        rows = run(case, doc, kind, grace)
        at = {r[0]: r[9] for r in rows}
        low = min(rows, key=lambda r: r[9])
        print(f"| {name} | {at[3]:,.0f} | {at[6]:,.0f} | {at[12]:,.0f} | {at[24]:,.0f} | {at[36]:,.0f} | {low[0]}月 {low[9]:,.0f} |")
    for name, case, doc, kind, grace in SCENARIOS:
        print(f"\n## {name}\n")
        print("|月|売上|入金|変動費|固定費|利息|元金|税留保|月CF|利用可能現金|借入残|")
        print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for t, rev, rec, var, fx, i, p, tax, cf, cash, bal in run(case, doc, kind, grace):
            print(f"|{t}|{rev:,.1f}|{rec:,.1f}|{var:.1f}|{fx:.0f}|{i:.1f}|{p:.1f}|{tax:.1f}|{cf:,.1f}|{cash:,.0f}|{bal:,.0f}|")


if __name__ == "__main__":
    main()
