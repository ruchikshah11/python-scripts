"""SYNOPSIS: API testing command-line application.
DESCRIPTION: Send HTTP requests, run collection loops, import and export reports.
EXAMPLE: python APITestingTool.py send GET https://example.com
NOTES: Use environment variables for secrets, not shell arguments.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from . import __version__
from .models import APIError,RequestSpec
from .client import ApiClient,read_file
from .workspace import load_collection,load_environment,load_data,load_json,import_postman,import_openapi,write_json
from .runner import run_collection
from .history import History
from .logging_setup import setup_logging

ROOT=Path(__file__).resolve().parent.parent


def parser():
    p=argparse.ArgumentParser(description="API Testing Tool | Local API workspace")
    p.add_argument("--version",action="version",version=__version__)
    p.add_argument("--log-dir",type=Path,default=ROOT/"Logs")
    p.add_argument("--data-dir",type=Path,default=ROOT/"Data")
    p.add_argument("--no-history",action="store_true",help="Do not retain request metadata")
    p.add_argument("--verbose",action="store_true")
    sub=p.add_subparsers(dest="command",required=True)
    def env(q):
        q.add_argument("--env",type=Path,help="Environment JSON")
        q.add_argument("--var",action="append",default=[],metavar="NAME=VALUE")
    def outputs(q):
        q.add_argument("--summary",action="store_true",help="Print JSON metadata without headers/body")
        q.add_argument("--save-response",type=Path,help="Create a new raw response file")
    send=sub.add_parser("send",help="Send a single HTTP request")
    send.add_argument("method")
    send.add_argument("url")
    send.add_argument("--name",default="CLI request")
    send.add_argument("-H","--header",action="append",default=[],metavar="NAME:VALUE")
    send.add_argument("-P","--param",action="append",default=[],metavar="NAME=VALUE")
    send.add_argument("--body-type",choices=["none","json","text","graphql","form","binary","multipart"],default="none")
    source=send.add_mutually_exclusive_group()
    source.add_argument("--body")
    source.add_argument("--body-file",type=Path)
    send.add_argument("--auth-file",type=Path,help="Auth JSON with variable references")
    send.add_argument("--checks-file",type=Path,help="JSON array of assertions")
    send.add_argument("--expect-status",type=int)
    send.add_argument("--expect-ms",type=float)
    send.add_argument("--expect-contains")
    send.add_argument("--timeout",type=float,default=30)
    send.add_argument("--max-bytes",type=int,default=5*1024*1024)
    send.add_argument("--follow-redirects",action="store_true")
    env(send); outputs(send)
    spec=sub.add_parser("send-spec",help="Send a request template JSON file")
    spec.add_argument("file",type=Path); env(spec); outputs(spec)
    run=sub.add_parser("run",help="Run a collection in order, with iterations and data rows")
    run.add_argument("file",type=Path)
    run.add_argument("--iterations",type=int)
    run.add_argument("--data",type=Path)
    run.add_argument("--delay-ms",type=int,default=0)
    run.add_argument("--stop-on-failure",action="store_true")
    run.add_argument("--reset-cookies",action="store_true")
    run.add_argument("--report",type=Path,help="Create JSON run report")
    run.add_argument("--yes",action="store_true",help="Confirm all requests may be sent repeatedly")
    env(run)
    imp=sub.add_parser("import-postman",help="Convert common Postman collection items")
    imp.add_argument("file",type=Path); imp.add_argument("output",type=Path)
    openapi=sub.add_parser("import-openapi",help="Convert common OpenAPI 3 JSON operations")
    openapi.add_argument("file",type=Path); openapi.add_argument("output",type=Path)
    curl=sub.add_parser("curl",help="Generate POSIX cURL snippet without sending")
    curl.add_argument("file",type=Path)
    hist=sub.add_parser("history"); hist.add_argument("--limit",type=int,default=50); hist.add_argument("--json",action="store_true")
    clear=sub.add_parser("clear-history"); clear.add_argument("--yes",action="store_true")
    gui=sub.add_parser("gui"); gui.add_argument("--collection",type=Path)
    mock=sub.add_parser("mock",help="Run local demonstration API (loopback only)")
    mock.add_argument("--port",type=int,default=8765)
    return p


def pair(text,separator):
    if separator not in text: raise APIError("Expected name"+separator+"value.")
    key,value=text.split(separator,1)
    if not key.strip(): raise APIError("Name cannot be empty.")
    return [key.strip(),value.strip() if separator==":" else value]


def vars_for(args):
    values=load_environment(args.env) if args.env else {}
    values.update(dict(pair(x,"=") for x in args.var))
    return values


def direct_spec(args):
    kind=args.body_type
    if kind=="none":
        if args.body is not None or args.body_file: raise APIError("Choose a body type when supplying body content.")
        body={"type":"none"}
    elif kind=="binary":
        if not args.body_file: raise APIError("Binary body requires --body-file.")
        body={"type":"binary","path":str(args.body_file)}
    else:
        text=read_file(args.body_file).decode("utf-8") if args.body_file else (args.body or "")
        body={"type":kind,"content":text}
        if kind in ("multipart","form"):
            body={"type":kind,"fields":json.loads(text)}
    headers={}
    for value in args.header:
        k,v=pair(value,":")
        if k.lower() in (x.lower() for x in headers): raise APIError("Duplicate header.")
        headers[k]=v
    checks=load_json(args.checks_file) if args.checks_file else []
    if not isinstance(checks,list): raise APIError("Checks file must contain a JSON array.")
    if args.expect_status is not None: checks.append({"type":"status","equals":args.expect_status})
    if args.expect_ms is not None: checks.append({"type":"max_ms","value":args.expect_ms})
    if args.expect_contains is not None: checks.append({"type":"contains","text":args.expect_contains})
    return RequestSpec.load({"name":args.name,"method":args.method,"url":args.url,"headers":headers,
        "params":[pair(x,"=") for x in args.param],"body":body,"checks":checks,
        "auth":load_json(args.auth_file) if args.auth_file else {"type":"none"},
        "timeout":args.timeout,"max_bytes":args.max_bytes,"follow_redirects":args.follow_redirects})


def dump(value):
    print(json.dumps(value,indent=2,ensure_ascii=True))


def safe_terminal(value):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]",lambda m:"\\x{:02x}".format(ord(m.group())),str(value))


def show_result(result,args):
    if args.summary:
        dump(result.summary())
    elif result.error:
        print("Error: "+result.error,file=sys.stderr)
    else:
        r=result.response
        print("HTTP {} {} | {:.2f} ms | {} captured bytes{}".format(r.status,safe_terminal(r.reason),r.elapsed_ms,r.size," (truncated)" if r.truncated else ""))
        for k,v in r.headers: print("{}: {}".format(safe_terminal(k),safe_terminal(v)))
        print("\n"+safe_terminal(r.pretty()))
        for check in result.checks: print("[{}] {}: {}".format("PASS" if check.passed else "FAIL",check.description,check.detail))
    if args.save_response and result.response:
        with args.save_response.open("xb") as stream: stream.write(result.response.body)
        print("Captured response bytes saved (may be truncated).",file=sys.stderr)


def confirm(yes,message):
    if yes: return
    if not sys.stdin.isatty(): raise APIError("Non-interactive operation requires --yes.")
    if input(message+" [y/N] ").lower().strip() not in ("y","yes"): raise APIError("Cancelled.")


def main(argv=None):
    args=parser().parse_args(argv)
    logger=None
    try:
        logger=setup_logging(args.log_dir,args.verbose)
        logger.info("CLI started: %s",args.command)
        cid=logger.extra["correlation_id"]
        history=None if args.no_history else History(args.data_dir/"history.sqlite3")
        def remember(r):
            if history:
                try: history.add(r,cid)
                except Exception: logger.warning("Could not persist history metadata")
        if args.command=="mock":
            from .mock_server import serve
            serve(args.port)
            return 0
        if args.command=="curl":
            from .snippets import curl_template
            print(curl_template(RequestSpec.load(load_json(args.file))))
            return 0
        if args.command in ("import-postman","import-openapi"):
            collection,warnings=(import_postman if args.command=="import-postman" else import_openapi)(args.file)
            collection.save(args.output)
            print("Imported {} requests. Review URLs, auth, file paths and skipped scripts before sending.".format(len(collection.requests)))
            for warning in warnings: print("Warning: "+warning,file=sys.stderr)
            return 0
        if args.command in ("history","clear-history"):
            if history is None: raise APIError("History disabled.")
            if args.command=="clear-history":
                confirm(args.yes,"Delete all local request history?")
                history.clear()
                print("History cleared.")
            else:
                rows=history.list(args.limit)
                if args.json: dump(rows)
                else:
                    for row in rows: print("{} | {} | {} | {} | {}".format(row["timestamp"],row["method"],row["origin"],row["status"],"PASS" if row["passed"] else "FAIL"))
            return 0
        client=ApiClient(logger)
        if args.command=="gui":
            from .gui import launch
            launch(client,history,logger,args.collection)
            return 0
        if args.command in ("send","send-spec"):
            spec=direct_spec(args) if args.command=="send" else RequestSpec.load(load_json(args.file))
            result=client.execute(spec,vars_for(args))
            remember(result); show_result(result,args)
            return 0 if result.passed else 1
        if args.command=="run":
            collection=load_collection(args.file)
            rows=load_data(args.data) if args.data else None
            confirm(args.yes,"Send every request in this collection, potentially repeatedly? Review destinations and uploads first.")
            def on_result(r):
                remember(r)
                print("Iteration {} | {} | {} | {} | {}".format(r.iteration,r.method,r.name,
                      r.response.status if r.response else r.error,"PASS" if r.passed else "FAIL"))
            results=run_collection(client,collection,vars_for(args),rows,args.iterations,args.stop_on_failure,
                                   args.delay_ms,args.reset_cookies,on_result)
            report={"collection":collection.name,"total":len(results),"passed":sum(r.passed for r in results),
                    "failed":sum(not r.passed for r in results),"results":[r.summary() for r in results]}
            if args.report: write_json(args.report,report)
            print("Total: {} | Passed: {} | Failed: {}".format(report["total"],report["passed"],report["failed"]))
            return 1 if report["failed"] else 0
    except KeyboardInterrupt:
        if logger: logger.warning("Interrupted")
        print("Interrupted. A request may already have reached the server.",file=sys.stderr)
        return 130
    except Exception as exc:
        if logger: logger.error("Operation failed (%s)",type(exc).__name__)
        safe=str(exc) if isinstance(exc,APIError) else ("Operation failed ("+type(exc).__name__+"). Check input and file permissions.")
        print("Error: "+safe,file=sys.stderr)
        if logger: print("CorrelationID: "+logger.extra["correlation_id"],file=sys.stderr)
        return 1
    finally:
        if logger:
            for handler in list(logger.logger.handlers):
                handler.close(); logger.logger.removeHandler(handler)
