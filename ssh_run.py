import paramiko, sys

from deploy_credentials import HOST, PORT, USER, PASSWORD

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, PORT, USER, PASSWORD, timeout=15)

cmd = sys.stdin.read()
stdin, stdout, stderr = client.exec_command(cmd, timeout=300)
out = stdout.read().decode()
err = stderr.read().decode()
if out:
    print(out)
if err:
    print('[ERR]', err, file=sys.stderr)
client.close()
