"""data/crowd_raw.json 과 data/odsay_raw.json 을 화면이 읽는 data/real.js 로 가공한다.

사용법:  python tools/build_data.py
API를 다시 부르지 않는다. 키도 필요 없다.
"""
import datetime
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# ── 혼잡도: 데모 장소 id → API 관광지명 ─────────────────────────
# kind: direct = 같은 장소, proxy = 바로 옆 장소의 값을 대신 씀
CROWD_MAP = {
    "haeundae":   ("해운대해수욕장", "direct"),
    "gwangalli":  ("광안리해수욕장", "direct"),
    "blueline":   ("청사포 다릿돌전망대", "proxy"),
    "yonggungsa": ("해동 용궁사(부산)", "direct"),
    "songjeong":  ("송정해수욕장", "direct"),
    "jagalchi":   ("부산 자갈치시장", "direct"),
    "gukje":      ("국제시장", "direct"),
    "huinnyeoul": ("영도 흰여울해안터널", "proxy"),
    "songdo":     ("부산 송도해상케이블카", "direct"),
    "taejongdae": ("태종대 (부산 국가지질공원)", "direct"),
    "dadaepo":    ("다대포해수욕장", "direct"),
    # 한산한 대안으로 제안하는 장소들
    "dakbatgol":  ("닥밭골 벽화마을", "direct"),
    "bupyeong":   ("부평시장(깡통시장)", "direct"),
    "yongdusan":  ("용두산공원", "direct"),
    "haegwangsa": ("해광사", "direct"),
    "osiria":     ("오시리아 해안산책로", "direct"),
    "millak":     ("민락수변공원", "direct"),
    "skybridge":  ("송도용궁구름다리", "direct"),
    "amisan":     ("아미산 전망대", "direct"),
    # 추가한 관광지
    "thebay":      ("더베이101", "direct"),
    "aquarium":    ("SEA LIFE 부산아쿠아리움", "direct"),
    "haeundaemkt": ("부산 해운대시장", "direct"),
    "igidae":      ("이기대 (부산 국가지질공원)", "direct"),
    "oryukdo":     ("오륙도 스카이워크", "direct"),
    "unpark":      ("재한유엔기념공원 (UN기념공원)", "direct"),
    "maritime":    ("국립해양박물관", "direct"),
    "jeoryeong":   ("절영해안산책로", "direct"),
    "songdobeach": ("부산 송도해수욕장", "direct"),
    "molundae":    ("몰운대 (부산 국가지질공원)", "direct"),
    "moca":        ("부산현대미술관", "direct"),
    "jangnim":     ("장림포구", "direct"),
    "fortysteps":  ("40계단 문화관광테마거리", "direct"),
    "lotteworld":  ("롯데월드 어드벤처 부산", "direct"),
    # 지도 범위를 넓히며 추가한 곳
    "beomeosa":    ("범어사(부산)", "direct"),
    "geumgang":    ("금강공원", "direct"),
    "dongnae":     ("동래읍성지", "direct"),
    "citizens":    ("부산시민공원", "direct"),
    "jeonpo":      ("전포카페거리", "direct"),
    "hwangnyeong": ("황령산 전망대", "direct"),
    "jukseong":    ("죽성성당(드림세트장)", "direct"),
    "ilgwang":     ("일광해수욕장", "direct"),
}
# API에 없는 장소는 같은 권역 장소들의 평균으로 어림한다
CROWD_EST = {"gamcheon": ["jagalchi", "gukje"]}


