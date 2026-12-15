"""olmOCR camera server.

The phone opens https://<computer-ip>:8443/ , takes a photo of a page, and sends it here.
This server reads the photo with olmOCR (allenai/olmocr: the same prompt, image size and
front-matter parsing as `olmocr.pipeline`), turns the answer into JSON, saves it in
./scans/ and pushes it live to the computer page https://<computer-ip>:8443/desk .

Model: any OpenAI-compatible server running olmOCR —
  * your own GPU:  vllm serve allenai/olmOCR-2-7B-1025-FP8 --max-model-len 16384
  * or a provider: DeepInfra / Parasail / Cirrascale (see README.md)
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import datetime as dt
import html
import ipaddress
import json
import logging
import re
import socket
import uuid
from io import BytesIO
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from PIL import Image, ImageOps

from olmocr.prompts import PageResponse, build_no_anchoring_v4_yaml_prompt
from olmocr.train.front_matter import FrontMatterParser

import upobritti

log = logging.getLogger("olmocr-camera")
HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"

# Same numbers as olmocr.pipeline
TARGET_LONGEST_IMAGE_DIM = 1288
MAX_TOKENS = 8000
MODEL_MAX_CONTEXT = 16384
TEMPERATURES = [0.1, 0.1, 0.2, 0.3, 0.5, 0.8, 0.9, 1.0]
MAX_ATTEMPTS = 4


# ---------------------------------------------------------------- olmOCR

def prepare_image(raw: bytes, rotation: int = 0) -> Image.Image:
    """Phone photo -> upright RGB image, longest side 1288 px (like a rendered PDF page)."""
    img = Image.open(BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    scale = TARGET_LONGEST_IMAGE_DIM / max(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    if rotation:  # same transposes as olmocr.pipeline.build_page_query
        img = img.transpose({90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}[rotation])
    return img


def build_query(img: Image.Image, model: str, temperature: float) -> dict:
    buf = BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": build_no_anchoring_v4_yaml_prompt()},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                ],
            }
        ],
        "max_tokens": MAX_TOKENS,
        "temperature": temperature,
    }


async def ask_olmocr(client: httpx.AsyncClient, cfg, img: Image.Image, attempt: int) -> tuple[PageResponse, dict, bool]:
    query = build_query(img, cfg.model, TEMPERATURES[min(attempt, len(TEMPERATURES) - 1)])
    headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
    r = await client.post(f"{cfg.server.rstrip('/')}/chat/completions", json=query, headers=headers)
    if r.status_code != 200:
        raise RuntimeError(f"olmOCR server answered {r.status_code}: {r.text[:300]}")
    body = r.json()
    usage = body.get("usage") or {}
    choice = body["choices"][0]
    valid = choice.get("finish_reason") == "stop" and usage.get("total_tokens", 0) <= MODEL_MAX_CONTEXT
    parser = FrontMatterParser(front_matter_class=PageResponse)
    front, text = parser._extract_front_matter_and_text(choice["message"]["content"] or "")
    return parser._parse_front_matter(front, text), usage, valid


async def read_page(client: httpx.AsyncClient, cfg, raw: bytes) -> dict:
    """Like olmocr.pipeline.process_page: retry with more temperature, follow the model's rotation fix."""
    rotation, last_err, best = 0, None, None
    tokens = {"input": 0, "output": 0}
    for attempt in range(MAX_ATTEMPTS):
        try:
            img = await asyncio.to_thread(prepare_image, raw, rotation)
            page, usage, valid = await ask_olmocr(client, cfg, img, attempt)
        except (httpx.HTTPError, RuntimeError, ValueError, TypeError, KeyError) as e:
            last_err = e
            log.warning("attempt %d failed: %s", attempt + 1, e)
            if isinstance(e, httpx.ConnectError):
                break  # server is not running: no point retrying
            continue
        tokens["input"] += usage.get("prompt_tokens", 0)
        tokens["output"] += usage.get("completion_tokens", 0)
        best = (page, rotation, valid)
        if not page.is_rotation_valid and page.rotation_correction:
            rotation = (rotation + page.rotation_correction) % 360
            continue
        if valid:
            break
    if best is None:
        if isinstance(last_err, httpx.ConnectError):
            raise RuntimeError(f"olmOCR server is not reachable at {cfg.server} — is vLLM running?")
        raise RuntimeError(f"olmOCR could not read the page: {last_err}")
    page, rotation, valid = best
    return to_json(page, rotation, valid, tokens)


