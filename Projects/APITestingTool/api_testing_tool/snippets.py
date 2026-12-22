"""SYNOPSIS: Generate POSIX cURL command snippets.
DESCRIPTION: Convert HTTP request templates without making network calls.
EXAMPLE: curl_template(RequestSpec(url="https://example.com"))
NOTES: Placeholders remain unresolved; generated commands may contain literal secrets.
"""
import json
import shlex
import urllib.parse
from .models import APIError


def curl_template(spec):
    args=["curl","--globoff","--request",spec.method.upper()]
    url=spec.url
    if spec.params:
        url+=("&" if "?" in url else "?")+urllib.parse.urlencode([tuple(p) for p in spec.params],safe="{}")
    args.append(url)
    headers=dict(spec.headers)
    kind=spec.auth.get("type","none")
    if kind=="basic": args.extend(["--user",str(spec.auth.get("username",""))+":"+str(spec.auth.get("password",""))])
    elif kind=="bearer": headers["Authorization"]="Bearer "+str(spec.auth.get("token",""))
    elif kind=="api_key":
        key=str(spec.auth.get("name","")); value=str(spec.auth.get("value",""))
        if spec.auth.get("in","header")=="query":
            args[4]+=("&" if "?" in args[4] else "?")+urllib.parse.urlencode([(key,value)],safe="{}")
        else: headers[key]=value
    elif kind!="none": raise APIError("cURL snippet does not support this authentication mode.")
    body=spec.body; mode=body.get("type","none")
    if mode in ("json","graphql","text"):
        value=body.get("content","")
        if not isinstance(value,str): value=json.dumps(value,ensure_ascii=False)
        if mode in ("json","graphql") and not any(k.lower()=="content-type" for k in headers): headers["Content-Type"]="application/json"
        args.extend(["--data-raw",value])
    elif mode=="form":
        for key,value in body.get("fields",[]): args.extend(["--data-urlencode",key+"="+value])
    elif mode=="multipart":
        for field in body.get("fields",[]):
            args.extend(["--form",str(field["name"])+"=@"+str(field["path"])] if field.get("type")=="file" else ["--form-string",str(field["name"])+"="+str(field.get("value",""))])
    elif mode=="binary": args.extend(["--data-binary","@"+str(body.get("path",""))])
    elif mode!="none": raise APIError("Unsupported body mode in snippet.")
    for key,value in headers.items(): args.extend(["--header",key+": "+value])
    return " ".join(shlex.quote(a) for a in args)
