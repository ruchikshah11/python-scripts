"""SYNOPSIS: HTTP(S) API engine with bounded responses and TLS verification.
DESCRIPTION: HTTP methods, request bodies, cookie sessions, auth and redirects.
EXAMPLE: ApiClient().execute(RequestSpec(url="https://example.com"))
NOTES: Do not send secrets to untrusted URLs; redirect following is same-origin only.
"""
import base64
import http.client
import http.cookiejar
import json
import logging
import mimetypes
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from .models import APIError, RequestSpec, Response, RunResult, TOKEN
from .assertions import evaluate

MAX_UPLOAD = 50 * 1024 * 1024
BLOCKED_HEADERS = {"host","content-length","transfer-encoding","connection","proxy-authorization","proxy-connection","upgrade"}


def origin(url):
    try:
        parts=urllib.parse.urlsplit(url)
        if parts.scheme not in ("http","https") or not parts.hostname or parts.username is not None or parts.password is not None or parts.fragment:
            raise ValueError()
        port=parts.port
        if any(ord(c)<33 or ord(c)==127 for c in url):
            raise ValueError()
        host=parts.hostname
        if ":" in host: host="["+host+"]"
        return parts.scheme+"://"+host+((":"+str(port)) if port else "")
    except (ValueError, UnicodeError):
        raise APIError("Use a valid HTTP(S) URL without whitespace, userinfo or fragment.")


def origin_key(url):
    p=urllib.parse.urlsplit(url)
    return (p.scheme,p.hostname,p.port or (443 if p.scheme=="https" else 80))


def add_header(headers,key,value,replace=False):
    if not isinstance(key,str) or not TOKEN.fullmatch(key) or key.lower() in BLOCKED_HEADERS:
        raise APIError("Invalid or reserved HTTP header name.")
    if not isinstance(value,str) or any(ord(c)<32 and c!="\t" or ord(c)==127 for c in value):
        raise APIError("HTTP header contains invalid control characters.")
    try:
        value.encode("latin-1")
    except UnicodeEncodeError as exc:
        raise APIError("Header values must use Latin-1 characters.") from exc
    existing=next((k for k in headers if k.lower()==key.lower()),None)
    if existing is not None:
        if not replace: raise APIError("Duplicate header name.")
        headers.pop(existing)
    headers[key]=value


def set_default(headers,key,value):
    if not any(k.lower()==key.lower() for k in headers):
        add_header(headers,key,value)


def read_file(path, limit=MAX_UPLOAD):
    try:
        with Path(path).expanduser().open("rb") as stream:
            data=stream.read(limit+1)
    except (OSError,TypeError,ValueError) as exc:
        raise APIError("Could not read request body/upload file.") from exc
    if len(data)>limit: raise APIError("Upload exceeds the configured 50 MiB limit.")
    return data


def field_name(name):
    if not isinstance(name,str) or not name or any(c in name for c in '\r\n"\\') or any(ord(c)<32 for c in name):
        raise APIError("Invalid multipart field or filename.")
    return name


