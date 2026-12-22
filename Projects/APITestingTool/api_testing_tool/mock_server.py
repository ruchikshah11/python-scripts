"""SYNOPSIS: Loopback demo HTTP API.
DESCRIPTION: Local practice endpoints for collection runner and authentication.
EXAMPLE: python APITestingTool.py mock --port 8765
NOTES: Development/demo only; binds to 127.0.0.1.
"""
import json
import urllib.parse
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer


class DemoHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def handle_api(self):
        path=urllib.parse.urlsplit(self.path)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<=length<=1024*1024:
                self.send_error(413); return
            body=self.rfile.read(length)
        except ValueError:
            self.send_error(400); return
        status=200
        headers={}
        if path.path=="/health": result={"status":"ok"}
        elif path.path=="/users":
            if self.command=="POST":
                status=201; result={"id":42,"created":True}
            else: result={"users":[{"id":42,"name":"Demo User"}]}
        elif path.path=="/users/42": result={"id":42,"name":"Demo User"}
        elif path.path=="/auth":
            status=200 if self.headers.get("Authorization")=="Bearer demo-token" else 401
            result={"authenticated":status==200}
        elif path.path=="/cookie":
            headers["Set-Cookie"]="demo=active; Path=/; HttpOnly"
            result={"set":True}
        elif path.path=="/cookie-check": result={"cookie":self.headers.get("Cookie","")}
        elif path.path=="/token": result={"access_token":"demo-token","token_type":"Bearer"}
        elif path.path=="/graphql": result={"data":{"hello":"Hello from demo API"}}
        elif path.path=="/echo":
            result={"method":self.command,"query":urllib.parse.parse_qs(path.query),"body":body.decode("utf-8",errors="replace")}
        elif path.path.startswith("/status/"):
            try: status=int(path.path.split("/")[-1])
            except ValueError: status=400
            if not 200<=status<=599: status=400
            result={"status":status}
        else: status=404; result={"error":"not found"}
        payload=json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(payload)))
        for k,v in headers.items(): self.send_header(k,v)
        self.end_headers()
        if self.command!="HEAD" and status not in (204,304):
            try: self.wfile.write(payload)
            except (BrokenPipeError,ConnectionResetError): pass
    do_GET=do_POST=do_PUT=do_PATCH=do_DELETE=do_HEAD=do_OPTIONS=handle_api


def serve(port=8765):
    if not 1<=port<=65535: raise ValueError("Invalid port.")
    with ThreadingHTTPServer(("127.0.0.1",port),DemoHandler) as server:
        print("Demo API: http://127.0.0.1:{} (Ctrl+C to stop)".format(port),flush=True)
        server.serve_forever()
