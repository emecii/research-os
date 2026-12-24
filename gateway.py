"""Shared-mode ASGI entry point. Run behind a TLS reverse proxy."""

import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from urllib.parse import urlsplit

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

import server
import managed_auth


def application(path, origin):
    parsed = urlsplit(origin)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or origin != f"https://{parsed.netloc}"
        or parsed.port == 0
    ):
        raise ValueError(
            "RESEARCH_OS_ORIGIN must be the HTTPS origin without a trailing slash"
        )

    @asynccontextmanager
    async def lifespan(app):
        server.initialize(path, shared=True)
        yield

    def ready():
        with closing(
            sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1)
        ) as conn:
            conn.execute("SELECT id FROM tasks LIMIT 1").fetchone()

    def preview_archive():
        # The current Mac binary is pinned to this pilot, even after installation.
        archive = server.STATIC.parent / "downloads" / "Research-OS-preview.zip"
        return archive if origin == "https://107.170.16.15" and archive.is_file() else None

    async def handle(request):
        if request.url.path == "/healthz" and request.method == "GET":
            await run_in_threadpool(ready)
            return JSONResponse({"ready": True})
        if (
            request.headers.getlist("host") != [parsed.netloc]
            or request.headers.getlist("origin") not in ([], [origin])
            or len(request.headers.getlist("authorization")) > 1
        ):
            raise server.Problem(403, "Invalid request origin or headers")
        route = request.url.path
        if route == "/mac-availability" and request.method == "GET":
            return JSONResponse({"available": preview_archive() is not None})
        if route == "/api/mac-preview" and request.method == "GET":
            actor = await run_in_threadpool(
                server.tasks, path, "/api/session",
                authorization=request.headers.get("authorization"), shared=True,
            )
            if actor["role"] not in ("lead", "researcher") or actor.get("scope"):
                raise server.Problem(403, "Use your personal lab access token")
            archive = preview_archive()
            if archive is None:
                raise server.Problem(404, "Mac preview unavailable")
            return FileResponse(archive, media_type="application/zip", filename=archive.name)
        if route == "/agent.pyz" and request.method == "GET":
            from pairing import runner

            return Response(
                runner(),
                media_type="application/zip",
                headers={"Content-Disposition": 'attachment; filename="agent.pyz"'},
            )
        if not route.startswith("/api/"):
            name = route.lstrip("/") or "index.html"
            file = (server.STATIC / name).resolve()
            if (
                request.method != "GET"
                or file.parent != server.STATIC.resolve()
                or file.suffix not in {".html", ".js", ".css", ".svg", ".woff2", ".ico"}
                or not file.is_file()
            ):
                raise server.Problem(404, "File missing")
            return FileResponse(file)
        data = None
        if request.method == "POST":
            if (
                request.headers.get("content-type", "").split(";")[0].strip()
                != "application/json"
            ):
                raise server.Problem(415, "Expected application/json")
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > server.MAX_BODY:
                    raise server.Problem(413, "Request too large")
                raw.extend(chunk)
            try:
                data = json.loads(raw.decode())
                json.dumps(data, allow_nan=False, ensure_ascii=False).encode()
                if not isinstance(data, dict):
                    raise ValueError()
            except (ValueError, RecursionError):
                raise server.Problem(400, "Expected a valid JSON object") from None
        result = await run_in_threadpool(
            server.tasks,
            path,
            route,
            data,
            authorization=request.headers.get("authorization"),
            shared=True,
        )
        if route == "/api/session" and data is None and preview_archive() is not None:
            result["mac_preview"] = True
        return JSONResponse(
            result,
            status_code=201 if route == "/api/tasks" and data is not None else 200,
        )

    async def endpoint(request):
        try:
            response = await handle(request)
        except server.Problem as error:
            response = JSONResponse({"error": str(error)}, status_code=error.status)
        except sqlite3.Error:
            response = JSONResponse(
                {"error": "Lab storage unavailable"}, status_code=503
            )
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'; img-src 'self' data:;"
                + (" connect-src 'self' " + managed_auth.connect_src() if managed_auth.connect_src() else ""),
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
            }
        )
        return response

    return Starlette(
        routes=[Route("/{path:path}", endpoint, methods=["GET", "POST"])],
        lifespan=lifespan,
    )


def create_app():
    os.umask(0o077)
    return application(os.environ["RESEARCH_OS_DB"], os.environ["RESEARCH_OS_ORIGIN"])
