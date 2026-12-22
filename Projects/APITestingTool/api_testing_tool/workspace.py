"""SYNOPSIS: Saved collections, environments and Postman collection import.
DESCRIPTION: Native JSON files and common Postman v2.1 request structures.
EXAMPLE: load_collection(Path("examples/demo.collection.json"))
NOTES: Review imported requests before sending; scripts are not executed.
"""
import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from .models import APIError, RequestSpec

MAX_JSON_FILE=20*1024*1024


def load_json(path):
    try:
        with Path(path).open("rb") as stream:
            raw=stream.read(MAX_JSON_FILE+1)
        if len(raw)>MAX_JSON_FILE: raise APIError("JSON file exceeds 20 MiB.")
        return json.loads(raw.decode("utf-8-sig"))
    except (OSError,ValueError,UnicodeError,RecursionError) as exc:
        raise APIError("Could not read valid UTF-8 JSON file.") from exc


def write_json(path,value):
    path=Path(path)
    # Serialize first; refuse overwrite even if a native file dialog offered it.
    encoded=json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n"
    with path.open("x",encoding="utf-8") as stream:
        stream.write(encoded)
    return path.resolve()


def variables(value):
    if not isinstance(value,dict) or not all(isinstance(k,str) and isinstance(v,(str,int,float,bool)) for k,v in value.items()):
        raise APIError("Variables must be an object of scalar values.")
    return {k:str(v) for k,v in value.items()}


@dataclass
class Collection:
    name: str="Untitled collection"
    requests: list=field(default_factory=list)
    variables: dict=field(default_factory=dict)

    def save(self,path):
        return write_json(path,{"version":1,"name":self.name,"variables":self.variables,
                                "requests":[asdict(r) for r in self.requests]})


def load_collection(path):
    obj=load_json(path)
    if not isinstance(obj,dict) or obj.get("version")!=1 or not isinstance(obj.get("requests"),list):
        raise APIError("Not a native version-1 collection; use import-postman for Postman JSON.")
    name=obj.get("name","Untitled collection")
    if not isinstance(name,str): raise APIError("Collection name must be a string.")
    return Collection(name,[RequestSpec.load(r) for r in obj["requests"]],variables(obj.get("variables",{})))


def load_environment(path):
    obj=load_json(path)
    if not isinstance(obj,dict): raise APIError("Environment must be a JSON object.")
    # Postman exported environment format.
    if isinstance(obj.get("values"),list):
        return {item["key"]:str(item.get("value","")) for item in obj["values"]
                if isinstance(item,dict) and isinstance(item.get("key"),str) and item.get("enabled",True)}
    return variables(obj.get("variables",obj))


def load_data(path):
    path=Path(path)
    if path.suffix.lower()==".csv":
        if path.stat().st_size>MAX_JSON_FILE: raise APIError("Data file exceeds 20 MiB.")
        with path.open(encoding="utf-8-sig",newline="") as stream:
            rows=[variables({k:v for k,v in row.items() if k is not None and v is not None})
                  for row in csv.DictReader(stream)]
    else:
        rows=load_json(path)
        if not isinstance(rows,list): raise APIError("Iteration data must be a JSON array or CSV.")
        rows=[variables(row) for row in rows]
    if not rows: raise APIError("Iteration data file is empty.")
    if len(rows)>10000: raise APIError("Iteration data limit is 10000 rows.")
    return rows


def _pairs(items):
    return [[str(x.get("key","")),str(x.get("value",""))] for x in (items or [])
            if isinstance(x,dict) and not x.get("disabled")]


def _auth(obj,warnings):
    if not obj or obj.get("type") in ("noauth","none",None): return {"type":"none"}
    kind=obj.get("type")
    values=dict(_pairs(obj.get(kind,[])))
    if kind=="basic": return {"type":"basic","username":values.get("username",""),"password":values.get("password","")}
    if kind=="bearer": return {"type":"bearer","token":values.get("token","")}
    if kind=="apikey": return {"type":"api_key","name":values.get("key",""),"value":values.get("value",""),"in":values.get("in","header")}
    if kind=="oauth2" and values.get("accessToken"): return {"type":"bearer","token":values["accessToken"]}
    warnings.append("Unsupported auth type imported as blocked: "+str(kind))
    return {"type":"unsupported"}


