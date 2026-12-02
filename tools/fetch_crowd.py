"""한국관광공사 '관광지 집중률 방문자 추이 예측 정보' API에서 부산 관광지의
향후 30일 집중률을 받아 data/crowd_raw.json 으로 저장한다.

사용법:  python tools/fetch_crowd.py <키 파일 경로>
키 파일에는 DATA_GO_KR_KEY=... 한 줄이 있어야 한다. 키는 화면에 출력하지 않는다.
"""
import json
import pathlib
import sys
import urllib.parse
import urllib.request

ENDPOINT = "https://apis.data.go.kr/B551011/TatsCnctrRateService/tatsCnctrRatedList"
AREA_BUSAN = "26"
# 데모에 쓰는 장소가 있는 구·군
SIGNGU = {
    "26110": "중구", "26140": "서구", "26200": "영도구", "26230": "부산진구", "26260": "동래구",
    "26290": "남구", "26350": "해운대구", "26380": "사하구", "26410": "금정구", "26500": "수영구", "26710": "기장군",
}
OUT = pathlib.Path(__file__).resolve().parent.parent / "data" / "crowd_raw.json"


def load_key(path):
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if line.strip().startswith("DATA_GO_KR_KEY") and "=" in line:
                key = line.split("=", 1)[1].strip()
                # 인코딩된 키(%2B 등 포함)면 원래 값으로 되돌린다
                return urllib.parse.unquote(key) if "%" in key else key
    raise SystemExit("키 파일에서 DATA_GO_KR_KEY 를 찾지 못했습니다.")


def fetch(key, signgu):
    rows, page = [], 1
    while True:
        params = {
            "serviceKey": key, "pageNo": page, "numOfRows": 1000,
            "MobileOS": "ETC", "MobileApp": "BusanPlannerDemo",
            "areaCd": AREA_BUSAN, "signguCd": signgu, "_type": "json",
        }
        with urllib.request.urlopen(ENDPOINT + "?" + urllib.parse.urlencode(params), timeout=30) as r:
            body = json.loads(r.read().decode("utf-8"))["response"]["body"]
        items = body.get("items") or {}
        batch = items.get("item", []) if isinstance(items, dict) else []
        rows += batch
        if not batch or len(rows) >= int(body.get("totalCount", 0)):
            return rows
        page += 1


def main():
    key = load_key(sys.argv[1])
    out = {}
    for code, name in SIGNGU.items():
        rows = fetch(key, code)
        out[code] = rows
        spots = sorted({r["tAtsNm"] for r in rows})
        print(f"{name}({code}): {len(rows)}행, 관광지 {len(spots)}곳")
        print("   " + ", ".join(spots))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print("저장:", OUT)


if __name__ == "__main__":
    main()
