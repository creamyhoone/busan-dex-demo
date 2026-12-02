"""에네이클라우드의 'Python 3.12 + FastAPI' 파드용 실행 파일.

파드는 이 파일을  fastapi run main.py --port 8000  으로 실행한다.
하는 일은 server.py 와 같다: 화면 파일을 내주고, 실시간 데이터를 원본에서 받아 중계한다.
데이터를 받아 오고 기억해 두는 부분은 server.py 의 것을 그대로 쓴다.

인증키는 둘 중 한 가지로 넣는다 (코드에는 넣지 않는다).
  1) 환경 변수 DATA_GO_KR_KEY
  2) 이 파일과 같은 폴더에 keys.env 파일 (DATA_GO_KR_KEY=... 한 줄). 화면으로는 내주지 않는다.
"""
import datetime
import os
import pathlib

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

import server

ROOT = pathlib.Path(__file__).resolve().parent

_key_file = os.environ.get("BUSAN_KEYS_FILE") or (str(ROOT / "keys.env") if (ROOT / "keys.env").exists() else "")
server.load_keys(_key_file)

app = FastAPI(title="Busan dex demo", docs_url=None, redoc_url=None, openapi_url=None)

# 화면이 쓰는 파일만 내준다. 그 밖의 파일(키, 스크립트, 원본 데이터)은 주소가 없다.
PUBLIC_FILES = {
    "/": "index.html",
    "/index.html": "index.html",
    "/data/real.js": "data/real.js",
    "/data/map.js": "data/map.js",
    "/manifest.webmanifest": "manifest.webmanifest",
    "/sw.js": "sw.js",
    "/icon.svg": "icon.svg",
    "/icon-192.png": "icon-192.png",
    "/icon-512.png": "icon-512.png",
}


def _reply(status, at, data):
    fetched = datetime.datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds")
    return {"source": status, "fetchedAt": fetched, "data": data}


@app.get("/api/arrivals")
def arrivals(stop: str = ""):
    if stop not in server.allowed_stops():
        raise HTTPException(404, "unknown stop")
    try:
        return _reply(*server.get_arrivals(stop))
    except Exception:  # noqa: BLE001  원본 서버 문제는 종류가 다양하다
        raise HTTPException(503, "upstream unavailable") from None


@app.get("/api/{name}")
def live(name: str, refresh: int = 0):
    if name not in server.SOURCES:
        raise HTTPException(404, "unknown")
    try:
        return _reply(*server.get(name, bool(refresh)))
    except Exception:  # noqa: BLE001
        raise HTTPException(503, "upstream unavailable") from None


def _file(rel):
    def serve():
        # 고친 파일이 바로 보이도록 브라우저가 매번 확인하게 한다
        return FileResponse(ROOT / rel, headers={"Cache-Control": "no-cache"})
    return serve


for _path, _rel in PUBLIC_FILES.items():
    app.add_api_route(_path, _file(_rel), methods=["GET", "HEAD"])
