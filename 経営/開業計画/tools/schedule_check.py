"""診療時間割の成立判定（標準ケース）

使い方: python3 schedule_check.py
PARAMS の分数・人数を実測値に置き換えて再実行する。
判定: 稼働率 ≤80% 成立 / 80〜90% 逼迫（待ち時間が急増） / >90% 不成立
ピーク判定: 午前開始90分に1日の PEAK_SHARE が集中した場合の稼働率
"""

PARAMS = {
    # 診療枠（1日）
    "day_min": 420,            # 9:00-12:30 + 15:00-18:30
    "days_per_month": 22,
    "peak_window_min": 90,     # 開始直後の混雑帯
    "peak_share": 0.30,        # その90分に来る患者の割合

    # 整形外科医（1人）
    "ortho_patients": 70,      # 医師診察/日（リハ来院で医師が診る分を含む）
    "ortho_new_ratio": 0.10,
    "ortho_new_min": 10,
    "ortho_revisit_min": 3.5,
    "ortho_injection_n": 20,   # 関節注射・ブロック等/日
    "ortho_injection_min": 3,
    "ortho_minor_surgery_n": 0,  # 外来小手術（WALANT）/日
    "ortho_minor_surgery_min": 30,
    "ortho_doc_overhead": 0.10,  # 記載・読影・電話・指示の上乗せ率

    # 皮膚科医（1人）
    "derm_patients": 55,
    "derm_new_ratio": 0.15,
    "derm_new_min": 8,
    "derm_revisit_min": 4,
    "derm_procedure_ratio": 0.30,   # 液体窒素・処置の割合
    "derm_procedure_min": 2,
    "derm_surgery_n": 1,            # 皮膚小手術/日
    "derm_surgery_min": 20,
    "beauty_per_month": 50,
    "beauty_min": 25,               # カウンセリング＋施術（医師時間）
    "derm_doc_overhead": 0.10,

    # PT
    "pt_n": 3,
    "pt_units_per_month": 1122,
    "unit_min": 20,
    "pt_nondirect_min": 60,    # 記録・カンファ・準備（1人/日）
    "pt_work_min": 480,        # PTの実働（8時間勤務、休憩除く）。診療時間より長く取れる
    "pt_units_cap_day": 18,    # 1人1日の標準上限（24単位が上限）

    # 放射線技師
    "xray_n": 25,
    "xray_min": 6,
    "rt_n": 1,

    # 看護師（両科の介助・処置・注射準備・美容介助）
    "nurse_n": 2,
    "nurse_task_min_per_visit": 3.0,   # 医師診察1件あたりの看護作業
    "nurse_surgery_assist_factor": 1.0,  # 手術・美容は医師時間と同じだけ付く

    # 受付・事務（受付・会計・電話・レセプト）
    "clerk_n": 3,
    "clerk_min_per_visit": 3.0,   # 受付＋会計（医師診察・リハのみ来院とも）
    "rehab_only_visits": 0,       # 医師を通らないリハ来院/日（0＝全員医師を通る想定）
    "clerk_admin_min": 90,        # 1人/日の電話・レセプト・雑務
}


