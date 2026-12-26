"""recieptStats import API for a local single-user app."""
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import PlainTextResponse, RedirectResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool
from db import database, save_receipt, read_items, available_categories, update_product_rule, read_receipts, set_receipt_excluded, set_shopping_item_excluded
from analytics import stats, shopping_list
from db import mail_checkpoint
from mail_import import sync_mail
from pydantic import BaseModel, ConfigDict, Field
from classifier import CATALOG_SOURCE
from mail_import import OAuth, MailError, PROVIDERS, import_mail
from receipt_parser import parse_file, MAX_BYTES

ROOT = Path(__file__).resolve().parent
ORIGINS = [f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (8000,5173,3000)]

def validate_dates(start, end):
    try:
        start, end = date.fromisoformat(start), date.fromisoformat(end)
    except (ValueError,TypeError):
        raise HTTPException(422,"from and to are required as YYYY-MM-DD") from None
    if start>end or (end-start).days>366:
        raise HTTPException(422,"Select a valid period of at most 367 days")
    return start,end

def mail_http(exc):
    return HTTPException(401 if str(exc) in ("not_connected","reauthorization_required") else 502, str(exc))

class MailSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["google", "yandex"]

class RulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str | None = None
    is_impulsive: bool | None = None

class ExcludePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    excluded: bool

class ShoppingExcludePatch(ExcludePatch):
    id: str = Field(min_length=8, max_length=512)

