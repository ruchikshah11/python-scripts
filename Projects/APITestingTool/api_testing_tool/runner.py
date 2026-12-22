"""SYNOPSIS: Data-driven collection runner.
DESCRIPTION: Iterations, CSV/JSON row variables, request chaining and reports.
EXAMPLE: run_collection(client, collection, iterations=3)
NOTES: No automatic retry or arbitrary scripts; each iteration may mutate server data.
"""
import json
import time
from .models import APIError, CheckResult
from .assertions import pointer_value


def run_collection(client,collection,environment=None,rows=None,iterations=None,
                   stop_on_failure=False,delay_ms=0,reset_cookies=False,on_result=None,should_stop=None):
    if not collection.requests: raise APIError("Collection has no requests.")
    rows=rows or [{}]
    count=len(rows) if iterations is None else iterations
    if isinstance(count,bool) or not isinstance(count,int) or not 1<=count<=10000:
        raise APIError("Iterations must be between 1 and 10000.")
    if count*len(collection.requests)>50000:
        raise APIError("Run limit is 50000 total requests.")
    if not 0<=delay_ms<=60000: raise APIError("Delay must be between 0 and 60000 milliseconds.")
    results=[]
    for index in range(count):
        if reset_cookies: client.clear_cookies()
        values=dict(collection.variables)
        values.update(environment or {})
        values.update(rows[index%len(rows)])
        values["iteration"]=str(index+1)
        for spec in collection.requests:
            if should_stop and should_stop(): return results
            result=client.execute(spec,values,iteration=index+1)
            if result.passed and spec.captures:
                for capture in spec.captures:
                    try:
                        if result.response.truncated: raise ValueError()
                        name=capture["name"]
                        if not isinstance(name,str) or not name: raise ValueError()
                        pointer=capture["pointer"]
                        value=pointer_value(json.loads(result.response.text()),pointer)
                        values[name]=value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,separators=(",",":"))
                        result.checks.append(CheckResult("Capture variable",True,"Captured for this iteration."))
                    except (KeyError,IndexError,ValueError,TypeError,APIError):
                        result.checks.append(CheckResult("Capture variable",False,"Could not capture JSON value."))
            results.append(result)
            if on_result: on_result(result)
            # Collection reports retain metadata, not potentially massive response bodies.
            if result.response:
                result.response.captured_bytes=len(result.response.body)
                result.response.body=b""
                result.response.headers=[]
            if stop_on_failure and not result.passed: return results
            if delay_ms and not (should_stop and should_stop()): time.sleep(delay_ms/1000)
    return results