def import_postman(path):
    obj=load_json(path)
    if not isinstance(obj,dict) or not isinstance(obj.get("item"),list):
        raise APIError("Expected a Postman collection JSON export.")
    warnings=[]
    info=obj.get("info",{})
    collection=Collection(str(info.get("name","Imported collection")) if isinstance(info,dict) else "Imported collection",
                          variables=dict(_pairs(obj.get("variable",[]))))
    def visit(items,prefix="",inherited=None,depth=0):
        if depth>40: raise APIError("Collection folder nesting exceeds 40.")
        for item in items:
            if not isinstance(item,dict): continue
            name=prefix+str(item.get("name","Untitled"))
            if item.get("event"): warnings.append("Scripts skipped: "+name)
            effective=item.get("auth") or inherited
            if isinstance(item.get("item"),list):
                visit(item["item"],name+"/",effective,depth+1)
                continue
            request=item.get("request")
            if isinstance(request,str): request={"url":request,"method":"GET"}
            if not isinstance(request,dict): continue
            url=request.get("url","")
            params=[]
            if isinstance(url,dict):
                raw=url.get("raw","")
                if not raw:
                    warnings.append("Missing raw URL: "+name)
                if isinstance(url.get("query"),list):
                    params=_pairs(url["query"])
                    raw=raw.split("?")[0]
                url=raw
            headers={}
            for key,value in _pairs(request.get("header",[])):
                if key.lower() in (k.lower() for k in headers): warnings.append("Duplicate header collapsed: "+name)
                headers[key]=value
            source=request.get("body") or {}
            body={"type":"none"}
            if not source.get("disabled"):
                mode=source.get("mode")
                if mode=="raw":
                    language=(source.get("options") or {}).get("raw",{}).get("language")
                    is_json=(language=="json" or any(k.lower()=="content-type" and "json" in v.lower() for k,v in headers.items()))
                    body={"type":"json" if is_json else "text","content":source.get("raw","")}
                elif mode=="urlencoded":
                    body={"type":"form","fields":_pairs(source.get("urlencoded"))}
                elif mode=="graphql":
                    raw=source.get("graphql",{})
                    try:
                        vals=raw.get("variables") or {}
                        if isinstance(vals,str): vals=json.loads(vals)
                        body={"type":"graphql","content":{"query":raw.get("query",""),"variables":vals}}
                    except (ValueError,AttributeError):
                        body={"type":"unsupported"}; warnings.append("GraphQL variables require review: "+name)
                elif mode=="formdata":
                    fields=[]
                    for f in source.get("formdata",[]):
                        if f.get("disabled"): continue
                        if f.get("type")=="file":
                            warnings.append("Review imported local upload file before sending: "+name)
                            src=f.get("src","")
                            for entry in (src if isinstance(src,list) else [src]):
                                fields.append({"name":str(f.get("key","")),"type":"file","path":str(entry)})
                        else: fields.append({"name":str(f.get("key","")),"type":"text","value":str(f.get("value",""))})
                    body={"type":"multipart","fields":fields}
                    headers={k:v for k,v in headers.items() if k.lower()!="content-type"}
                elif mode=="file":
                    body={"type":"binary","path":str((source.get("file") or {}).get("src",""))}
                    warnings.append("Review imported local binary upload before sending: "+name)
                elif mode:
                    warnings.append("Unsupported body mode blocked: "+name)
                    body={"type":"unsupported"}
            collection.requests.append(RequestSpec.load({"name":name,"method":str(request.get("method","GET")),
                "url":str(url),"params":params,"headers":headers,"body":body,
                "auth":_auth(request.get("auth") if request.get("auth") is not None else effective,warnings)}))
    if obj.get("event"): warnings.append("Collection-level scripts skipped.")
    visit(obj["item"],inherited=obj.get("auth"))
    return collection,warnings


def import_openapi(path):
    """Create request templates from OpenAPI 3 JSON paths; no remote ref resolution."""
    import re
    obj=load_json(path)
    if not isinstance(obj,dict) or not str(obj.get("openapi","")).startswith("3.") or not isinstance(obj.get("paths"),dict):
        raise APIError("Expected an OpenAPI 3.x JSON document.")
    info=obj.get("info") or {}
    collection=Collection(str(info.get("title","OpenAPI collection")))
    warnings=[]
    servers=obj.get("servers") or []
    base=servers[0].get("url","") if servers and isinstance(servers[0],dict) else ""
    if base:
        for key,v in (servers[0].get("variables") or {}).items():
            if isinstance(v,dict) and "default" in v: base=base.replace("{"+key+"}",str(v["default"]))
    collection.variables["baseUrl"]=base if base.startswith(("http://","https://")) else "http://localhost:8765"+base
    if not base.startswith(("http://","https://")): warnings.append("Review baseUrl; source server is relative or missing.")
    for route,path_item in obj["paths"].items():
        if not isinstance(path_item,dict): continue
        if "$ref" in path_item:
            warnings.append("Path reference skipped: "+route); continue
        for method,op in path_item.items():
            if method.lower() not in ("get","post","put","patch","delete","head","options","trace") or not isinstance(op,dict): continue
            name=str(op.get("summary") or op.get("operationId") or method.upper()+" "+route)
            if op.get("servers") or path_item.get("servers"): warnings.append("Operation/path server override needs review: "+name)
            params=[]; headers={}
            url="{{baseUrl}}"+re.sub(r"\{([^{}]+)\}",r"{{\1}}",route)
            for param in (path_item.get("parameters") or [])+(op.get("parameters") or []):
                if not isinstance(param,dict): continue
                if "$ref" in param:
                    warnings.append("Parameter reference skipped: "+name); continue
                key=param.get("name")
                if not isinstance(key,str): continue
                schema=param.get("schema") or {}
                sample=param.get("example",schema.get("example",schema.get("default","{{"+key+"}}")))
                value=str(sample) if not isinstance(sample,(list,dict)) else json.dumps(sample)
                if param.get("in")=="query": params.append([key,value])
                elif param.get("in")=="header": headers[key]=value
                elif param.get("in")=="path" and not value.startswith("{{"):
                    collection.variables.setdefault(key,value)
            body={"type":"none"}
            content=(op.get("requestBody") or {}).get("content") or {}
            if "application/json" in content and isinstance(content["application/json"],dict):
                item=content["application/json"]
                example=item.get("example",(item.get("schema") or {}).get("example",{}))
                body={"type":"json","content":example}
                if example=={}: warnings.append("JSON schema requires body review: "+name)
            elif content:
                warnings.append("Unsupported OpenAPI request body requires review: "+name)
                body={"type":"unsupported"}
            auth={"type":"none"}
            if op.get("security",obj.get("security")):
                auth={"type":"unsupported"}
                warnings.append("Configure declared OpenAPI security manually: "+name)
            collection.requests.append(RequestSpec(name=name,method=method.upper(),url=url,headers=headers,params=params,body=body,auth=auth))
    return collection,warnings
