"""Verifica HTTPS y lectura de clave 0440/root:101 sin utilizar AWS ni claves reales."""
import json
from pathlib import Path
import subprocess

COMPOSE = ["docker", "compose", "--env-file", ".eva04/config.env", "-f", "compose.eva04.yaml", "exec", "-T"]
CREATE = '''
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
p = Path('/tmp/eva04-tls-check')
p.mkdir(exist_ok=True)
os.chown(p, 0, 101)
p.chmod(0o750)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
now = datetime.now(timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1))
        .not_valid_after(now+timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), critical=False)
        .sign(key, hashes.SHA256()))
(p/'test.key').write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
(p/'test.crt').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
for file, mode in [('test.key', 0o440), ('test.crt', 0o444)]:
    os.chown(p/file, 0, 101)
    (p/file).chmod(mode)
'''
VERIFY = '''
import json, os, ssl, threading, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
assert os.getuid() == 10001 and 101 in os.getgroups()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'tls-ok')
    def log_message(self, *_):
        pass
server = HTTPServer(('127.0.0.1', 0), Handler)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain('/tmp/eva04-tls-check/test.crt', '/tmp/eva04-tls-check/test.key')
server.socket = context.wrap_socket(server.socket, server_side=True)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
url = 'https://localhost:' + str(server.server_port)
trusted = ssl.create_default_context(cafile='/tmp/eva04-tls-check/test.crt')
with urllib.request.urlopen(url, context=trusted, timeout=5) as response:
    assert response.status == 200 and response.read() == b'tls-ok'
rejected = False
try:
    urllib.request.urlopen(url, context=ssl.create_default_context(), timeout=5)
except urllib.error.URLError as exc:
    rejected = isinstance(exc.reason, ssl.SSLCertVerificationError)
assert rejected
server.shutdown()
thread.join(timeout=5)
server.server_close()
print(json.dumps({'uid': os.getuid(), 'groups': os.getgroups(), 'key_permissions': '0440 root:101',
                  'https_trusted_certificate': True, 'untrusted_certificate_rejected': rejected}))
'''


def verify():
    subprocess.run([*COMPOSE, "--user", "0:101", "api", "python", "-"], input=CREATE, text=True, check=True, capture_output=True, timeout=30)
    result = subprocess.run([*COMPOSE, "api", "python", "-"], input=VERIFY, text=True, check=True, capture_output=True, timeout=30)
    data = json.loads(result.stdout)
    output = Path("docs/evidencias/eva04/tls.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    verify()
