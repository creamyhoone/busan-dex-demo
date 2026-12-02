"""부산과 주변 시·군·구 경계를 받아, 화면에서 직접 그릴 수 있는 data/map.js 로 가공한다.

사용법:  python tools/build_map.py
경계 자료: 통계청 행정구역 경계(2013)를 정리한 공개 저장소 southkorea/southkorea-maps.
한 번 받은 원본은 data/geo_raw/ 에 두고 다시 받지 않는다.
"""
import json
import math
import pathlib
import urllib.request

# 간략판(_simple)은 해안선이 너무 뭉개져서 원본을 받아 여기서 직접 줄인다
SRC = "https://raw.githubusercontent.com/southkorea/southkorea-maps/master/kostat/2013/json/skorea_municipalities_geo.json"
ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "geo_raw" / "skorea_municipalities_geo.json"
OUT = ROOT / "data" / "map.js"

# 화면 좌표: 1 = 1km. 기준점(왼쪽 위)에서 동쪽이 +x, 남쪽이 +y.
LNG0, LAT0 = 128.60, 35.60
KX = 111.0 * math.cos(math.radians(35.1))
KY = 111.0
# 이 범위에 걸치는 시·군·구만 남긴다 (부산과 바로 옆 지역)
BBOX = (128.70, 34.95, 129.40, 35.45)  # 서, 남, 동, 북
TOLERANCE_KM = 0.04   # 이보다 작은 굴곡은 지운다
MIN_AREA_KM2 = 0.15   # 이보다 작은 섬은 뺀다


def project(lng, lat):
    return ((lng - LNG0) * KX, (LAT0 - lat) * KY)


def simplify(pts, tol):
    """Douglas-Peucker. 닫힌 고리도 처리한다."""
    if len(pts) < 4:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy) or 1e-9
        far, idx = 0.0, None
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm if norm > 1e-6 else math.hypot(px - ax, py - ay)
            if d > far:
                far, idx = d, i
        if idx is not None and far > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def area(pts):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))) / 2


def rings_of(geom):
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    for poly in polys:
        yield poly[0]  # 바깥 고리만 쓴다


def to_path(ring):
    pts = [project(lng, lat) for lng, lat in ring]
    if area(pts) < MIN_AREA_KM2:
        return ""
    # 닫힌 고리를 반으로 나눠 단순화해야 시작점 주변이 뭉개지지 않는다
    half = len(pts) // 2
    pts = simplify(pts[:half + 1], TOLERANCE_KM)[:-1] + simplify(pts[half:], TOLERANCE_KM)
    if len(pts) < 4:
        return ""
    return "M" + "L".join(f"{x:.2f},{y:.2f}" for x, y in pts) + "Z"


def main():
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(SRC, timeout=60) as r:
            RAW.write_bytes(r.read())
        print("downloaded:", RAW.name, f"{RAW.stat().st_size / 1024:.0f} KB")
    geo = json.loads(RAW.read_text(encoding="utf-8"))

    west, south, east, north = BBOX
    busan, other = [], []
    for f in geo["features"]:
        rings = list(rings_of(f["geometry"]))
        lngs = [p[0] for r in rings for p in r]
        lats = [p[1] for r in rings for p in r]
        if max(lngs) < west or min(lngs) > east or max(lats) < south or min(lats) > north:
            continue
        d = "".join(to_path(r) for r in rings)
        if not d:
            continue
        props = f["properties"]
        if str(props["code"]).startswith("21"):  # 통계청 코드에서 21 = 부산
            busan.append({"name": props["name"], "en": props.get("name_eng", ""), "d": d})
        else:
            other.append(d)

    data = {"lng0": LNG0, "lat0": LAT0, "kx": round(KX, 4), "ky": KY, "busan": busan, "other": other}
    OUT.write_text(
        "// tools/build_map.py 가 만든 파일입니다. 직접 고치지 마세요.\n"
        f"window.MAP_DATA = {json.dumps(data, ensure_ascii=False)};\n",
        encoding="utf-8",
    )
    print(f"saved: data/map.js {OUT.stat().st_size / 1024:.0f} KB, busan districts {len(busan)}, neighbours {len(other)}")
    print("   " + ", ".join(b["en"] for b in busan))


if __name__ == "__main__":
    main()