def body_bytes(spec,headers):
    body=spec.body
    kind=body.get("type","none")
    content=body.get("content","")
    if kind=="none": return None
    if kind in ("json","graphql"):
        try:
            obj=json.loads(content) if isinstance(content,str) else content
            if kind=="graphql" and (not isinstance(obj,dict) or not isinstance(obj.get("query"),str)):
                raise ValueError()
            data=json.dumps(obj,ensure_ascii=False,allow_nan=False).encode("utf-8")
        except (ValueError,TypeError,RecursionError) as exc:
            raise APIError("Invalid JSON/GraphQL body; GraphQL requires a query string.") from exc
        set_default(headers,"Content-Type","application/json")
    elif kind=="text":
        if not isinstance(content,str): raise APIError("Text body must be a string.")
        data=content.encode("utf-8")
        set_default(headers,"Content-Type","text/plain; charset=utf-8")
    elif kind=="form":
        fields=body.get("fields",[])
        if not isinstance(fields,list) or not all(isinstance(f,(list,tuple)) and len(f)==2 and all(isinstance(x,str) for x in f) for f in fields):
            raise APIError("Form fields must be pairs of strings.")
        data=urllib.parse.urlencode([tuple(pair) for pair in fields]).encode("ascii")
        set_default(headers,"Content-Type","application/x-www-form-urlencoded")
    elif kind=="binary":
        data=read_file(body.get("path"))
        set_default(headers,"Content-Type","application/octet-stream")
    elif kind=="multipart":
        fields=body.get("fields",[])
        if not isinstance(fields,list): raise APIError("Multipart fields must be a list.")
        if any(k.lower()=="content-type" for k in headers):
            raise APIError("Remove Content-Type header for multipart; boundary is generated automatically.")
        boundary="----APIWorkspace"+uuid.uuid4().hex
        data=bytearray()
        for item in fields:
            if not isinstance(item,dict): raise APIError("Invalid multipart field.")
            name=field_name(item.get("name"))
            prefix=("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+name+"\"")
            if item.get("type","text")=="file":
                path=item.get("path")
                if not isinstance(path,str): raise APIError("File path required.")
                filename=field_name(Path(path).name)
                content_type=mimetypes.guess_type(filename)[0] or "application/octet-stream"
                prefix+='; filename="'+filename+'"\r\nContent-Type: '+content_type
                part=read_file(path,max(0,MAX_UPLOAD-len(data)))
            elif item.get("type","text")=="text" and isinstance(item.get("value",""),str):
                part=item.get("value","").encode("utf-8")
            else: raise APIError("Multipart field type must be text or file.")
            data.extend((prefix+"\r\n\r\n").encode("utf-8"))
            data.extend(part); data.extend(b"\r\n")
            if len(data)>MAX_UPLOAD: raise APIError("Multipart upload exceeds 50 MiB.")
        data.extend(("--"+boundary+"--\r\n").encode("ascii"))
        data=bytes(data)
        add_header(headers,"Content-Type","multipart/form-data; boundary="+boundary)
    else:
        raise APIError("Unsupported body type: choose none, json, text, graphql, form, multipart or binary.")
    if len(data)>MAX_UPLOAD: raise APIError("Request body exceeds 50 MiB.")
    return data


class Redirects(urllib.request.HTTPRedirectHandler):
    """Return redirects by default; when enabled, follow safe same-origin GET/HEAD only."""
    max_redirections=5
    max_repeats=2
    def __init__(self,enabled):
        self.enabled=enabled
        self.count=0
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if (not self.enabled or req.get_method() not in ("GET","HEAD")
                or origin_key(req.full_url)!=origin_key(newurl)
                or self.count>=5):
            return None
        origin(newurl)
        self.count+=1
        # Explicitly retain HEAD instead of converting it to GET.
        return urllib.request.Request(newurl,headers={k:v for k,v in req.header_items() if k.lower()!="cookie"},method=req.get_method())