def create_app(root=ROOT, db_path=None, tokens=None, testing=False):
    root=Path(root)
    db_path=Path(db_path) if db_path else root/"data"/"receipts.sqlite3"
    oauth=tokens if tokens is not None else OAuth(root,root/".local"/"tokens")

    @asynccontextmanager
    async def lifespan(app):
        db_path.parent.mkdir(parents=True,exist_ok=True)
        engine,sessions=database(db_path)
        app.state.sessions=sessions
        app.state.oauth=oauth
        try:yield
        finally:engine.dispose()

    app=FastAPI(title="recieptStats import API",lifespan=lifespan,version="0.1.0")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1"]+(["testserver"] if testing else []))
    app.add_middleware(CORSMiddleware,allow_origins=ORIGINS,allow_credentials=True,allow_methods=["GET","POST","DELETE","PATCH"],allow_headers=["Content-Type"])

    @app.middleware("http")
    async def protect_local_mutations(request,call_next):
        origin=request.headers.get("origin")
        if request.method not in ("GET","HEAD","OPTIONS") and origin and origin not in ORIGINS:
            return JSONResponse({"detail":"Untrusted origin"},status_code=403)
        if request.url.path=="/api/receipts/import":
            length=request.headers.get("content-length")
            if length and length.isdigit() and int(length)>MAX_BYTES+65536:
                return JSONResponse({"detail":"File too large"},status_code=413)
        return await call_next(request)

    @app.get("/health")
    def health():
        return {"status":"ok"}

    @app.get("/api/connections")
    def connections():
        res={}
        for provider in PROVIDERS:
            try:res[provider]={"connected":bool(oauth.load(provider)),"configured":bool(oauth.config(provider))}
            except MailError:res[provider]={"connected":False,"configured":False}
            _, latest = mail_checkpoint(app.state.sessions, provider)
            res[provider]["last_synced_at"] = latest
        return res

    @app.post("/api/receipts/sync")
    def sync_receipts(body: MailSyncRequest):
        try:
            return sync_mail(oauth, app.state.sessions, body.provider, save_receipt)
        except MailError as exc:
            raise mail_http(exc) from None

    @app.get("/auth/{provider}")
    def connect(provider: str, email: str | None=None):
        if provider not in PROVIDERS:
            raise HTTPException(404,"Unknown provider")
        try:url,state=oauth.begin(provider,email)
        except MailError as exc:raise HTTPException(400,str(exc)) from None
        response=RedirectResponse(url,status_code=303)
        response.set_cookie("oauth_"+provider,state,max_age=600,httponly=True,samesite="lax",path=f"/auth/{provider}")
        return response

    @app.get("/auth/{provider}/callback")
    def callback(provider: str,request: Request,state: str | None=None,code: str | None=None,error: str | None=None):
        if provider not in PROVIDERS:
            raise HTTPException(404,"Unknown provider")
        if error:
            response=PlainTextResponse("Authorization was not completed. You can close this tab.",status_code=400)
        else:
            try:
                oauth.finish(provider,state,request.cookies.get("oauth_"+provider),code)
                response=PlainTextResponse("Connected. Close this tab and run the receipt import.")
            except MailError as exc:
                response=PlainTextResponse("Authorization failed: "+str(exc),status_code=400)
        response.delete_cookie("oauth_"+provider,path=f"/auth/{provider}")
        return response

    @app.delete("/api/connections/{provider}")
    def disconnect(provider: str):
        if provider not in PROVIDERS:
            raise HTTPException(404,"Unknown provider")
        oauth.disconnect(provider)
        return {"connected":False}

    @app.post("/api/receipts/import", openapi_extra={"requestBody": {"required": True, "content": {
        "application/json": {"schema": {"type": "object", "required": ["provider", "from", "to"], "properties": {
            "provider": {"type": "string", "enum": ["google", "yandex"]},
            "from": {"type": "string", "format": "date"}, "to": {"type": "string", "format": "date"}}}},
        "multipart/form-data": {"schema": {"type": "object", "required": ["file"], "properties": {"file": {"type": "string", "format": "binary"}}}}
    }}})
    async def import_receipts(request: Request):
        kind=request.headers.get("content-type","").split(";")[0].lower()
        sessions=app.state.sessions
        if kind=="multipart/form-data":
            async with request.form(max_files=1,max_fields=3) as form:
                uploaded=form.get("file")
                if not uploaded or not hasattr(uploaded,"read"):
                    raise HTTPException(422,"Upload a .eml or .html file as file")
                raw=await uploaded.read(MAX_BYTES+1)
                try:
                    parsed=parse_file(raw,uploaded.filename or "")
                    added=await run_in_threadpool(save_receipt,sessions,parsed,"file")
                except ValueError as exc:
                    raise HTTPException(422,str(exc)[:100]) from None
            return {"scanned":1,"added":int(added),"duplicates":int(not added),"outside_period":0,"errors":[],"partial":False}
        if kind!="application/json":
            raise HTTPException(415,"Use application/json or multipart/form-data")
        try:body=await request.json()
        except ValueError:raise HTTPException(422,"Invalid JSON") from None
        if not isinstance(body,dict) or not isinstance(body.get("provider"),str) or body["provider"] not in PROVIDERS:
            raise HTTPException(422,"provider must be google or yandex")
        start,end=validate_dates(body.get("from"),body.get("to"))
        try:
            return await run_in_threadpool(import_mail,oauth,sessions,body["provider"],start,end,save_receipt)
        except MailError as exc:
            raise mail_http(exc) from None

    @app.get("/api/categories")
    def categories():
        return {"categories": available_categories(app.state.sessions), "reference": CATALOG_SOURCE}

    @app.patch("/api/items/{id}")
    def patch_item(id: int, patch: RulePatch):
        values = patch.model_dump(exclude_unset=True)
        if not values:
            raise HTTPException(422, "Send category and/or is_impulsive")
        if "category" in values and values["category"] is not None and values["category"] not in available_categories(app.state.sessions):
            raise HTTPException(422, "Unknown category; choose a value from /api/categories")
        rule = update_product_rule(app.state.sessions, id, values)
        if rule is None:
            raise HTTPException(404, "Item not found")
        return rule

    @app.get("/api/items")
    def items(from_: date | None=Query(None,alias="from"),to: date | None=None,category: str | None=Query(None, min_length=1, max_length=100)):
        if from_ and to and from_>to:
            raise HTTPException(422,"Invalid date period")
        rows=read_items(app.state.sessions,from_,to,category)
        return {"items":rows,"total_items":len(rows)}

    @app.get("/api/stats")
    def get_stats(from_: date | None=Query(None, alias="from"), to: date | None=None):
        if from_ and to and from_ > to:
            raise HTTPException(422, "Invalid date period")
        return stats(app.state.sessions, from_, to)

    @app.get("/api/shopping-list")
    def get_shopping_list(period: Literal["week", "month"]="week"):
        return shopping_list(app.state.sessions, period)

    @app.patch("/api/shopping-list/exclude")
    def patch_shopping_exclusion(patch: ShoppingExcludePatch):
        label, separator, unit = patch.id.removeprefix("shop-").rpartition("-")
        if not patch.id.startswith("shop-") or not separator or not label.strip() or not unit.strip():
            raise HTTPException(422, "Expected shop-{label}-{unit} item ID")
        return set_shopping_item_excluded(app.state.sessions, patch.id, patch.excluded)

    @app.get("/api/receipts")
    def get_receipts():
        return read_receipts(app.state.sessions)

    @app.patch("/api/receipts/{id}/exclude")
    def patch_receipt_exclusion(id: int, patch: ExcludePatch):
        result = set_receipt_excluded(app.state.sessions, id, patch.excluded)
        if result is None:
            raise HTTPException(404, "Receipt not found")
        return result

    return app

app = create_app()