def check(p):
    d = p["day_min"]
    beauty_day = p["beauty_per_month"] / p["days_per_month"]
    rows = []

    o_new = p["ortho_patients"] * p["ortho_new_ratio"]
    o_rev = p["ortho_patients"] - o_new
    ortho = (o_new * p["ortho_new_min"] + o_rev * p["ortho_revisit_min"]
             + p["ortho_injection_n"] * p["ortho_injection_min"]
             + p["ortho_minor_surgery_n"] * p["ortho_minor_surgery_min"]) * (1 + p["ortho_doc_overhead"])
    rows.append(("整形外科医", ortho, d, (o_new * p["ortho_new_min"] + o_rev * p["ortho_revisit_min"]) * (1 + p["ortho_doc_overhead"])))

    k_new = p["derm_patients"] * p["derm_new_ratio"]
    k_rev = p["derm_patients"] - k_new
    derm_visits = (k_new * p["derm_new_min"] + k_rev * p["derm_revisit_min"]
                   + p["derm_patients"] * p["derm_procedure_ratio"] * p["derm_procedure_min"])
    derm = (derm_visits + p["derm_surgery_n"] * p["derm_surgery_min"]
            + beauty_day * p["beauty_min"]) * (1 + p["derm_doc_overhead"])
    rows.append(("皮膚科医", derm, d, derm_visits * (1 + p["derm_doc_overhead"])))

    units_day = p["pt_units_per_month"] / p["days_per_month"]
    per_pt_units = units_day / p["pt_n"]
    pt = units_day * p["unit_min"] + p["pt_nondirect_min"] * p["pt_n"]
    rows.append((f"PT（{p['pt_n']}人・1人{per_pt_units:.1f}単位/日）", pt, p["pt_work_min"] * p["pt_n"], None))

    rt = p["xray_n"] * p["xray_min"]
    rows.append(("放射線技師", rt, d * p["rt_n"], None))

    doc_visits = p["ortho_patients"] + p["derm_patients"]
    nurse = (doc_visits * p["nurse_task_min_per_visit"]
             + (p["ortho_minor_surgery_n"] * p["ortho_minor_surgery_min"]
                + p["derm_surgery_n"] * p["derm_surgery_min"]
                + beauty_day * p["beauty_min"]) * p["nurse_surgery_assist_factor"])
    rows.append(("看護師", nurse, d * p["nurse_n"], None))

    visits = doc_visits + p["rehab_only_visits"]
    clerk = visits * p["clerk_min_per_visit"] + p["clerk_admin_min"] * p["clerk_n"]
    rows.append(("受付・事務", clerk, d * p["clerk_n"], visits * p["clerk_min_per_visit"]))

    print("| 資源 | 必要分/日 | 使える分/日 | 稼働率 | 判定 | ピーク稼働率 | ピーク判定 |")
    print("|---|---:|---:|---:|---|---:|---|")
    for name, need, cap, patient_driven in rows:
        u = need / cap
        peak = None
        if patient_driven is not None:
            share_cap = p["peak_window_min"] * (cap / d)
            peak = patient_driven * p["peak_share"] / share_cap
        print(f"| {name} | {need:,.0f} | {cap:,.0f} | {u:.0%} | {judge(u)} | "
              f"{'' if peak is None else f'{peak:.0%}'} | {'' if peak is None else judge(peak)} |")
    if per_pt_units > p["pt_units_cap_day"]:
        print(f"\n⚠ PT 1人{per_pt_units:.1f}単位/日は標準上限{p['pt_units_cap_day']}単位を超える")


def doctor_util(p, dept):
    d = p["day_min"]
    if dept == "ortho":
        n = p["ortho_patients"]; new = n * p["ortho_new_ratio"]
        m = (new * p["ortho_new_min"] + (n - new) * p["ortho_revisit_min"]
             + p["ortho_injection_n"] * p["ortho_injection_min"]
             + p["ortho_minor_surgery_n"] * p["ortho_minor_surgery_min"]) * (1 + p["ortho_doc_overhead"])
    else:
        n = p["derm_patients"]; new = n * p["derm_new_ratio"]
        m = (new * p["derm_new_min"] + (n - new) * p["derm_revisit_min"]
             + n * p["derm_procedure_ratio"] * p["derm_procedure_min"]
             + p["derm_surgery_n"] * p["derm_surgery_min"]
             + p["beauty_per_month"] / p["days_per_month"] * p["beauty_min"]) * (1 + p["derm_doc_overhead"])
    return m / d


def sensitivity(p):
    print("\n### 感応度：医師の稼働率（再診分数 × 記載負担）\n")
    print("記載負担10%＝医師が自分で記載、0%＝医療クラーク（シュライバー）が記載を代行\n")
    for dept, key, label, vals in (("ortho", "ortho_revisit_min", "整形 再診", (2.5, 3.0, 3.5, 4.0)),
                                   ("derm", "derm_revisit_min", "皮膚科 再診", (3.0, 3.5, 4.0))):
        ov = f"{dept}_doc_overhead"
        print(f"| {label}（分） | 記載負担10% | 記載負担0% |")
        print("|---:|---:|---:|")
        for v in vals:
            a = doctor_util({**p, key: v, ov: 0.10}, dept)
            b = doctor_util({**p, key: v, ov: 0.0}, dept)
            print(f"| {v} | {a:.0%} {judge(a)} | {b:.0%} {judge(b)} |")
        print()
    print("| 皮膚科 美容/月 | 稼働率（再診3.5分・クラークあり） |")
    print("|---:|---:|")
    for bm in (25, 50, 90):
        u = doctor_util({**p, "derm_revisit_min": 3.5, "derm_doc_overhead": 0.0, "beauty_per_month": bm}, "derm")
        print(f"| {bm} | {u:.0%} {judge(u)} |")


def judge(u):
    return "成立" if u <= 0.80 else "逼迫" if u <= 0.90 else "**不成立**"


if __name__ == "__main__":
    check(PARAMS)
    sensitivity(PARAMS)