# ---------------------------------------------------------------- olmOCR text -> JSON

KV = re.compile(r"^\s*(?:[-*•]\s*)?\**([^:：|<>\n]{1,60}?)\**\s*[:：]\s*(.+?)\s*$")


def parse_fields(text: str) -> dict:
    """'Name: Rahim' style lines -> {"Name": "Rahim"}; repeated keys become lists."""
    out: dict = {}
    for line in text.splitlines():
        m = KV.match(line)
        if not m or line.lstrip().startswith(("#", "!", "$", "|")):
            continue
        k, v = m.group(1).strip(" *_"), m.group(2).strip(" *_")
        if not k or not v or k.startswith("http"):
            continue
        if k in out:
            out[k] = out[k] if isinstance(out[k], list) else [out[k]]
            out[k].append(v)
        else:
            out[k] = v
    return out


def _cell(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).strip().replace("\n", " ")


def parse_tables(text: str) -> list[list[dict] | list[list[str]]]:
    """HTML tables (olmOCR-2 output) and markdown tables -> list of rows.
    With a header row each row is {header: value}, otherwise a list of cells."""
    tables = []
    raw_tables = []
    for t in re.findall(r"<table.*?</table>", text, flags=re.S | re.I):
        rows = []
        for tr in re.findall(r"<tr.*?</tr>", t, flags=re.S | re.I):
            cells = re.findall(r"<t([hd])[^>]*>(.*?)</t[hd]>", tr, flags=re.S | re.I)
            rows.append(([c[0].lower() == "h" for c in cells], [_cell(c[1]) for c in cells]))
        raw_tables.append(rows)
    block: list[str] = []
    for line in text.splitlines() + [""]:
        if line.strip().startswith("|"):
            block.append(line.strip())
            continue
        if len(block) >= 2:
            rows = [[c.strip() for c in b.strip("|").split("|")] for b in block if not re.fullmatch(r"\|[\s:|-]+\|?", b)]
            header = len(block) > 1 and re.fullmatch(r"\|[\s:|-]+\|?", block[1]) is not None
            raw_tables.append([([header and i == 0] * len(r), r) for i, r in enumerate(rows)])
        block = []
    for rows in raw_tables:
        if not rows:
            continue
        is_head, first = rows[0]
        if len(rows) > 1 and first and all(is_head):
            tables.append([dict(zip(first, r)) for _, r in rows[1:]])
        else:
            tables.append([r for _, r in rows])
    return tables


def to_json(page: PageResponse, rotation: int, valid: bool, tokens: dict) -> dict:
    text = page.natural_text or ""
    return {
        "text": text,
        "fields": parse_fields(text),
        "tables": parse_tables(text),
        "olmocr": {
            "primary_language": page.primary_language,
            "is_rotation_valid": page.is_rotation_valid,
            "rotation_applied": rotation,
            "is_table": page.is_table,
            "is_diagram": page.is_diagram,
            "complete": valid,
            "tokens": tokens,
        },
    }


# ---------------------------------------------------------------- web app

