"""ODsay 대중교통 길찾기 결과를 받아 data/odsay_raw.json 에 쌓는다.

사용법:  python tools/fetch_routes.py <키 파일 경로> [최대 호출 수] [--web]
- 이미 받은 구간은 다시 호출하지 않는다 (호출 수 제한이 있으므로).
- --web: Web(URI) 플랫폼 키일 때, 등록한 주소(http://localhost:5173)를 출처로 보낸다.
키는 화면에 출력하지 않는다.
"""
import json
import pathlib
import sys
import urllib.parse
import urllib.request

ENDPOINT = "https://api.odsay.com/v1/api/searchPubTransPathT"
ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "odsay_raw.json"
WEB_ORIGIN = "http://localhost:5173"

# 좌표 (위도, 경도). index.html 의 장소 id 와 맞춘다.
POINTS = {
    "H:gimhae": (35.1730, 128.9460), "H:busan": (35.1151, 129.0415),
    "L:haeundae": (35.1631, 129.1636),
    "haeundae": (35.1587, 129.1604), "gwangalli": (35.1532, 129.1187),
    "yonggungsa": (35.1883, 129.2233), "gamcheon": (35.0975, 129.0106),
    "jagalchi": (35.0966, 129.0306), "gukje": (35.1010, 129.0280),
    "huinnyeoul": (35.0783, 129.0453),
    # 블루라인파크는 타는 곳이 둘이라 정거장을 따로 둔다
    "blueline@songjeong": (35.1803, 129.2000), "blueline@mipo": (35.1580, 129.1727),
}

# 받을 구간. 앞에 있을수록 먼저 받는다 (기본 시나리오에 쓰이는 순서).
LEGS = [
    ("H:gimhae", "L:haeundae"),
    ("L:haeundae", "gwangalli"),
    ("L:haeundae", "yonggungsa"),
    ("yonggungsa", "blueline@songjeong"),
    ("L:haeundae", "gamcheon"),
    ("gamcheon", "jagalchi"),
    ("jagalchi", "huinnyeoul"),
    ("huinnyeoul", "H:busan"),
    ("gukje", "H:busan"),
    ("L:haeundae", "H:busan"),
    ("L:haeundae", "jagalchi"),
    ("gukje", "yonggungsa"),
    ("blueline@mipo", "huinnyeoul"),
    ("gamcheon", "huinnyeoul"),
]


def load_key(path):
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if line.strip().startswith("ODSAY_KEY") and "=" in line:
                return line.split("=", 1)[1].strip()
    raise SystemExit("키 파일에서 ODSAY_KEY 를 찾지 못했습니다.")


def call(key, a, b, web):
    (sy, sx), (ey, ex) = POINTS[a], POINTS[b]
    qs = urllib.parse.urlencode({"SX": sx, "SY": sy, "EX": ex, "EY": ey, "apiKey": key})
    req = urllib.request.Request(ENDPOINT + "?" + qs)
    if web:
        req.add_header("Origin", WEB_ORIGIN)
        req.add_header("Referer", WEB_ORIGIN + "/")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    key = load_key(sys.argv[1])
    args = sys.argv[2:]
    web = "--web" in args
    nums = [a for a in args if a.isdigit()]
    limit = int(nums[0]) if nums else 1

    raw = json.loads(RAW.read_text(encoding="utf-8")) if RAW.exists() else {}
    used = 0
    for a, b in LEGS:
        name = f"{a}>{b}"
        if name in raw:
            continue
        if used >= limit:
            break
        used += 1
        data = call(key, a, b, web)
        if "error" in data:
            # 실패한 응답은 저장하지 않는다. 키 값은 메시지에 없지만 혹시 몰라 가린다.
            print(f"[실패] {name}:", json.dumps(data["error"], ensure_ascii=False).replace(key, "<KEY>"))
            break
        raw[name] = data
        RAW.parent.mkdir(exist_ok=True)
        RAW.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        paths = data.get("result", {}).get("path", [])
        best = min(paths, key=lambda p: p["info"]["totalTime"]) if paths else None
        print(f"[성공] {name}: 경로 {len(paths)}개, 최단 {best['info']['totalTime'] if best else '-'}분")
    print(f"이번 실행 호출 {used}회 · 저장된 구간 {len(raw)}개 / 목록 {len(LEGS)}개")


if __name__ == "__main__":
    main()
