"""Small bounded HTTPS JSON transport for explicitly configured feeds."""
import json, os, urllib.request, urllib.parse
from urllib.error import HTTPError, URLError

MAX_BYTES=1_500_000
class HTTPStatusError(RuntimeError):
    def __init__(self,code):
        self.code=code
        super().__init__(f"Remote endpoint returned HTTP {code}; check configuration")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def check_url(url):
    p=urllib.parse.urlsplit(url)
    if p.scheme!="https" or not p.hostname or p.username is not None or p.password is not None or p.fragment:
        raise ValueError("Use HTTPS URLs without credentials or fragments")
    return url

def request_json(url,body=None,headers=None,maximum=MAX_BYTES,timeout=60):
    check_url(url)
    req=urllib.request.Request(url,data=body,headers={"Accept":"application/json",**(headers or {})})
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=timeout) as response:
            data=response.read(maximum+1)
            if len(data)>maximum: raise ValueError("JSON response exceeds configured limit")
            return json.loads(data)
    except HTTPError as exc:
        raise HTTPStatusError(exc.code) from None
    except URLError:
        raise RuntimeError("HTTPS connection failed; exact retries are safe for stable import keys") from None

def upload(route, payload):
    base=check_url(os.environ["API_BASE_URL"].rstrip("/"))
    if urllib.parse.urlsplit(base).query:
        raise ValueError("API_BASE_URL must be a base URL without a query")
    token=os.environ["ADMIN_TOKEN"]
    if len(token)<32: raise ValueError("Invalid admin token configuration")
    if route not in {"import","import-catalog","import-published","import-profiles","import-commercial","discover"}: raise ValueError("Unknown import route")
    data=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode()
    if len(data)>MAX_BYTES: raise ValueError("Import batch exceeds 1.5 MB")
    return request_json(base+"/v1/admin/"+route,data,{"Content-Type":"application/json","X-Admin-Token":token})
