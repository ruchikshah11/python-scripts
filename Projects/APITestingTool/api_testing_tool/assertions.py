"""SYNOPSIS: Declarative HTTP response assertions.
DESCRIPTION: Status, elapsed time, header, text, JSON pointer and size checks.
EXAMPLE: {"type":"json","pointer":"/data/0/id","equals":1}
NOTES: No arbitrary code execution.
"""
import json
from .models import CheckResult, APIError


def pointer_value(document, pointer):
    if pointer == "":
        return document
    if not isinstance(pointer,str) or not pointer.startswith("/"):
        raise ValueError("JSON pointer must start with /.")
    for part in pointer.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            if not part.isdigit() or (len(part)>1 and part[0]=="0"):
                raise KeyError(part)
            document = document[int(part)]
        elif isinstance(document, dict):
            document = document[part]
        else:
            raise KeyError(part)
    return document


def equal_json(a,b):
    if isinstance(a,bool) or isinstance(b,bool):
        return type(a) is type(b) and a==b
    if isinstance(a,dict) and isinstance(b,dict):
        return a.keys()==b.keys() and all(equal_json(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):
        return len(a)==len(b) and all(equal_json(x,y) for x,y in zip(a,b))
    return a==b


def evaluate(response, checks):
    results=[]
    for check in checks:
        kind=check.get("type")
        title = "Status equals" if kind=="status" else {"header":"Header equals","contains":"Body contains",
             "json":"JSON pointer equals","exists":"JSON pointer exists","max_ms":"Maximum response time",
             "max_bytes":"Maximum captured body size"}.get(kind,"Unsupported check")
        try:
            if kind=="status":
                expected=check["equals"]
                if not isinstance(expected,int) or isinstance(expected,bool) or not 100<=expected<=599:
                    raise ValueError("Expected status must be an integer between 100 and 599.")
                ok=response.status==expected
                detail="Expected {}; received {}.".format(expected,response.status)
            elif kind=="header":
                name=check["name"]
                if not isinstance(name,str) or not isinstance(check["equals"],str):
                    raise ValueError("Header names and expected values must be text.")
                ok=any(k.lower()==name.lower() and v==check["equals"] for k,v in response.headers)
                detail="Header matched." if ok else "Header did not match or was absent."
            elif kind=="contains":
                if response.truncated: raise APIError("Body truncated; increase response limit.")
                expected=check["text"]
                if not isinstance(expected,str): raise ValueError("Expected text must be a string.")
                ok=expected in response.text()
                detail="Substring found." if ok else "Substring not found."
            elif kind in ("json","exists"):
                if response.truncated: raise APIError("Body truncated; increase response limit.")
                value=pointer_value(json.loads(response.text()),check["pointer"])
                ok=True if kind=="exists" else equal_json(value,check["equals"])
                detail="JSON pointer matched." if ok else "JSON value did not match."
            elif kind in ("max_ms","max_bytes"):
                limit=check["value"]
                if isinstance(limit,bool) or not isinstance(limit,(int,float)) or limit<0:
                    raise ValueError("Limit must be a non-negative number.")
                actual=response.elapsed_ms if kind=="max_ms" else len(response.body)
                ok=actual<=limit and (kind!="max_bytes" or not response.truncated)
                detail="Measured {:.2f}; limit {}.".format(actual,limit)
            else:
                raise ValueError("Unknown assertion type.")
        except (KeyError, IndexError, ValueError, TypeError, APIError, RecursionError):
            ok=False
            detail="Assertion could not be evaluated: check fields, response type, pointer or truncation."
        results.append(CheckResult(title,ok,detail))
    return results