def build_crowd(raw=None):
    """raw: {구·군 코드: API 행 목록}. 주지 않으면 저장해 둔 data/crowd_raw.json 을 읽는다.
    서버(server.py)가 방금 받은 응답을 그대로 넘겨 같은 가공을 쓴다."""
    if raw is None:
        raw = json.loads((DATA / "crowd_raw.json").read_text(encoding="utf-8"))
    by_name = {}
    for rows in raw.values():
        for r in rows:
            iso = f"{r['baseYmd'][:4]}-{r['baseYmd'][4:6]}-{r['baseYmd'][6:]}"
            by_name.setdefault(r["tAtsNm"], {})[iso] = float(r["cnctrRate"])

    by_date, src = {}, {}
    for pid, (name, kind) in CROWD_MAP.items():
        by_date[pid] = by_name[name]
        src[pid] = {"name": name, "kind": kind}
    for pid, parts in CROWD_EST.items():
        days = set.intersection(*(set(by_date[p]) for p in parts))
        by_date[pid] = {d: sum(by_date[p][d] for p in parts) / len(parts) for d in days}
        src[pid] = {"name": " · ".join(CROWD_MAP[p][0] for p in parts) + " 평균", "kind": "est"}

    # 예측 범위(30일) 밖의 날짜는 요일 평균으로 대신한다. JS의 getDay() 순서(일=0)에 맞춘다.
    by_dow = {}
    for pid, days in by_date.items():
        buckets = [[] for _ in range(7)]
        for iso, v in days.items():
            y, m, d = map(int, iso.split("-"))
            buckets[(datetime.date(y, m, d).weekday() + 1) % 7].append(v)
        by_dow[pid] = [round(sum(b) / len(b)) for b in buckets]

    all_days = sorted({d for days in by_date.values() for d in days})
    return {
        "range": [all_days[0], all_days[-1]],
        "byDate": {pid: {d: round(v) for d, v in sorted(days.items())} for pid, days in by_date.items()},
        "byDow": by_dow,
        "src": src,
    }


# ── 경로: ODsay 응답 → 화면에 보여줄 한 줄 ───────────────────────
# 받은 구간을 화면의 어느 구간에 쓸지. 출발·도착이 걸어서 몇 분 거리인 구간은 함께 쓴다.
ROUTE_USE = {
    "H:gimhae>L:haeundae": [("H:gimhae", "L:haeundae")],
    "L:haeundae>gwangalli": [("L:haeundae", "gwangalli"), ("haeundae", "gwangalli")],
    "L:haeundae>yonggungsa": [("L:haeundae", "yonggungsa")],
    "yonggungsa>blueline@songjeong": [("yonggungsa", "blueline")],
    "L:haeundae>gamcheon": [("L:haeundae", "gamcheon")],
    "gamcheon>jagalchi": [("gamcheon", "jagalchi")],
    "jagalchi>huinnyeoul": [("jagalchi", "huinnyeoul"), ("gukje", "huinnyeoul")],
    "huinnyeoul>H:busan": [("huinnyeoul", "H:busan")],
    "gukje>H:busan": [("gukje", "H:busan"), ("jagalchi", "H:busan")],
    "L:haeundae>H:busan": [("L:haeundae", "H:busan")],
    "L:haeundae>jagalchi": [("L:haeundae", "jagalchi"), ("L:haeundae", "gukje")],
    "gukje>yonggungsa": [("gukje", "yonggungsa")],
    "blueline@mipo>huinnyeoul": [("blueline", "huinnyeoul")],
    "gamcheon>huinnyeoul": [("gamcheon", "huinnyeoul")],
}


def segments(path):
    """낮에 탈 수 없는 경로(심야 버스만 다니는 구간이 있는 경로)는 None."""
    segs = []
    for sp in path["subPath"]:
        t = sp["trafficType"]
        if t == 3:
            if sp.get("sectionTime", 0) >= 5:
                segs.append({"kind": "walk", "min": sp["sectionTime"]})
        elif t == 1:
            line = sp["lane"][0]["name"].replace("부산 ", "").replace("부산", "")
            segs.append({"kind": "subway", "line": line, "a": sp["startName"], "b": sp["endName"]})
        elif t == 2:
            lanes = [l for l in sp["lane"] if "심야" not in l["busNo"]][:3]
            if not lanes:
                return None
            seg = {"kind": "bus", "line": " · ".join(l["busNo"] for l in lanes), "a": sp["startName"], "b": sp["endName"]}
            # 실시간 도착 조회용: 타는 정류장 번호와 노선 번호 (부산 BIMS와 같은 번호 체계)
            if sp.get("startLocalStationID"):
                seg["stop"] = str(sp["startLocalStationID"])
                seg["lineIds"] = [str(l["busLocalBlID"]) for l in lanes if l.get("busLocalBlID")]
            segs.append(seg)
    return segs