def make_app(cfg) -> FastAPI:
    app = FastAPI(title="olmOCR camera")
    out_dir = Path(cfg.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    listeners: set[asyncio.Queue] = set()
    stu_dir = out_dir / "students"
    stu_dir.mkdir(exist_ok=True)
    stu_lock = asyncio.Lock()
    busy = asyncio.Semaphore(cfg.parallel)
    client = httpx.AsyncClient(timeout=httpx.Timeout(cfg.timeout, connect=10))

    def publish(event: dict):
        for q in list(listeners):
            q.put_nowait(event)

    def check_key(request: Request):
        if cfg.pin and request.query_params.get("pin") != cfg.pin and request.headers.get("x-pin") != cfg.pin:
            raise HTTPException(403, "wrong PIN")

    @app.get("/")
    async def phone():
        return FileResponse(STATIC / "phone.html")

    @app.get("/desk")
    async def desk():
        return FileResponse(STATIC / "desk.html")

    @app.get("/api/info")
    async def info(request: Request):
        return {"model": cfg.model, "server": cfg.server, "form": cfg.form, "pin": bool(cfg.pin), "phone_urls": cfg.phone_urls}

    @app.post("/api/scan")
    async def scan(request: Request):
        check_key(request)
        raw = await request.body()
        if not raw:
            raise HTTPException(400, "no image")
        if len(raw) > 25 * 1024 * 1024:
            raise HTTPException(413, "image too large")
        try:
            Image.open(BytesIO(raw)).verify()
        except Exception:
            raise HTTPException(400, "not an image")
        sid = dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        (out_dir / f"{sid}.jpg").write_bytes(raw)
        publish({"type": "reading", "id": sid})
        async with busy:
            try:
                result = await read_page(client, cfg, raw)
            except RuntimeError as e:
                publish({"type": "error", "id": sid, "error": str(e)})
                return JSONResponse({"id": sid, "error": str(e)}, status_code=502)
        doc = {"id": sid, "time": dt.datetime.now().isoformat(timespec="seconds"), "image": f"{sid}.jpg", **result}
        student = re.sub(r"[^\w-]", "", request.headers.get("x-student", ""))[:40]
        if cfg.form == "upobritti":
            doc["upobritti"] = upobritti.extract(result["text"])
            if student:
                doc["student"] = student
        (out_dir / f"{sid}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        with open(out_dir / "all.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")
        publish({"type": "done", "doc": doc})
        if "upobritti" in doc and student:
            async with stu_lock:
                rec = update_student(stu_dir, student, doc)
                write_csv(stu_dir, out_dir / "students.csv")
            doc["student_record"] = rec
            publish({"type": "student", "student": rec})
        if cfg.forward:
            asyncio.create_task(forward(client, cfg.forward, doc))
        return doc

    @app.get("/api/scans")
    async def scans(request: Request):
        check_key(request)
        files = sorted(out_dir.glob("*.json"), reverse=True)[:100]
        return [json.loads(p.read_text(encoding="utf-8")) for p in files]

    @app.get("/api/students")
    async def students(request: Request):
        check_key(request)
        files = sorted(stu_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:200]
        return [json.loads(p.read_text(encoding="utf-8")) for p in files]

    @app.delete("/api/students/{student}/pages/{sid}")
    async def drop_page(student: str, sid: str, request: Request):
        """Take a wrongly photographed page out of a student's form."""
        check_key(request)
        p = stu_dir / f"{student}.json"
        if not re.fullmatch(r"[\w-]+", student) or not p.exists():
            raise HTTPException(404)
        async with stu_lock:
            rec = json.loads(p.read_text(encoding="utf-8"))
            rec["pages"] = [x for x in rec["pages"] if x["id"] != sid]
            rec = finish_student(rec)
            p.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
            write_csv(stu_dir, out_dir / "students.csv")
        publish({"type": "student", "student": rec})
        return rec

    @app.get("/api/labels")
    async def labels():
        return {"columns": upobritti.COLUMNS, "labels": upobritti.LABELS}

    @app.get("/api/image/{sid}")
    async def image(sid: str, request: Request):
        check_key(request)
        p = out_dir / f"{sid}.jpg"
        if not re.fullmatch(r"[\w-]+", sid) or not p.exists():
            raise HTTPException(404)
        return FileResponse(p)

    @app.get("/api/events")
    async def events(request: Request):
        check_key(request)
        q: asyncio.Queue = asyncio.Queue()
        listeners.add(q)

        async def stream():
            try:
                yield "retry: 2000\n\n"
                while not await request.is_disconnected():
                    try:
                        ev = await asyncio.wait_for(q.get(), 15)
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                listeners.discard(q)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app


def finish_student(rec: dict) -> dict:
    form, notes = upobritti.merge(rec["pages"])
    rec["form"], rec["conflicts"] = form, notes
    rec["check"] = upobritti.check(form)
    rec["filled"] = f"{len(form)}/{len(upobritti.COLUMNS)}"
    rec["updated"] = dt.datetime.now().isoformat(timespec="seconds")
    return rec


def update_student(stu_dir: Path, student: str, doc: dict) -> dict:
    """All pages photographed for one student -> one form (scans/students/<student>.json)."""
    p = stu_dir / f"{student}.json"
    rec = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"student": student, "pages": []}
    rec["pages"].append({"id": doc["id"], "page": doc["upobritti"]["page"], "form": doc["upobritti"]["form"]})
    rec["pages"].sort(key=lambda x: (x["page"] if x["page"].isdigit() else "9" + x["page"], x["id"]))
    rec = finish_student(rec)
    p.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    return rec


def write_csv(stu_dir: Path, path: Path):
    """students.csv: one row per student, the extension's column names (opens in Excel)."""
    import csv
    recs = sorted((json.loads(p.read_text(encoding="utf-8")) for p in stu_dir.glob("*.json")), key=lambda r: r["student"])
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["student", "pages", "errors"] + upobritti.COLUMNS)
        for r in recs:
            w.writerow([r["student"], ",".join(x["page"] or "?" for x in r["pages"]), " | ".join(r["check"]["errors"])]
                       + [r["form"].get(c, "") for c in upobritti.COLUMNS])
    tmp.replace(path)


