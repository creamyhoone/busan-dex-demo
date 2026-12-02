"""화면(정적 파일)과 실시간 데이터 중계를 함께 하는 작은 서버.

    python server.py --port 5173 --keys <키 파일 경로>

- /api/crowd   한국관광공사 '관광지 집중률' 예측(향후 30일)을 받아 화면용으로 가공해 준다.
- /api/cruise  부산항만공사 '크루즈 입항스케줄'을 받아 준다.
- /api/arrivals?stop=정류장번호  부산 BIMS의 그 정류장 실시간 버스 도착 정보를 받아 준다.
- 그 밖의 주소는 이 폴더의 파일을 그대로 내준다.

인증키는 이 서버만 알고, 화면으로는 나가지 않는다.
받은 결과는 TTL 동안 기억해 두고(메모리 + data/cache/), 원본 서버가 응답하지 않으면 마지막으로 받은 값을 준다.
ODsay 경로는 호출 수 제한 때문에 여기서 부르지 않는다 (미리 받은 data/real.js 를 쓴다).
"""
import argparse
import datetime
import http.server
import json
import os
import pathlib
import sys
import threading
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import build_data   # noqa: E402  혼잡도 가공 규칙(장소 ↔ API 관광지명)을 함께 쓴다
import fetch_crowd  # noqa: E402

CACHE_DIR = ROOT / "data" / "cache"
TTL_SECONDS = 6 * 3600       # 두 자료 모두 하루 단위로 바뀌므로 6시간이면 충분하다
MIN_REFRESH_SECONDS = 60     # '새로 받기'를 연달아 눌러도 이 간격 안에서는 다시 부르지 않는다
CRUISE_URL = "https://www.chainportal.co.kr/crsvssl/selectCrsBerthScheduleList"
RS, US = "\x1e", "\x1f"      # 넥사크로 SSV 형식의 줄·칸 구분 문자
# 화면 파일이 아닌 것은 내주지 않는다
BLOCKED = ("/tools", "/.claude", "/server.py", "/data/cache", "/data/crowd_raw.json", "/data/odsay_raw.json")

KEYS = {}


def load_keys(path):
    if path:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                if "=" in line:
                    k, v = line.split("=", 1)
                    KEYS[k.strip()] = v.strip()
    # 환경 변수가 있으면 그쪽을 우선한다 (서버에 올릴 때는 파일 대신 환경 변수로 넣는다)
    for name in ("DATA_GO_KR_KEY",):
        if os.environ.get(name):
            KEYS[name] = os.environ[name]


# ── 원본에서 받아 오기 ─────────────────────────────────────────

def fetch_crowd_live():
    key = KEYS.get("DATA_GO_KR_KEY")
    if not key:
        raise RuntimeError("DATA_GO_KR_KEY is not set")
    if "%" in key:
        key = urllib.parse.unquote(key)
    raw = {code: fetch_crowd.fetch(key, code) for code in fetch_crowd.SIGNGU}
    if not any(raw.values()):
        raise RuntimeError("empty response")
    return build_data.build_crowd(raw)


