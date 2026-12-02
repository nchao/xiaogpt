"""ssh ProxyCommand：经本机 mihomo（HTTP CONNECT）连 GitHub。用法：proxy_connect.py host port"""
import os, socket, sys, threading
proxy = os.environ.get("GIT_PROXY", "127.0.0.1:7890")
ph, pp = proxy.rsplit(":", 1)
s = socket.create_connection((ph, int(pp)), timeout=15)
s.sendall(("CONNECT %s:%s HTTP/1.1\r\nHost: %s:%s\r\n\r\n" % (sys.argv[1], sys.argv[2], sys.argv[1], sys.argv[2])).encode())
buf = b""
while b"\r\n\r\n" not in buf:
    c = s.recv(4096)
    if not c:
        sys.exit("proxy closed")
    buf += c
head, rest = buf.split(b"\r\n\r\n", 1)
if b" 200" not in head.split(b"\r\n", 1)[0]:
    sys.exit("proxy refused: %r" % head[:80])
s.settimeout(None)
out = sys.stdout.buffer
if rest:
    out.write(rest); out.flush()
def up():
    try:
        while True:
            d = os.read(0, 65536)
            if not d:
                break
            s.sendall(d)
    finally:
        try: s.shutdown(socket.SHUT_WR)
        except OSError: pass
threading.Thread(target=up, daemon=True).start()
while True:
    d = s.recv(65536)
    if not d:
        break
    out.write(d); out.flush()
