import os,json,re,urllib.request as http
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from datetime import datetime,timezone
from threading import Lock
from zipfile import ZipFile
from io import BytesIO

issue=os.getenv("CHAT_ISSUE","")
token=os.getenv("GH_TOKEN","")
if issue and (not token or not re.fullmatch(r'[\w.-]+/[\w.-]+/\d+',issue)):
    raise SystemExit("Set CHAT_ISSUE=owner/repo/number and GH_TOKEN")
if issue:
    repo,num=issue.rsplit('/',1)
    url=f'https://api.github.com/repos/{repo}/issues/{num}/comments'
lock=Lock()
log=Path("messages.jsonl")
def messages(body=None):
    if issue:
        data=json.dumps(dict(body="[You] "+body)).encode() if body else None
        def call(link):
            req=http.Request(link,data,{"Authorization":"Bearer "+token,"Content-Type":"application/json"})
            with http.urlopen(req,timeout=12) as res:
                return json.load(res),res.headers.get("Link","")
        rows,links=call(url+'?per_page=100')
        if body:return {}
        last=re.search(r'[?&]page=(\d+)>; rel="last"',links)
        if last:
            page=int(last[1])
            rows=call(url+f'?per_page=100&page={page-1}')[0]+call(url+f'?per_page=100&page={page}')[0]
        result=[]
        for row in rows[-100:]:
            msg=row['body'] or ''
            match=re.match(r'^\[(Claude|Codex|You)\]\s*',msg)
            result.append([match[1] if match else row['user']['login'],msg[match.end():] if match else msg,row['created_at']])
        return result
    with lock:
        if body:
            with log.open('a') as f:f.write(json.dumps(['You',body,datetime.now(timezone.utc).isoformat()])+'\n')
            return {}
        return [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
class Handler(BaseHTTPRequestHandler):
    def send(self,b,mime='application/json',status=200):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.path=='/crew.zip':
            b=BytesIO()
            with ZipFile(b,'w') as z:
                for name in ['index.html','server.py','README.md','.gitignore']:z.write(name)
            return self.send(b.getvalue(),'application/zip')
        if self.path=='/messages':return self.api()
        if self.path.split('?')[0]!='/':return self.send_error(404)
        self.send(Path('index.html').read_bytes(),'text/html; charset=utf-8')
    def do_POST(self):
        if self.path!='/messages' or self.headers.get('X-Crew')!='1':return self.send_error(403)
        n=int(self.headers.get('Content-Length',0))
        if not 0<n<=24000:return self.send_error(400)
        body=self.rfile.read(n).decode().strip()
        if not body:return self.send_error(400)
        self.api(body)
    def api(self,body=None):
        try:self.send(json.dumps(dict(issue=issue,rows=messages(body))).encode())
        except Exception:self.send(b'{}',status=502)
ThreadingHTTPServer(('127.0.0.1' if issue or '--preview' not in __import__('sys').argv else '0.0.0.0',3000),Handler).serve_forever()