def fetch_cruise_year(year):
    body = f"SSV:utf-8{RS}Dataset:dsSearch{RS}_RowType_{US}year:STRING(256){RS}N{US}{year}{RS}{RS}"
    req = urllib.request.Request(CRUISE_URL, data=body.encode("utf-8"),
                                 headers={"Content-Type": "text/plain;charset=UTF-8"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8", "replace")
    records = [rec.split(US) for rec in text.split(RS)]
    header = next((rec for rec in records if rec and rec[0] == "_RowType_"), None)
    if header is None:
        raise RuntimeError("unexpected cruise response")
    col = {name.split(":")[0]: i for i, name in enumerate(header)}
    calls = []
    for rec in records:
        if len(rec) < len(header) or rec[0] != "N":
            continue
        arrive, depart = rec[col["inpoExptDt"]], rec[col["depoExptDt"]]
        if len(arrive) < 16:
            continue
        dock = rec[col["dckNm"]].strip()
        dock = " ".join(w for w in dock.split(" ") if not w.endswith("선석"))  # '1선석' 같은 자리 번호는 뗀다
        pax = "".join(ch for ch in rec[col["psngrNum"]] if ch.isdigit())
        calls.append({
            "d": arrive[:10], "in": arrive[11:16], "out": depart[11:16], "outD": depart[:10],
            "ship": rec[col["vsslNm"]].strip(), "dock": dock,
            "pax": int(pax) if pax else 0, "home": rec[col["depPrtNm"]].strip(),
        })
    return calls


def fetch_cruise_live():
    today = datetime.date.today()
    years = [today.year] + ([today.year + 1] if today.month >= 11 else [])  # 연말에는 다음 해 일정도 받는다
    calls = []
    for i, year in enumerate(years):
        try:
            calls += fetch_cruise_year(year)
        except Exception:
            if i == 0:
                raise  # 올해 것을 못 받으면 실패로 본다. 다음 해 것은 없어도 넘어간다.
    if not calls:
        raise RuntimeError("empty response")
    # 지난 일정은 화면에 필요 없다 (어제 것까지만 남긴다)
    since = (today - datetime.timedelta(days=1)).isoformat()
    calls = [c for c in calls if c["d"] >= since] or calls
    calls.sort(key=lambda c: (c["d"], c["in"]))
    return {"calls": calls, "range": [calls[0]["d"], calls[-1]["d"]]}


SOURCES = {"crowd": fetch_crowd_live, "cruise": fetch_cruise_live}


# ── 실시간 버스 도착 (부산 BIMS) ────────────────────────────────

BIMS_URL = "https://apis.data.go.kr/6260000/BusanBIMS/stopArrByBstopid"
ARRIVAL_TTL = 30  # 초. 같은 정류장을 이 안에 다시 물으면 기억한 값을 준다.
_arrivals = {}    # 정류장 번호 → {"at": 시각, "data": ...}
_arrivals_lock = threading.Lock()


def allowed_stops():
    """화면이 쓰는 정류장만 조회를 허용한다 (이 서버가 아무 정류장이나 대신 물어 주는 창구가 되지 않도록)."""
    try:
        text = (ROOT / "data" / "real.js").read_text(encoding="utf-8")
        data = json.loads(text[text.index("{"):text.rindex("}") + 1])
        return {seg["stop"] for r in data["routes"].values() for seg in r["segs"] if seg.get("stop")}
    except (OSError, ValueError, KeyError):
        return set()


def fetch_arrivals(stop):
    import xml.etree.ElementTree as ET
    key = KEYS.get("DATA_GO_KR_KEY")
    if not key:
        raise RuntimeError("DATA_GO_KR_KEY is not set")
    if "%" in key:
        key = urllib.parse.unquote(key)
    url = BIMS_URL + "?" + urllib.parse.urlencode({"serviceKey": key, "bstopid": stop})
    with urllib.request.urlopen(url, timeout=15) as r:
        root = ET.fromstring(r.read())
    if (root.findtext("header/resultCode") or "") != "00":
        raise RuntimeError("bims error")

    def num(item, tag):
        text = (item.findtext(tag) or "").strip()
        return int(text) if text.lstrip("-").isdigit() else None

    buses, name = [], ""
    for item in root.iter("item"):
        name = name or (item.findtext("nodenm") or "")
        buses.append({
            "no": (item.findtext("lineno") or "").strip(), "id": (item.findtext("lineid") or "").strip(),
            "min1": num(item, "min1"), "station1": num(item, "station1"),
            "min2": num(item, "min2"), "station2": num(item, "station2"),
        })
    return {"stop": stop, "name": name, "buses": buses}


def get_arrivals(stop):
    with _arrivals_lock:
        entry = _arrivals.get(stop)
        if entry and time.time() - entry["at"] < ARRIVAL_TTL:
            return "cache", entry["at"], entry["data"]
    data = fetch_arrivals(stop)  # 실시간 값이라 실패했을 때 옛 값을 주지 않는다
    entry = {"at": time.time(), "data": data}
    with _arrivals_lock:
        _arrivals[stop] = entry
    return "live", entry["at"], data


# ── 기억해 두기 ───────────────────────────────────────────────

_memory = {}                                   # 이름 → {"at": 받은 시각(초), "data": ...}
_locks = {name: threading.Lock() for name in SOURCES}


def _disk(name):
    return CACHE_DIR / f"{name}.json"


def _remember(name, data):
    entry = {"at": time.time(), "data": data}
    _memory[name] = entry
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _disk(name).write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # 디스크에 못 써도 메모리에는 남는다
    return entry


def _recall(name):
    if name not in _memory and _disk(name).exists():
        try:
            _memory[name] = json.loads(_disk(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return _memory.get(name)


def get(name, refresh=False):
    """(상태, 받은 시각, 데이터). 상태: live 방금 받음 · cache 기억해 둔 값 · stale 원본 실패로 옛 값."""
    with _locks[name]:
        entry = _recall(name)
        age = time.time() - entry["at"] if entry else None
        if entry and age < (MIN_REFRESH_SECONDS if refresh else TTL_SECONDS):
            return "cache", entry["at"], entry["data"]
        try:
            entry = _remember(name, SOURCES[name]())
            return "live", entry["at"], entry["data"]
        except Exception as e:  # noqa: BLE001  원본 서버 문제는 종류가 다양하다
            print(f"[{name}] upstream failed: {type(e).__name__}", file=sys.stderr)  # 주소(키 포함)는 찍지 않는다
            if entry:
                return "stale", entry["at"], entry["data"]
            raise


# ── HTTP ─────────────────────────────────────────────────────

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path.startswith("/api/"):
            return self.api(url.path[5:].strip("/"), "refresh=1" in url.query)
        if any(url.path == b or url.path.startswith(b + "/") for b in BLOCKED):
            return self.send_error(404)
        return super().do_GET()

    def api(self, name, refresh):
        if name == "arrivals":
            stop = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("stop", [""])[0]
            if stop not in allowed_stops():
                return self.reply(404, {"error": "unknown stop"})
            try:
                status, at, data = get_arrivals(stop)
            except Exception as e:  # noqa: BLE001
                print(f"[arrivals] upstream failed: {type(e).__name__}", file=sys.stderr)
                return self.reply(503, {"error": "upstream unavailable"})
        elif name not in SOURCES:
            return self.reply(404, {"error": "unknown"})
        else:
            try:
                status, at, data = get(name, refresh)
            except Exception:  # noqa: BLE001
                return self.reply(503, {"error": "upstream unavailable"})
        fetched = datetime.datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds")
        self.reply(200, {"source": status, "fetchedAt": fetched, "data": data})

    def reply(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        # 개발 중에 고친 파일이 바로 보이도록 화면 파일도 저장해 두지 않게 한다
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def main():
    ap = argparse.ArgumentParser()
    # 호스팅 서비스는 포트를 PORT 환경 변수로 정해 준다. 밖에서 접속하게 하려면 --host 0.0.0.0 으로 띄운다.
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "5173")))
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--keys", default=os.environ.get("BUSAN_KEYS_FILE", ""))
    args = ap.parse_args()
    load_keys(args.keys)
    print(f"serving on http://{args.host}:{args.port}  (crowd key: {'yes' if KEYS.get('DATA_GO_KR_KEY') else 'no'})", flush=True)
    http.server.ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
