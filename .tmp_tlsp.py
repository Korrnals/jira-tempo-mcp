import ssl, socket, base64, yaml, subprocess
ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
with socket.create_connection(('192.168.1.72', 6443), timeout=10) as sock:
    with ctx.wrap_socket(sock, server_hostname='192.168.1.72') as s:
        der = s.getpeercert(binary_form=True)
open('/tmp/jtm-srv.pem','wb').write(ssl.DER_cert_to_PEM_cert(der))
print('SERVER CERT:')
print(subprocess.run(['openssl','x509','-in','/tmp/jtm-srv.pem','-noout','-issuer','-subject','-enddate'], capture_output=True, text=True).stdout)
kc = yaml.safe_load(open('/var/home/abyss/.kube/config'))
cluster = next(c for c in kc['clusters'] if c['name'] == 'k3s-agents.cluster')['cluster']
pem = base64.b64decode(cluster['certificate-authority-data'])
open('/tmp/jtm-kc-ca.pem','wb').write(pem)
print('KUBECONFIG CA:')
print(subprocess.run(['openssl','x509','-in','/tmp/jtm-kc-ca.pem','-noout','-issuer','-subject','-enddate'], capture_output=True, text=True).stdout)
