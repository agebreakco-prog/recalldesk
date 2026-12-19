# Static server for this folder + POST /save?name=x.webm -> ~/.cache/contextcon/video/x.webm
import http.server, os, urllib.parse
D = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.expanduser("~/.cache/contextcon/video")
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(s, *a, **k): super().__init__(*a, directory=D, **k)
    def do_POST(s):
        n = os.path.basename(urllib.parse.parse_qs(urllib.parse.urlparse(s.path).query).get("name", ["out.webm"])[0])
        b = s.rfile.read(int(s.headers["Content-Length"])); open(os.path.join(OUT, n), "wb").write(b)
        s.send_response(200); s.end_headers(); s.wfile.write(str(len(b)).encode())
http.server.ThreadingHTTPServer(("127.0.0.1", 8778), H).serve_forever()