class ApiClient:
    def __init__(self,logger=None):
        self.logger=logger or logging.getLogger(__name__)
        self.cookies=http.cookiejar.CookieJar()
        self.context=ssl.create_default_context()

    def clear_cookies(self):
        self.cookies.clear()

    def _send(self,spec,headers,url,data):
        redirects=Redirects(spec.follow_redirects)
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=self.context), redirects,
            urllib.request.HTTPCookieProcessor(self.cookies))
        req=urllib.request.Request(url,data=data,headers=headers,method=spec.method.upper())
        start=time.perf_counter()
        try:
            try:
                response=opener.open(req,timeout=spec.timeout)
            except urllib.error.HTTPError as exc:
                response=exc
            with response:
                body=response.read(spec.max_bytes+1)
                elapsed=(time.perf_counter()-start)*1000
                return Response(response.code,str(response.reason or ""),[list(x) for x in response.headers.items()],
                                body[:spec.max_bytes],elapsed,len(body)>spec.max_bytes,redirects.count)
        except (socket.timeout,TimeoutError):
            raise APIError("Request timed out. The server may have received it.")
        except urllib.error.URLError as exc:
            reason=exc.reason
            if isinstance(reason,ssl.SSLCertVerificationError):
                raise APIError("TLS certificate verification failed.") from exc
            if isinstance(reason,(socket.timeout,TimeoutError)):
                raise APIError("Request timed out. The server may have received it.") from exc
            raise APIError("Network request failed ("+type(reason).__name__+"). Check URL, connectivity and certificate.") from exc
        except (ssl.SSLError,OSError,http.client.HTTPException,ValueError,UnicodeError) as exc:
            raise APIError("HTTP transport failed ("+type(exc).__name__+").") from exc

    def _oauth(self,auth,timeout):
        token_url=auth.get("token_url","")
        source=origin(token_url)
        if not source.startswith("https://") and urllib.parse.urlsplit(token_url).hostname not in ("localhost","127.0.0.1","::1"):
            raise APIError("OAuth token endpoints must use HTTPS (except loopback testing).")
        client_id=auth.get("client_id")
        secret=auth.get("client_secret")
        if not isinstance(client_id,str) or not isinstance(secret,str) or not client_id or not secret:
            raise APIError("OAuth client ID and secret required.")
        fields=[["grant_type","client_credentials"]]
        if auth.get("scope"): fields.append(["scope",str(auth["scope"])])
        spec=RequestSpec(name="OAuth token",method="POST",url=token_url,body={"type":"form","fields":fields},timeout=timeout,max_bytes=1024*1024)
        headers={}
        credentials=urllib.parse.quote_plus(client_id)+":"+urllib.parse.quote_plus(secret)
        add_header(headers,"Authorization","Basic "+base64.b64encode(credentials.encode("utf-8")).decode("ascii"))
        reply=self._send(spec,headers,token_url,body_bytes(spec,headers))
        try:
            obj=json.loads(reply.text())
            if reply.status>=400 or reply.truncated or not isinstance(obj.get("access_token"),str) or not obj["access_token"]:
                raise ValueError()
            if str(obj.get("token_type","Bearer")).lower()!="bearer": raise ValueError()
            return obj["access_token"]
        except (AttributeError,KeyError,ValueError,APIError):
            raise APIError("OAuth token exchange failed or returned an invalid bearer token.")

    def prepare(self,spec):
        origin(spec.url)
        method=spec.method.upper()
        if not TOKEN.fullmatch(method) or method=="CONNECT":
            raise APIError("Invalid HTTP method; CONNECT is not supported.")
        headers={}
        for k,v in spec.headers.items(): add_header(headers,k,v)
        set_default(headers,"User-Agent","APIWorkspace/1.0")
        set_default(headers,"Accept","*/*")
        set_default(headers,"Accept-Encoding","identity")
        params=list(spec.params)
        auth=spec.auth
        kind=auth.get("type","none")
        if kind=="basic":
            user=auth.get("username",""); password=auth.get("password","")
            if not isinstance(user,str) or not isinstance(password,str) or ":" in user: raise APIError("Invalid basic credentials.")
            add_header(headers,"Authorization","Basic "+base64.b64encode((user+":"+password).encode("utf-8")).decode("ascii"))
        elif kind=="bearer":
            token=auth.get("token")
            if not isinstance(token,str) or not token: raise APIError("Bearer token required.")
            add_header(headers,"Authorization","Bearer "+token)
        elif kind=="api_key":
            key=auth.get("name"); value=auth.get("value")
            if not isinstance(key,str) or not key or not isinstance(value,str): raise APIError("API key name and value required.")
            if auth.get("in","header")=="header": add_header(headers,key,value)
            elif auth.get("in")=="query": params.append([key,value])
            else: raise APIError("API key placement must be header or query.")
        elif kind=="oauth2":
            add_header(headers,"Authorization","Bearer "+self._oauth(auth,spec.timeout))
        elif kind!="none":
            raise APIError("Unsupported authentication type.")
        parsed=urllib.parse.urlsplit(spec.url)
        query=parsed.query
        if params:
            extra=urllib.parse.urlencode([tuple(pair) for pair in params])
            query=(query+"&" if query else "")+extra
        url=urllib.parse.urlunsplit((parsed.scheme,parsed.netloc,parsed.path or "/",query,""))
        data=body_bytes(spec,headers)
        return headers,url,data

    def execute(self,spec,variables=None,iteration=1):
        result=RunResult(spec.name,spec.method.upper(),iteration=iteration)
        try:
            resolved=spec.resolved(variables)
            result.method=resolved.method.upper()
            result.origin=origin(resolved.url)
            headers,url,data=self.prepare(resolved)
            self.logger.info("Request started | method=%s",result.method if result.method in ("GET","POST","PUT","PATCH","DELETE","HEAD","OPTIONS") else "CUSTOM")
            result.response=self._send(resolved,headers,url,data)
            result.checks=evaluate(result.response,resolved.checks)
            self.logger.info("Request completed | status=%d | elapsed_ms=%.1f | checks_passed=%s",
                             result.response.status,result.response.elapsed_ms,result.passed)
        except APIError as exc:
            result.error=str(exc)
            self.logger.warning("Request failed with validation or transport error")
        except (ValueError,TypeError,UnicodeError,RecursionError) as exc:
            result.error="Invalid request data ("+type(exc).__name__+")."
            self.logger.warning("Request failed due to malformed data")
        return result
