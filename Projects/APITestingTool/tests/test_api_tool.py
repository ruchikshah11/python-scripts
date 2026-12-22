"""SYNOPSIS: Unit and local HTTP integration tests.
DESCRIPTION: Validate real HTTP methods, auth, collections, runner, history and CLI.
EXAMPLE: python -m unittest discover -s tests -v
NOTES: Uses temporary files and loopback servers; no internet required.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch

from api_testing_tool.models import RequestSpec,Response,APIError
from api_testing_tool.client import ApiClient,origin
from api_testing_tool.assertions import evaluate,pointer_value
from api_testing_tool.runner import run_collection
from api_testing_tool.workspace import Collection,load_collection,load_environment,load_data,import_postman,import_openapi,write_json
from api_testing_tool.history import History
from api_testing_tool.logging_setup import setup_logging
from api_testing_tool.mock_server import DemoHandler

ROOT=Path(__file__).resolve().parent.parent


class Handler(DemoHandler):
    def handle_api(self):
        if self.path=="/big":
            body=b"a"*300
            self.send_response(200); self.send_header("Content-Type","text/plain"); self.send_header("Content-Length",str(len(body))); self.end_headers()
            self.wfile.write(body); return
        if self.path in ("/redirect","/cross"):
            self.send_response(302)
            self.send_header("Location","/health" if self.path=="/redirect" else "http://localhost:{}/health".format(self.server.server_port))
            self.send_header("Content-Length","0"); self.end_headers(); return
        if self.path=="/slow":
            time.sleep(.25)
            try: self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
            except OSError: pass
            return
        if self.path=="/inspect":
            size=int(self.headers.get("Content-Length","0"))
            data=self.rfile.read(size)
            result={"method":self.command,"authorization":self.headers.get("Authorization",""),"api_key":self.headers.get("X-Api-Key",""),
                    "content_type":self.headers.get("Content-Type",""),"body":data.decode("utf-8",errors="replace")}
            payload=json.dumps(result).encode()
            self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(payload))); self.end_headers()
            if self.command!="HEAD": self.wfile.write(payload)
            return
        super().handle_api()
    do_GET=do_POST=do_PATCH=do_PUT=do_DELETE=do_HEAD=do_OPTIONS=handle_api


class UnitTests(unittest.TestCase):
    def test_variables(self):
        spec=RequestSpec(url="{{base}}/x",headers={"X-Key":"{{secret}}"})
        with patch.dict(os.environ,{"secret":"abc"}):
            resolved=spec.resolved({"base":"http://example.test"})
        self.assertEqual(resolved.url,"http://example.test/x")
        self.assertEqual(resolved.headers["X-Key"],"abc")
        self.assertEqual(spec.headers["X-Key"],"{{secret}}")
        with self.assertRaises(APIError): spec.resolved({})

    def test_invalid_request_model(self):
        for value in ({"timeout":0},{"max_bytes":0},{"follow_redirects":"true"},{"headers":{"X":1}},{"params":[["a"]]}):
            with self.assertRaises(APIError): RequestSpec.load(value)

    def test_origin(self):
        for url in ("file:///etc/passwd","https://user:pwd@example.com","http://a/x#f","http://a/ x","http://a:99999/"):
            with self.assertRaises(APIError): origin(url)
        self.assertEqual(origin("https://example.com/x?q=secret"),"https://example.com")

    def test_json_pointer(self):
        self.assertEqual(pointer_value({"a/b":{"~":[1,2]}},"/a~1b/~0/1"),2)
        with self.assertRaises(KeyError): pointer_value([], "/-1")

    def test_assertions(self):
        r=Response(200,"OK",[["Content-Type","application/json"],["X-Id","42"]],b'{"enabled":true,"id":42}',2)
        checks=evaluate(r,[{"type":"status","equals":200},{"type":"header","name":"x-id","equals":"42"},
                           {"type":"json","pointer":"/id","equals":42},{"type":"json","pointer":"/enabled","equals":1},
                           {"type":"exists","pointer":"/absent"},{"type":"contains","text":"enabled"},{"type":"max_ms","value":5}])
        self.assertEqual([c.passed for c in checks],[True,True,True,False,False,True,True])

    def test_collection_roundtrip_and_env(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            coll=Collection("test",[RequestSpec(url="{{base}}/api")],{"base":"https://example.test"})
            output=root/"collection.json"; coll.save(output)
            self.assertEqual(load_collection(output).requests[0].url,"{{base}}/api")
            with self.assertRaises(FileExistsError): coll.save(output)
            env=root/"env.json"; write_json(env,{"values":[{"key":"x","value":"yes","enabled":True},{"key":"y","enabled":False}]})
            self.assertEqual(load_environment(env),{"x":"yes"})
            data=root/"data.csv"; data.write_text("name,id\nAlice,1\nBob,2\n",encoding="utf-8")
            self.assertEqual(load_data(data)[1]["name"],"Bob")

    def test_postman_import_inheritance_and_skip(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"postman.json"
            write_json(path,{"info":{"name":"Demo"},"auth":{"type":"bearer","bearer":[{"key":"token","value":"{{token}}"}]},
             "item":[{"name":"folder","item":[{"name":"get","event":[{"listen":"test"}],
              "request":{"method":"GET","url":{"raw":"{{url}}?a=1&skip=2","query":[{"key":"a","value":"1"},{"key":"skip","value":"2","disabled":True}]}}}]}]})
            c,warnings=import_postman(path)
            self.assertEqual(c.requests[0].name,"folder/get")
            self.assertEqual(c.requests[0].auth["token"],"{{token}}")
            self.assertEqual(c.requests[0].params,[["a","1"]])
            self.assertEqual(c.requests[0].url,"{{url}}")
            self.assertEqual(len(warnings),1)

    def test_openapi_import(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"openapi.json"
            write_json(path,{"openapi":"3.0.3","info":{"title":"Example"},"servers":[{"url":"https://example.test"}],
               "paths":{"/users/{id}":{"get":{"parameters":[{"name":"id","in":"path","schema":{"default":42}},
                  {"name":"page","in":"query","schema":{"default":1}}]}}}})
            coll,warnings=import_openapi(path)
            self.assertEqual(coll.requests[0].url,"{{baseUrl}}/users/{{id}}")
            self.assertEqual(coll.variables["id"],"42")
            self.assertEqual(coll.requests[0].params,[["page","1"]])

    def test_curl_snippet(self):
        import shlex
        from api_testing_tool.snippets import curl_template
        spec=RequestSpec(url="https://example.test/{{path}}",params=[["a","space here"]],
                         auth={"type":"api_key","name":"key","value":"{{TOKEN}}","in":"query"})
        args=shlex.split(curl_template(spec))
        self.assertIn("--globoff",args)
        self.assertIn("https://example.test/{{path}}?a=space+here&key={{TOKEN}}",args)

    def test_logging_correlation(self):
        with tempfile.TemporaryDirectory() as d:
            logger=setup_logging(Path(d))
            logger.info("Test")
            for h in list(logger.logger.handlers): h.close(); logger.logger.removeHandler(h)
            text=next(Path(d).glob("*.log")).read_text()
            self.assertIn("CorrelationID="+logger.extra["correlation_id"],text)


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start()
        cls.base="http://127.0.0.1:"+str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()

    def setUp(self): self.client=ApiClient()

    def send(self,path,**kwargs): return self.client.execute(RequestSpec(url=self.base+path,**kwargs))

    def test_get_json_query(self):
        r=self.send("/echo",params=[["tag","a b"],["tag","x&y"]])
        self.assertTrue(r.passed,r.error)
        self.assertEqual(json.loads(r.response.text())["query"]["tag"],["a b","x&y"])

    def test_http_methods(self):
        for method in ("POST","PUT","PATCH","DELETE","OPTIONS"):
            r=self.send("/inspect",method=method,body={"type":"json","content":{"value":7}})
            self.assertTrue(r.passed,r.error)
            data=json.loads(r.response.text())
            self.assertEqual(data["method"],method)
            self.assertEqual(json.loads(data["body"]),{"value":7})
        r=self.send("/health",method="HEAD")
        self.assertEqual(r.response.size,0)

    def test_auth_types(self):
        for auth,field,value in [
          ({"type":"bearer","token":"demo"},"authorization","Bearer demo"),
          ({"type":"basic","username":"a","password":"b"},"authorization","Basic YTpi"),
          ({"type":"api_key","name":"X-Api-Key","value":"v","in":"header"},"api_key","v")]:
            r=self.send("/inspect",auth=auth)
            self.assertTrue(r.passed,r.error)
            self.assertEqual(json.loads(r.response.text())[field],value)
        r=self.send("/echo",auth={"type":"api_key","name":"key","value":"secret","in":"query"})
        self.assertEqual(json.loads(r.response.text())["query"]["key"],["secret"])

    def test_oauth(self):
        r=self.send("/auth",auth={"type":"oauth2","token_url":self.base+"/token","client_id":"a","client_secret":"b"})
        self.assertTrue(r.passed,r.error)

    def test_form_graphql_binary_multipart(self):
        r=self.send("/inspect",method="POST",body={"type":"form","fields":[["name","hello world"]]})
        self.assertEqual(json.loads(r.response.text())["body"],"name=hello+world")
        r=self.send("/graphql",method="POST",body={"type":"graphql","content":{"query":"{ hello }"}})
        self.assertTrue(r.passed,r.error)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"upload.txt"; path.write_text("upload-example")
            r=self.send("/inspect",method="POST",body={"type":"binary","path":str(path)})
            self.assertEqual(json.loads(r.response.text())["body"],"upload-example")
            r=self.send("/inspect",method="POST",body={"type":"multipart","fields":[{"name":"file","type":"file","path":str(path)}]})
            data=json.loads(r.response.text()); self.assertIn("multipart/form-data; boundary=",data["content_type"]); self.assertIn("upload-example",data["body"])

    def test_cookie_session(self):
        self.send("/cookie")
        r=self.send("/cookie-check")
        self.assertIn("demo=active",json.loads(r.response.text())["cookie"])
        self.client.clear_cookies()
        self.assertEqual(json.loads(self.send("/cookie-check").response.text())["cookie"],"")

    def test_redirect_policy(self):
        self.assertEqual(self.send("/redirect").response.status,302)
        self.assertEqual(self.send("/redirect",follow_redirects=True).response.status,200)
        self.assertEqual(self.send("/cross",follow_redirects=True).response.status,302)
        self.assertEqual(self.send("/redirect",method="POST",follow_redirects=True).response.status,302)

    def test_expected_error_status(self):
        self.assertFalse(self.send("/status/404").passed)
        self.assertTrue(self.send("/status/404",checks=[{"type":"status","equals":404}]).passed)

    def test_response_limit(self):
        r=self.send("/big",max_bytes=10,checks=[{"type":"contains","text":"a"}])
        self.assertTrue(r.response.truncated); self.assertEqual(r.response.size,10); self.assertFalse(r.passed)

    def test_timeout_and_invalid_header(self):
        r=self.send("/slow",timeout=.1)
        self.assertFalse(r.passed); self.assertIn("timed out",r.error)
        r=self.send("/health",headers={"X-Invalid":"a\r\nInjected: b"})
        self.assertFalse(r.passed); self.assertIn("control",r.error)

    def test_runner_iterations_capture_and_data(self):
        c=Collection("chain",[RequestSpec(name="create",url=self.base+"/users",method="POST",captures=[{"name":"userId","pointer":"/id"}]),
                              RequestSpec(name="read",url=self.base+"/users/{{userId}}",checks=[{"type":"json","pointer":"/id","equals":42}]),
                              RequestSpec(name="data",url=self.base+"/echo",params=[["name","{{name}}"]],checks=[{"type":"json","pointer":"/query/name/0","equals":"{{name}}"}])])
        results=run_collection(self.client,c,rows=[{"name":"Alice"},{"name":"Bob"}])
        self.assertEqual(len(results),6); self.assertTrue(all(r.passed for r in results))
        self.assertEqual([r.iteration for r in results],[1,1,1,2,2,2])
        self.assertGreater(results[0].response.size,0); self.assertEqual(results[0].response.body,b"")

    def test_runner_stop_and_cancel(self):
        c=Collection("fail",[RequestSpec(url=self.base+"/status/500"),RequestSpec(url=self.base+"/health")])
        self.assertEqual(len(run_collection(self.client,c,iterations=3,stop_on_failure=True)),1)
        self.assertEqual(run_collection(self.client,c,iterations=2,should_stop=lambda:True),[])

    def test_history_no_secret(self):
        with tempfile.TemporaryDirectory() as d:
            history=History(Path(d)/"history.sqlite3")
            r=self.send("/echo",params=[["token","private-token"]],auth={"type":"bearer","token":"private-bearer"})
            history.add(r,"cid")
            record=history.list()[0]
            self.assertEqual(record["origin"],self.base)
            self.assertNotIn("private-token",str(record)); self.assertNotIn("private-bearer",str(record))
            history.clear(); self.assertEqual(history.list(),[])

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            base=[sys.executable,str(ROOT/"APITestingTool.py"),"--log-dir",str(root/"Logs"),"--data-dir",str(root/"Data")]
            proc=subprocess.run(base+["send","GET",self.base+"/health","--expect-status","200","--summary"],capture_output=True,text=True,check=True)
            self.assertTrue(json.loads(proc.stdout)["passed"])
            coll=Collection("test",[RequestSpec(url=self.base+"/health")]); file=root/"collection.json"; coll.save(file)
            report=root/"report.json"
            subprocess.run(base+["run",str(file),"--iterations","2","--report",str(report),"--yes"],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(report.read_text())["passed"],2)


if __name__=="__main__": unittest.main()
