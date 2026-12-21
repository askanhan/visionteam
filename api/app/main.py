"""Vision Team API. Run: uvicorn app.main:app --host 127.0.0.1 --port 8010 --proxy-headers --forwarded-allow-ips 127.0.0.1"""
import logging
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .brand import router as brand_router
from .docs import router as docs_router
from .routes import api

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
log = logging.getLogger('visionteam')

# no public docs or schema in production
app = FastAPI(title='Vision Team API', docs_url=None, redoc_url=None, openapi_url=None)

SAFE = {'GET', 'HEAD', 'OPTIONS'}


@app.middleware('http')
async def guard(request: Request, call_next):
    if request.method not in SAFE and not request.url.path.startswith('/api/intake/'):
        # CSRF: browsers cannot send this custom header cross-site without a CORS preflight (which we never allow)
        if request.headers.get('x-requested-with') != 'planner':
            return JSONResponse({'detail': 'Niet toegestaan.'}, status_code=403)
        origin = request.headers.get('origin')
        host = (request.headers.get('host') or '').split(':')[0].lower()
        if origin and (urlparse(origin).hostname or '').lower() != host:
            return JSONResponse({'detail': 'Niet toegestaan.'}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault('Cache-Control', 'no-store')
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    return response


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    return JSONResponse({'detail': exc.detail if isinstance(exc.detail, str) else 'Er ging iets mis.'}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse({'detail': 'Controleer de ingevulde gegevens.'}, status_code=422)


@app.exception_handler(Exception)
async def server_error(request, exc):
    log.exception('unhandled error on %s %s', request.method, request.url.path)
    return JSONResponse({'detail': 'Er ging iets mis op de server.'}, status_code=500)


app.include_router(brand_router)
app.include_router(docs_router)
app.include_router(api)