async def forward(client: httpx.AsyncClient, url: str, doc: dict):
    """Optional: POST each JSON result to another program on the computer."""
    try:
        await client.post(url, json=doc, timeout=15)
    except httpx.HTTPError as e:
        log.warning("forward to %s failed: %s", url, e)


# ---------------------------------------------------------------- HTTPS (phones only allow the camera on https)

def local_ips() -> list[str]:
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


def self_signed_cert(cert_dir: Path, ips: list[str]) -> tuple[Path, Path]:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    cert_dir.mkdir(parents=True, exist_ok=True)
    crt, key = cert_dir / "cert.pem", cert_dir / "key.pem"
    stamp = cert_dir / "ips.txt"
    if crt.exists() and key.exists() and stamp.exists() and stamp.read_text() == ",".join(ips):
        return crt, key
    pk = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "olmocr-camera")])
    san = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    san += [x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips]
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(pk.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .sign(pk, hashes.SHA256())
    )
    key.write_bytes(pk.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    stamp.write_text(",".join(ips))
    return crt, key


def main():
    ap = argparse.ArgumentParser(description="Phone camera -> olmOCR -> JSON on this computer")
    ap.add_argument("--server", default="http://localhost:8000/v1", help="OpenAI-compatible olmOCR server (vLLM or a provider)")
    ap.add_argument("--model", default="allenai/olmOCR-2-7B-1025-FP8", help="model name as the server knows it")
    ap.add_argument("--api_key", default=None, help="API key for a provider (DeepInfra, Parasail, ...)")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8443)
    ap.add_argument("--out", default=str(HERE / "scans"), help="folder for the photos and JSON files")
    ap.add_argument("--pin", default=None, help="optional PIN the phone must enter")
    ap.add_argument("--forward", default=None, help="also POST each JSON result to this URL")
    ap.add_argument("--parallel", type=int, default=4, help="pages read at the same time")
    ap.add_argument("--form", default="upobritti", choices=["upobritti", "none"],
                    help="upobritti: also take out the stipend form's fields; none: only text/fields/tables")
    ap.add_argument("--timeout", type=float, default=180, help="seconds to wait for one olmOCR answer")
    ap.add_argument("--http", action="store_true", help="plain http (camera then works only on localhost)")
    cfg = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    ips = local_ips()
    scheme = "http" if cfg.http else "https"
    q = f"?pin={cfg.pin}" if cfg.pin else ""
    cfg.phone_urls = [f"{scheme}://{ip}:{cfg.port}/{q}" for ip in ips] or [f"{scheme}://localhost:{cfg.port}/{q}"]
    ssl = {}
    if not cfg.http:
        crt, key = self_signed_cert(HERE / "certs", ips)
        ssl = {"ssl_certfile": str(crt), "ssl_keyfile": str(key)}

    print("\n  olmOCR camera")
    print(f"  model   : {cfg.model} @ {cfg.server}")
    print(f"  computer: {scheme}://localhost:{cfg.port}/desk{q}")
    for u in cfg.phone_urls:
        print(f"  phone   : {u}")
    print(f"  JSON    : {Path(cfg.out).resolve()}\n")
    uvicorn.run(make_app(cfg), host=cfg.host, port=cfg.port, log_level="warning", **ssl)


if __name__ == "__main__":
    main()