def shape(path):
    """지도에 동선을 그릴 때 쓰는 좌표 목록 [경도, 위도]. 버스·지하철이 지나는 정류장을 잇는다."""
    pts = []
    for sp in path["subPath"]:
        for st in (sp.get("passStopList") or {}).get("stations", []):
            pts.append([round(float(st["x"]), 4), round(float(st["y"]), 4)])
    return pts


def station(name):
    return name if name.endswith("역") else name + "역"


def to_text(segs, reverse=False):
    out = []
    for s in (reversed(segs) if reverse else segs):
        if s["kind"] == "walk":
            out.append(f"도보 {s['min']}분")
            continue
        a, b = (s["b"], s["a"]) if reverse else (s["a"], s["b"])
        if s["kind"] == "subway":
            out.append(f"{s['line']} {station(a)} → {station(b)}")
        else:
            out.append(f"{s['line']}번 {a} → {b}")
    return " / ".join(out)


def build_routes():
    raw = json.loads((DATA / "odsay_raw.json").read_text(encoding="utf-8"))
    routes = {}
    for name, data in raw.items():
        paths = [p for p in data["result"]["path"] if segments(p) is not None]
        # 낮에 탈 수 있는 경로 중 가장 빠른 것, 같으면 환승이 적은 것
        best = min(paths, key=lambda p: (p["info"]["totalTime"],
                                         p["info"].get("busTransitCount", 0) + p["info"].get("subwayTransitCount", 0)))
        segs = segments(best)
        kinds = {s["kind"] for s in segs}
        mode = "mixed" if {"subway", "bus"} <= kinds else ("subway" if "subway" in kinds else "bus")
        minutes = best["info"]["totalTime"]
        # 화면이 언어에 맞춰 문장을 만들 수 있도록 구간을 구조 그대로 넘긴다
        # 돌아오는 방향은 길 건너편 정류장에서 타므로 정류장 번호를 알 수 없다 → 실시간 도착은 붙이지 않는다
        back = [
            {k: v for k, v in dict(s, a=s["b"], b=s["a"]).items() if k not in ("stop", "lineIds")} if s["kind"] != "walk" else s
            for s in reversed(segs)
        ]
        line = shape(best)
        for a, b in ROUTE_USE[name]:
            routes[f"{a}>{b}"] = {"mode": mode, "min": minutes, "segs": segs, "shape": line, "real": True}
            routes[f"{b}>{a}"] = {"mode": mode, "min": minutes, "segs": back, "shape": line[::-1], "real": True}
        print(f"{name}: {mode} {minutes}분 | {to_text(segs)}")
    return routes


def main():
    crowd = build_crowd()
    if (DATA / "odsay_raw.json").exists():
        routes = build_routes()
    else:
        # 저장소에는 ODsay 원본이 없다. 지금 화면은 경로를 쓰지 않으므로 기존 real.js 의 경로를 그대로 둔다.
        old = (DATA / "real.js").read_text(encoding="utf-8")
        routes = json.loads(old[old.index("{"):old.rindex("}") + 1]).get("routes", {})
        print("ODsay 원본이 없어 기존 경로를 그대로 씁니다.")
    today = datetime.date.today().isoformat()
    js = (
        "// tools/build_data.py 가 만든 파일입니다. 직접 고치지 마세요.\n"
        f"window.REAL_DATA = {json.dumps({'built': today, 'crowd': crowd, 'routes': routes}, ensure_ascii=False, indent=1)};\n"
    )
    (DATA / "real.js").write_text(js, encoding="utf-8")
    print(f"저장: data/real.js · 혼잡도 {len(crowd['byDate'])}곳 ({crowd['range'][0]}~{crowd['range'][1]}) · 경로 {len(routes)}개(양방향)")


if __name__ == "__main__":
    main()
