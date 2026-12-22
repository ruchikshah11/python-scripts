"""SYNOPSIS: Graphical API testing workspace.
DESCRIPTION: Collection sidebar, request editor, environments, response panes
             and data-driven runner; network work runs off the Tk main thread.
EXAMPLE: python APITestingToolGUI.py
NOTES: Tkinter desktop required; collection scripts are never executed.
"""
import json
import queue
import re
import threading
from dataclasses import asdict
from pathlib import Path
from .models import APIError, RequestSpec
from .workspace import Collection,load_collection,load_environment,load_data,load_json,import_postman,import_openapi,variables,write_json
from .runner import run_collection

try:
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox,simpledialog
except ImportError as exc:
    raise APIError("Tkinter is unavailable. Install Python with Tcl/Tk support.") from exc


BG="#f1f5f9"; WHITE="#ffffff"; NAV="#14263a"; TEXT="#152a3d"; MUTED="#526779"; TEAL="#087e83"


def pretty(value):
    return json.dumps(value,indent=2,ensure_ascii=False)


def text_get(widget):
    return widget.get("1.0","end-1c")


def text_set(widget,value):
    old=str(widget.cget("state"))
    if old=="disabled": widget.configure(state="normal")
    widget.delete("1.0","end"); widget.insert("1.0",value)
    if old=="disabled": widget.configure(state="disabled")


def parse_pairs(text,separator):
    pairs=[]
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"): continue
        if separator not in line: raise APIError("Each entry must use name"+separator+"value.")
        k,v=line.split(separator,1)
        if not k.strip(): raise APIError("Entry name cannot be empty.")
        pairs.append([k.strip(),v.strip() if separator==":" else v])
    return pairs


AUTH_FIELDS={"none":[],"bearer":[("token","Bearer token")],"basic":[("username","Username"),("password","Password")],
             "api_key":[("name","Key name"),("value","Key value"),("in","Placement (header/query)")],
             "oauth2":[("token_url","Token URL"),("client_id","Client ID"),("client_secret","Client secret"),("scope","Scope (optional)")]}
BODY_EXAMPLES={"none":"","json":'{\n  "name": "Example"\n}',"text":"", "graphql":'{\n  "query": "query { hello }",\n  "variables": {}\n}',
               "form":'[\n  ["name", "value"]\n]',"multipart":'[\n  {"name": "note", "type": "text", "value": "Hello"},\n  {"name": "file", "type": "file", "path": "C:/path/file.txt"}\n]',
               "binary":""}


class WorkspaceApp:
    def __init__(self,root,client,history,logger,initial=None):
        self.root=root; self.client=client; self.history=history; self.logger=logger
        self.collection=Collection("My API collection")
        self.selected=None; self.loading=False; self.busy=False
        self.events=queue.Queue(); self.cancel=threading.Event()
        self.last_result=None; self.last_report=None
        self.name=tk.StringVar(value="Untitled request")
        self.method=tk.StringVar(value="GET")
        self.url=tk.StringVar(value="http://127.0.0.1:8765/health")
        self.body_kind=tk.StringVar(value="none")
        self.auth_kind=tk.StringVar(value="none")
        self.timeout=tk.StringVar(value="30")
        self.max_bytes=tk.StringVar(value="5242880")
        self.follow=tk.BooleanVar(value=False)
        self.status=tk.StringVar(value="Ready")
        self.response_status=tk.StringVar(value="No response yet")
        self.collection_title=tk.StringVar(value=self.collection.name)
        self.root.title("API Workspace | API Testing Tool")
        self.root.geometry("1380x870"); self.root.minsize(900,660); self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        self.root.report_callback_exception=self.callback_error
        self._build()
        self.load_editor(RequestSpec(url=self.url.get()))
        if initial:
            try: self.use_collection(load_collection(initial))
            except Exception as exc: self.error(exc)
        self.refresh_history()
        self.root.after(100,self.poll)

    def style(self):
        style=ttk.Style(self.root)
        if "clam" in style.theme_names(): style.theme_use("clam")
        style.configure(".",font=("Segoe UI",10),background=BG,foreground=TEXT)
        style.configure("TFrame",background=BG)
        style.configure("TLabel",background=BG,foreground=TEXT)
        style.configure("Muted.TLabel",foreground=MUTED,font=("Segoe UI",9))
        style.configure("Title.TLabel",font=("Segoe UI",22,"bold"),foreground=TEXT)
        style.configure("Section.TLabel",font=("Segoe UI",12,"bold"))
        style.configure("TButton",padding=(10,7),background=WHITE,foreground=TEXT,borderwidth=1,bordercolor="#cbd5e1",lightcolor=WHITE,darkcolor=WHITE)
        style.configure("Side.TButton",background="#26465d",foreground=WHITE,bordercolor="#385770",lightcolor="#26465d",darkcolor="#26465d")
        style.map("Side.TButton",background=[("active","#365c72"),("disabled","#20374d")],foreground=[("disabled","#a9c9d7")])
        style.configure("TEntry",fieldbackground=WHITE,bordercolor="#cbd5e1",lightcolor=WHITE,darkcolor=WHITE,padding=5)
        style.configure("TCombobox",fieldbackground=WHITE,bordercolor="#cbd5e1",padding=4)
        style.configure("Success.TLabel",foreground="#126b51",font=("Segoe UI",10,"bold"))
        style.configure("Failure.TLabel",foreground="#b42335",font=("Segoe UI",10,"bold"))
        style.configure("TScrollbar",background="#d4e0e8",troughcolor="#f2f5f8",bordercolor="#e2e8f0",arrowcolor="#526779")
        style.map("TButton",background=[("active","#dce9ee"),("disabled","#e2e8f0")])
        style.configure("Accent.TButton",background=TEAL,foreground=WHITE,font=("Segoe UI",10,"bold"),bordercolor=TEAL,lightcolor=TEAL,darkcolor=TEAL)
        style.map("Accent.TButton",background=[("active","#05696d"),("disabled","#91b4b8")],foreground=[("disabled","#ffffff")])
        style.configure("TNotebook",background=BG,borderwidth=0)
        style.configure("TNotebook.Tab",background="#e2e8f0",padding=(12,7),foreground=TEXT)
        style.map("TNotebook.Tab",background=[("selected",WHITE)],foreground=[("selected",TEAL)])
        style.configure("Treeview",background=WHITE,fieldbackground=WHITE,foreground=TEXT,rowheight=27)
        style.configure("Treeview.Heading",font=("Segoe UI",9,"bold"),background="#e5edf1",foreground=TEXT)
        style.map("Treeview",background=[("selected","#d0eceb")],foreground=[("selected",TEXT)])

    def _build(self):
        self.style()
        outer=ttk.Frame(self.root,padding=14); outer.pack(fill="both",expand=True)
        header=ttk.Frame(outer); header.pack(fill="x",pady=(0,12))
        titles=ttk.Frame(header); titles.pack(side="left")
        ttk.Label(titles,text="API Workspace",style="Title.TLabel").pack(anchor="w")
        ttk.Label(titles,text="Local requests, collections & automated runs",style="Muted.TLabel").pack(anchor="w")
        self.top_buttons=[]
        for title,fn in [("Clear cookies",self.clear_cookies),("Run collection",self.run_dialog)]:
            b=ttk.Button(header,text=title,command=fn,style="Accent.TButton" if title=="Run collection" else "TButton")
            b.pack(side="right",padx=(6,0)); self.top_buttons.append(b)
        pane=ttk.Panedwindow(outer,orient="horizontal"); pane.pack(fill="both",expand=True)
        sidebar=tk.Frame(pane,bg=NAV,padx=12,pady=12); main=ttk.Frame(pane,padding=(12,0,0,0))
        pane.add(sidebar,weight=1); pane.add(main,weight=4)
        tk.Label(sidebar,text="COLLECTION",fg="#a9c9d7",bg=NAV,font=("Segoe UI",9,"bold")).pack(anchor="w")
        tk.Label(sidebar,textvariable=self.collection_title,fg=WHITE,bg=NAV,font=("Segoe UI",13,"bold"),wraplength=230,justify="left").pack(anchor="w",pady=(5,12))
        self.sidebar_buttons=[]
        for labels in [(("New request",self.new_request),("Add / update",self.stage_request)),
                       (("Open",self.open_collection),("Import",self.import_collection)),
                       (("Save as",self.save_collection),("Remove",self.remove_request))]:
            row=tk.Frame(sidebar,bg=NAV); row.pack(fill="x",pady=(0,6))
            for label,fn in labels:
                button=ttk.Button(row,text=label,command=fn,style="Side.TButton")
                button.pack(side="left",fill="x",expand=True,padx=2); self.sidebar_buttons.append(button)
        self.listbox=tk.Listbox(sidebar,bg="#20374d",fg=WHITE,selectbackground="#087e83",selectforeground=WHITE,
                                exportselection=False,relief="flat",highlightthickness=0,font=("Segoe UI",10),activestyle="none",width=30)
        self.listbox.pack(fill="both",expand=True,pady=(8,8))
        self.listbox.bind("<<ListboxSelect>>",self.select_request)
        tk.Label(sidebar,text="Add / update stores the editor in your collection. Save as writes it to a new JSON file.",
                 bg=NAV,fg="#b6ced9",wraplength=230,justify="left",font=("Segoe UI",9)).pack(anchor="w")
        reqline=ttk.Frame(main); reqline.pack(fill="x",pady=(0,7))
        ttk.Label(reqline,text="Request name").pack(side="left",padx=(0,8))
        ttk.Entry(reqline,textvariable=self.name,width=32).pack(side="left",fill="x",expand=True)
        requestbar=ttk.Frame(main); requestbar.pack(fill="x",pady=(0,8))
        method=ttk.Combobox(requestbar,textvariable=self.method,values=("GET","POST","PUT","PATCH","DELETE","HEAD","OPTIONS"),width=10)
        method.pack(side="left",padx=(0,6))
        ttk.Entry(requestbar,textvariable=self.url).pack(side="left",fill="x",expand=True)
        self.send_button=ttk.Button(requestbar,text="Send request",style="Accent.TButton",command=self.send)
        self.send_button.pack(side="left",padx=(8,0))
        self.snippet_button=ttk.Button(requestbar,text="cURL",command=self.copy_curl)
        self.snippet_button.pack(side="left",padx=(6,0))

        vertical=ttk.Panedwindow(main,orient="vertical"); vertical.pack(fill="both",expand=True)
        request_panel=ttk.Frame(vertical); response_panel=ttk.Frame(vertical,padding=(0,10,0,0))
        vertical.add(request_panel,weight=4); vertical.add(response_panel,weight=5)
        self.req_tabs=ttk.Notebook(request_panel); self.req_tabs.pack(fill="both",expand=True)
        headers=self.new_tab(self.req_tabs,"Headers")
        ttk.Label(headers,text="One header per line: Content-Type: application/json",style="Muted.TLabel").pack(anchor="w",pady=(0,5))
        self.header_text=self.text(headers,height=7)
        params=self.new_tab(self.req_tabs,"Params")
        ttk.Label(params,text="One query parameter per line: page=1   (duplicates allowed)",style="Muted.TLabel").pack(anchor="w",pady=(0,5))
        self.params_text=self.text(params,height=7)
        body=self.new_tab(self.req_tabs,"Body")
        top=ttk.Frame(body); top.pack(fill="x",pady=(0,5))
        box=ttk.Combobox(top,textvariable=self.body_kind,state="readonly",values=list(BODY_EXAMPLES),width=14); box.pack(side="left")
        ttk.Button(top,text="Insert example",command=self.body_example).pack(side="left",padx=6)
        ttk.Button(top,text="Choose binary file…",command=self.choose_binary).pack(side="left")
        ttk.Label(body,text="JSON / GraphQL: JSON editor · Form / multipart: JSON fields · Binary: local path",
                  style="Muted.TLabel").pack(anchor="w",pady=(0,5))
        self.body_text=self.text(body,height=7)
        auth=self.new_tab(self.req_tabs,"Auth")
        ttk.Label(auth,text="Use {{VARIABLE}} for secrets; load an environment or set OS environment variables.",
                  style="Muted.TLabel").pack(anchor="w")
        auth_row=ttk.Frame(auth); auth_row.pack(fill="x",pady=7)
        ttk.Label(auth_row,text="Type").pack(side="left",padx=(0,8))
        auth_box=ttk.Combobox(auth_row,textvariable=self.auth_kind,state="readonly",values=list(AUTH_FIELDS)+["unsupported"],width=18)
        auth_box.pack(side="left"); auth_box.bind("<<ComboboxSelected>>",lambda _:self.auth_form())
        self.auth_frame=ttk.Frame(auth); self.auth_frame.pack(fill="x")
        self.auth_entries={}; self.auth_form()
        checks=self.new_tab(self.req_tabs,"Tests / captures")
        ttk.Label(checks,text='Checks (JSON): [{"type":"status","equals":200}]',style="Muted.TLabel").pack(anchor="w")
        self.check_text=self.text(checks,height=4)
        ttk.Label(checks,text='Captures (runner only): [{"name":"id","pointer":"/id"}]',style="Muted.TLabel").pack(anchor="w",pady=(5,0))
        self.capture_text=self.text(checks,height=3)
        env=self.new_tab(self.req_tabs,"Environment")
        envtop=ttk.Frame(env); envtop.pack(fill="x")
        ttk.Label(envtop,text="Active environment (JSON, session-only)",style="Muted.TLabel").pack(side="left")
        ttk.Button(envtop,text="Load environment…",command=self.load_env).pack(side="right")
        self.env_text=self.text(env,height=3); text_set(self.env_text,"{}")
        ttk.Label(env,text="Collection variables (saved in collection; use placeholders for secrets)",style="Muted.TLabel").pack(anchor="w",pady=(5,0))
        self.vars_text=self.text(env,height=3); text_set(self.vars_text,"{}")
        options=self.new_tab(self.req_tabs,"Options")
        for label,var in (("Socket timeout (seconds)",self.timeout),("Max captured bytes",self.max_bytes)):
            row=ttk.Frame(options); row.pack(fill="x",pady=4)
            ttk.Label(row,text=label,width=27).pack(side="left"); ttk.Entry(row,textvariable=var,width=18).pack(side="left")
        ttk.Checkbutton(options,text="Follow same-origin GET / HEAD redirects only",variable=self.follow).pack(anchor="w",pady=5)
        ttk.Label(options,text="TLS verification is always enabled. Requests never retry automatically.",style="Muted.TLabel").pack(anchor="w")

        result_header=ttk.Frame(response_panel); result_header.pack(fill="x",pady=(0,5))
        ttk.Label(result_header,text="Response",style="Section.TLabel").pack(side="left")
        self.response_badge=ttk.Label(result_header,textvariable=self.response_status,style="Muted.TLabel")
        self.response_badge.pack(side="left",padx=12)
        self.export_button=ttk.Button(result_header,text="Save body…",command=self.export_body); self.export_button.pack(side="right")
        self.report_button=ttk.Button(result_header,text="Save run report…",command=self.export_report); self.report_button.pack(side="right",padx=6)
        self.res_tabs=ttk.Notebook(response_panel); self.res_tabs.pack(fill="both",expand=True)
        self.response_body=self.text(self.new_tab(self.res_tabs,"Body"),height=9,readonly=True)
        self.response_headers=self.text(self.new_tab(self.res_tabs,"Headers"),height=9,readonly=True)
        self.response_checks=self.text(self.new_tab(self.res_tabs,"Tests"),height=9,readonly=True)
        self.run_tab=self.new_tab(self.res_tabs,"Run results")
        self.run_tree=self.tree(self.run_tab,("iter","name","status","ms","result"),("Iteration","Request","HTTP","ms","Outcome"),(75,320,75,90,110))
        hist=self.new_tab(self.res_tabs,"History")
        hist_top=ttk.Frame(hist); hist_top.pack(fill="x")
        ttk.Button(hist_top,text="Refresh",command=self.refresh_history).pack(side="left")
        ttk.Button(hist_top,text="Clear history",command=self.clear_history).pack(side="left",padx=6)
        self.hist_tree=self.tree(hist,("time","method","origin","status","ms","outcome"),("UTC time","Method","Origin","HTTP","ms","Outcome"),(180,75,250,60,75,75))
        footer=ttk.Frame(outer); footer.pack(side="bottom",fill="x",pady=(10,0),before=pane)
        ttk.Label(footer,textvariable=self.status).pack(side="left",fill="x",expand=True)
        self.cancel_button=ttk.Button(footer,text="Stop after request",command=self.stop); self.cancel_button.pack(side="right")
        self.progress=ttk.Progressbar(footer,mode="indeterminate",length=130); self.progress.pack(side="right",padx=10)
        self.sync()

    def new_tab(self,notebook,name):
        frame=ttk.Frame(notebook,padding=10); notebook.add(frame,text=name); return frame

    def text(self,parent,height=6,readonly=False):
        area=ttk.Frame(parent); area.pack(fill="both",expand=True)
        widget=tk.Text(area,wrap="none",height=height,bg=WHITE,fg=TEXT,insertbackground=TEXT,font=("Consolas",10),relief="flat",bd=0,highlightthickness=1,highlightbackground="#cbd5e1",highlightcolor=TEAL,padx=9,pady=8)
        v=ttk.Scrollbar(area,orient="vertical",command=widget.yview); h=ttk.Scrollbar(area,orient="horizontal",command=widget.xview)
        widget.configure(yscrollcommand=v.set,xscrollcommand=h.set)
        widget.grid(row=0,column=0,sticky="nsew"); v.grid(row=0,column=1,sticky="ns"); h.grid(row=1,column=0,sticky="ew")
        area.rowconfigure(0,weight=1); area.columnconfigure(0,weight=1)
        if readonly: widget.configure(state="disabled")
        return widget

    def tree(self,parent,columns,labels,widths):
        frame=ttk.Frame(parent); frame.pack(fill="both",expand=True)
        tree=ttk.Treeview(frame,columns=columns,show="headings",height=7)
        for c,l,w in zip(columns,labels,widths):
            tree.heading(c,text=l); tree.column(c,width=w,minwidth=55,stretch=c in ("name","origin"))
        tree.tag_configure("pass",foreground="#126b51"); tree.tag_configure("fail",foreground="#b42335")
        v=ttk.Scrollbar(frame,orient="vertical",command=tree.yview); h=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview)
        tree.configure(yscrollcommand=v.set,xscrollcommand=h.set)
        tree.grid(row=0,column=0,sticky="nsew"); v.grid(row=0,column=1,sticky="ns"); h.grid(row=1,column=0,sticky="ew")
        frame.rowconfigure(0,weight=1); frame.columnconfigure(0,weight=1)
        return tree

    def auth_form(self,values=None):
        values=values or {}
        for child in self.auth_frame.winfo_children(): child.destroy()
        self.auth_entries={}
        for i,(key,label) in enumerate(AUTH_FIELDS.get(self.auth_kind.get(),[])):
            ttk.Label(self.auth_frame,text=label).grid(row=i,column=0,padx=(0,8),pady=3,sticky="w")
            var=tk.StringVar(value=str(values.get(key,"header" if key=="in" else "")))
            entry=ttk.Entry(self.auth_frame,textvariable=var,show="•" if key in ("token","password","value","client_secret") else "")
            entry.grid(row=i,column=1,sticky="ew",pady=3); self.auth_entries[key]=var
        if self.auth_kind.get()=="unsupported":
            ttk.Label(self.auth_frame,text="Imported auth not supported. Select and configure a supported type.").grid(row=0,column=0,sticky="w")
        self.auth_frame.columnconfigure(1,weight=1)

    def body_example(self):
        if text_get(self.body_text).strip() and not messagebox.askyesno("Replace content?","Replace body editor with an example?",parent=self.root): return
        text_set(self.body_text,BODY_EXAMPLES[self.body_kind.get()])

    def choose_binary(self):
        path=filedialog.askopenfilename(parent=self.root)
        if path: self.body_kind.set("binary"); text_set(self.body_text,path)

    def get_spec(self):
        kind=self.body_kind.get(); content=text_get(self.body_text)
        body={"type":kind}
        if kind in ("text","json","graphql"): body["content"]=content
        elif kind in ("multipart","form"): body["fields"]=json.loads(content or "[]")
        elif kind=="binary": body["path"]=content.strip()
        auth={"type":self.auth_kind.get()}
        auth.update({k:v.get() for k,v in self.auth_entries.items()})
        headers={}
        for k,v in parse_pairs(text_get(self.header_text),":"):
            if k.lower() in (x.lower() for x in headers): raise APIError("Duplicate header.")
            headers[k]=v
        return RequestSpec.load({"name":self.name.get(),"method":self.method.get(),"url":self.url.get(),
                                 "headers":headers,"params":parse_pairs(text_get(self.params_text),"="),
                                 "body":body,"auth":auth,"checks":json.loads(text_get(self.check_text) or "[]"),
                                 "captures":json.loads(text_get(self.capture_text) or "[]"),
                                 "timeout":float(self.timeout.get()),"max_bytes":int(self.max_bytes.get()),
                                 "follow_redirects":self.follow.get()})

    def load_editor(self,spec):
        self.name.set(spec.name); self.method.set(spec.method); self.url.set(spec.url)
        text_set(self.header_text,"\n".join(k+": "+v for k,v in spec.headers.items()))
        text_set(self.params_text,"\n".join(k+"="+v for k,v in spec.params))
        kind=spec.body.get("type","none")
        self.body_kind.set(kind)
        if kind in ("form","multipart"): content=pretty(spec.body.get("fields",[]))
        elif kind=="binary": content=spec.body.get("path","")
        else:
            content=spec.body.get("content",""); content=content if isinstance(content,str) else pretty(content)
        text_set(self.body_text,content)
        self.auth_kind.set(spec.auth.get("type","none")); self.auth_form(spec.auth)
        text_set(self.check_text,pretty(spec.checks)); text_set(self.capture_text,pretty(spec.captures))
        self.timeout.set(str(spec.timeout)); self.max_bytes.set(str(spec.max_bytes)); self.follow.set(spec.follow_redirects)

    def collection_vars(self):
        return variables(json.loads(text_get(self.vars_text) or "{}"))

    def env_vars(self):
        return variables(json.loads(text_get(self.env_text) or "{}"))

    def render_list(self):
        self.loading=True
        self.listbox.delete(0,"end")
        for spec in self.collection.requests:
            self.listbox.insert("end","  "+spec.method+"   "+spec.name)
        if self.selected is not None: self.listbox.selection_set(self.selected)
        self.collection_title.set(self.collection.name); self.loading=False

    def use_collection(self,collection):
        self.collection=collection; self.selected=0 if collection.requests else None
        text_set(self.vars_text,pretty(collection.variables))
        self.render_list()
        self.load_editor(collection.requests[0] if collection.requests else RequestSpec())

    def unsaved(self):
        if self.selected is None: return False
        try: return asdict(self.get_spec())!=asdict(self.collection.requests[self.selected])
        except Exception: return True

    def discard_ok(self):
        return not self.unsaved() or messagebox.askyesno("Unsaved request","Discard editor changes? Choose Add / update first to retain them.",parent=self.root)

    def select_request(self,_event=None):
        selection=self.listbox.curselection()
        if self.loading or self.busy or not selection or selection[0]==self.selected: return
        if not self.discard_ok(): self.render_list(); return
        self.selected=selection[0]; self.load_editor(self.collection.requests[self.selected])

    def new_request(self):
        if not self.discard_ok(): return
        self.selected=None; self.render_list(); self.load_editor(RequestSpec(url="http://127.0.0.1:8765/health"))

    def stage_request(self):
        try:
            spec=self.get_spec()
            if self.selected is None:
                self.collection.requests.append(spec); self.selected=len(self.collection.requests)-1
            else: self.collection.requests[self.selected]=spec
            self.render_list(); self.status.set("Request added to in-memory collection. Save as to persist.")
        except Exception as exc: self.error(exc)

    def remove_request(self):
        if self.selected is None: return
        if messagebox.askyesno("Remove request","Remove selected request from in-memory collection?",parent=self.root):
            self.collection.requests.pop(self.selected); self.selected=None; self.render_list(); self.load_editor(RequestSpec())

    def open_collection(self):
        if not self.discard_ok(): return
        if self.collection.requests and not messagebox.askyesno("Open collection","Replace the current in-memory collection? Save it first if needed.",parent=self.root): return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[("JSON collection","*.json"),("All files","*")])
        if path:
            try: self.use_collection(load_collection(path)); self.status.set("Collection loaded.")
            except Exception as exc: self.error(exc)

    def import_collection(self):
        if not self.discard_ok(): return
        if self.collection.requests and not messagebox.askyesno("Import collection","Replace the current in-memory collection?",parent=self.root): return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[("Postman / OpenAPI JSON","*.json")])
        if path:
            try:
                source=load_json(path)
                collection,warnings=(import_openapi if isinstance(source,dict) and "openapi" in source else import_postman)(path); self.use_collection(collection)
                text="Imported {} requests. Review URLs, credentials, uploads and skipped scripts before execution.".format(len(collection.requests))
                if warnings: text+="\n\n"+"\n".join(warnings[:12])+("\nMore warnings omitted." if len(warnings)>12 else "")
                messagebox.showinfo("Import review",text,parent=self.root)
                self.status.set("Imported collection; not sent.")
            except Exception as exc: self.error(exc)

    def save_collection(self):
        if self.unsaved() and not messagebox.askyesno("Save collection","Editor changes are not staged. Save the existing collection only?",parent=self.root): return
        if not messagebox.askyesno("Save collection","Collection JSON may contain credentials, body data and local file paths. Save only to a private location; prefer {{VARIABLE}} secret references.",parent=self.root): return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("JSON","*.json")])
        if path:
            try:
                self.collection.variables=self.collection_vars(); self.collection.save(path); self.status.set("Collection saved.")
            except Exception as exc: self.error(exc)

    def copy_curl(self):
        try:
            from .snippets import curl_template
            if not messagebox.askyesno("Copy cURL snippet","Copy a POSIX shell snippet? Literal secrets and file paths may be included; placeholders remain unresolved.",parent=self.root): return
            snippet=curl_template(self.get_spec())
            self.root.clipboard_clear(); self.root.clipboard_append(snippet)
            self.status.set("cURL template copied to clipboard (POSIX shell).")
        except Exception as exc: self.error(exc)

    def load_env(self):
        path=filedialog.askopenfilename(parent=self.root,filetypes=[("JSON environment","*.json")])
        if path:
            try: text_set(self.env_text,pretty(load_environment(path))); self.status.set("Environment loaded into memory.")
            except Exception as exc: self.error(exc)

    def sync(self):
        for b in self.top_buttons+self.sidebar_buttons+[self.send_button,self.snippet_button]:
            b.configure(state="disabled" if self.busy else "normal")
        self.listbox.configure(state="disabled" if self.busy else "normal")
        self.cancel_button.configure(state="normal" if self.busy else "disabled")
        self.export_button.configure(state="normal" if not self.busy and self.last_result and self.last_result.response else "disabled")
        self.report_button.configure(state="normal" if not self.busy and self.last_report else "disabled")

    def remember(self,result):
        if self.history:
            try: self.history.add(result,self.logger.extra["correlation_id"])
            except Exception: self.logger.warning("History metadata could not be saved")

    def start(self,label,work,done):
        if self.busy: return
        self.busy=True; self.cancel.clear(); self.status.set(label); self.sync(); self.progress.start(12)
        def worker():
            try: self.events.put(("done",done,work()))
            except Exception as exc: self.events.put(("error",None,exc))
        threading.Thread(target=worker,daemon=True).start()

    def poll(self):
        try:
            for _ in range(100):
                kind,callback,value=self.events.get_nowait()
                if kind=="progress":
                    self.status.set(value); continue
                self.busy=False; self.progress.stop()
                if kind=="done":
                    try: callback(value)
                    except Exception as exc: self.error(exc)
                else: self.error(value)
                self.sync(); self.refresh_history()
        except queue.Empty: pass
        self.root.after(100,self.poll)

    def send(self):
        try:
            spec=self.get_spec()
            values=self.collection_vars(); values.update(self.env_vars())
            if spec.method.upper() not in ("GET","HEAD","OPTIONS") or spec.body.get("type") in ("binary","multipart"):
                if not messagebox.askyesno("Send request","Send this request? It may modify server data or upload local files.",parent=self.root): return
            def work():
                result=self.client.execute(spec,values); self.remember(result); return result
            self.start("Sending request…",work,self.display_response)
        except Exception as exc: self.error(exc)

    def display_response(self,result):
        self.last_result=result
        if result.error:
            self.response_badge.configure(style="Failure.TLabel")
            self.response_status.set("Request error")
            text_set(self.response_body,result.error); text_set(self.response_headers,""); text_set(self.response_checks,"")
            self.status.set("Request failed. Inspect response and logs.")
        else:
            r=result.response
            self.response_badge.configure(style="Success.TLabel" if result.passed else "Failure.TLabel")
            self.response_status.set("{} {}  |  {:.1f} ms  |  {} B  |  {}".format(r.status,r.reason,r.elapsed_ms,r.size,"PASS" if result.passed else "FAIL"))
            content=r.pretty()
            note="\n\n[Preview truncated; save body to inspect captured bytes.]" if len(content)>250000 else ""
            if r.truncated: note+="\n\n[Capture limit reached; original body is incomplete.]"
            text_set(self.response_body,content[:250000]+note)
            self.highlight_json(content[:250000])
            text_set(self.response_headers,"\n".join(k+": "+v for k,v in r.headers))
            text_set(self.response_checks,"\n".join(("[PASS] " if c.passed else "[FAIL] ")+c.description+" — "+c.detail for c in result.checks) or "No explicit assertions.")
            self.status.set("Request completed.")
        self.res_tabs.select(0)

    def highlight_json(self,content):
        widget=self.response_body
        for name,color in (("json_key","#176d91"),("json_string","#167248"),("json_number","#a04413"),("json_literal","#7055aa")):
            widget.tag_remove(name,"1.0","end")
            widget.tag_configure(name,foreground=color)
        # Apply tags only to reasonably sized JSON previews.
        if len(content)>40000: return
        try: json.loads(content)
        except (ValueError,RecursionError): return
        pattern=r'"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?'
        for match in re.finditer(pattern,content):
            value=match.group()
            if value.startswith('"'):
                tag="json_key" if re.match(r"\s*:",content[match.end():]) else "json_string"
            elif value in ("true","false","null"): tag="json_literal"
            else: tag="json_number"
            widget.tag_add(tag,"1.0+{}c".format(match.start()),"1.0+{}c".format(match.end()))

    def run_dialog(self):
        if not self.collection.requests:
            messagebox.showinfo("Empty collection","Add requests to the collection first.",parent=self.root); return
        if self.unsaved() and not messagebox.askyesno("Run collection","Run the staged collection without unsaved editor changes?",parent=self.root): return
        try:
            env=self.env_vars(); coll=Collection(self.collection.name,[RequestSpec.load(asdict(r)) for r in self.collection.requests],self.collection_vars())
        except Exception as exc: self.error(exc); return
        dialog=tk.Toplevel(self.root); dialog.title("Collection runner"); dialog.transient(self.root); dialog.grab_set()
        panel=ttk.Frame(dialog,padding=18); panel.pack(fill="both",expand=True)
        iterations=tk.StringVar(value=""); data=tk.StringVar(); delay=tk.StringVar(value="0"); stop=tk.BooleanVar(); reset=tk.BooleanVar()
        ttk.Label(panel,text="Run "+coll.name,style="Section.TLabel").pack(anchor="w",pady=(0,12))
        for label,var in (("Iterations (blank = data row count or 1)",iterations),("Delay between requests (ms)",delay),("Data file (CSV / JSON, optional)",data)):
            ttk.Label(panel,text=label).pack(anchor="w")
            ttk.Entry(panel,textvariable=var,width=50).pack(fill="x",pady=(3,8))
        def browse():
            path=filedialog.askopenfilename(parent=dialog,filetypes=[("Data files","*.json *.csv"),("All files","*")])
            if path: data.set(path)
        ttk.Button(panel,text="Browse data file…",command=browse).pack(anchor="w")
        ttk.Checkbutton(panel,text="Stop on first failed request",variable=stop).pack(anchor="w",pady=5)
        ttk.Checkbutton(panel,text="Clear session cookies at each iteration",variable=reset).pack(anchor="w",pady=5)
        def go():
            try:
                count=int(iterations.get()) if iterations.get().strip() else None
                pause=int(delay.get()); rows=load_data(data.get()) if data.get() else None
                stop_on_failure=stop.get(); reset_cookies=reset.get()
                total=(count if count is not None else len(rows or [{}]))*len(coll.requests)
                if not messagebox.askyesno("Confirm run","Send up to {} requests? Repeated requests may create or modify server resources. Review all collection URLs and file uploads.".format(total),parent=dialog): return
                dialog.destroy()
                seen=[0]
                def work():
                    def progress(result):
                        self.remember(result); seen[0]+=1
                        if seen[0]%10==0 or seen[0]==1: self.events.put(("progress",None,"Running… {} requests completed".format(seen[0])))
                    return run_collection(self.client,coll,env,rows,count,stop_on_failure,pause,reset_cookies,progress,self.cancel.is_set)
                self.start("Running collection…",work,lambda results:self.show_run(coll.name,results))
            except Exception as exc: self.error(exc)
        ttk.Button(panel,text="Start run",style="Accent.TButton",command=go).pack(anchor="e",pady=(12,0))

    def show_run(self,name,results):
        self.last_report={"collection":name,"total":len(results),"passed":sum(r.passed for r in results),
                          "failed":sum(not r.passed for r in results),"stopped":self.cancel.is_set(),"results":[r.summary() for r in results]}
        self.run_tree.delete(*self.run_tree.get_children())
        for r in results[:2000]:
            self.run_tree.insert("","end",values=(r.iteration,r.name,r.response.status if r.response else "Error",
                                 round(r.response.elapsed_ms,1) if r.response else "", "PASS" if r.passed else "FAIL"),
                                 tags=("pass" if r.passed else "fail",))
        report=self.last_report
        self.status.set("{} requests | {} passed | {} failed{}{}".format(report["total"],report["passed"],report["failed"],
            " | Stopped" if report["stopped"] else "", " | first 2000 shown; export full report" if len(results)>2000 else ""))
        self.res_tabs.select(self.run_tab)

    def refresh_history(self):
        if self.busy or not hasattr(self,"hist_tree"): return
        self.hist_tree.delete(*self.hist_tree.get_children())
        if not self.history: return
        try:
            for row in self.history.list(200):
                self.hist_tree.insert("","end",values=(row["timestamp"],row["method"],row["origin"],row["status"] or "—",
                  round(row["elapsed_ms"],1) if row["elapsed_ms"] is not None else "—","PASS" if row["passed"] else "FAIL"),
                  tags=("pass" if row["passed"] else "fail",))
        except Exception: self.logger.warning("History could not be read")

    def clear_history(self):
        if self.busy or not self.history: return
        if messagebox.askyesno("Clear history","Delete all local history metadata?",parent=self.root):
            try: self.history.clear(); self.refresh_history(); self.status.set("History cleared.")
            except Exception as exc: self.error(exc)

    def clear_cookies(self):
        if not self.busy: self.client.clear_cookies(); self.status.set("In-memory session cookies cleared.")

    def export_body(self):
        if not self.last_result or not self.last_result.response: return
        if not messagebox.askyesno("Save body","Raw response bytes may contain sensitive data and may be truncated. Continue?",parent=self.root): return
        path=filedialog.asksaveasfilename(parent=self.root,title="Save captured response")
        if path:
            try:
                with Path(path).open("xb") as stream: stream.write(self.last_result.response.body)
                self.status.set("Captured response saved.")
            except Exception as exc: self.error(exc)

    def export_report(self):
        if not self.last_report: return
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",filetypes=[("JSON","*.json")])
        if path:
            try: write_json(path,self.last_report); self.status.set("Run report saved.")
            except Exception as exc: self.error(exc)

    def stop(self):
        if self.busy: self.cancel.set(); self.status.set("Stopping after current request (socket timeout may apply)…")

    def error(self,exc):
        self.logger.warning("GUI operation failed (%s)",type(exc).__name__)
        message=str(exc) if isinstance(exc,APIError) else "Invalid input or file operation ("+type(exc).__name__+"). Check JSON, fields and file permissions."
        self.status.set("Operation failed.")
        messagebox.showerror("API Workspace",message+"\n\nCorrelationID: "+self.logger.extra["correlation_id"],parent=self.root)

    def callback_error(self,_type,exc,_trace): self.error(exc)

    def close(self):
        if self.busy:
            messagebox.showinfo("Request in progress","Stop the run or wait for the current request to finish.",parent=self.root); return
        if self.collection.requests and not messagebox.askyesno("Close workspace","Close the in-memory workspace? Save your collection first if you need it.",parent=self.root): return
        self.root.destroy()


def launch(client,history,logger,initial=None):
    try: root=tk.Tk()
    except tk.TclError as exc: raise APIError("A graphical desktop session is required to launch the GUI.") from exc
    WorkspaceApp(root,client,history,logger,initial)
    root.mainloop()
