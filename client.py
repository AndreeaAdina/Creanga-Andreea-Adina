import json
import socket
import threading

HOST = "127.0.0.1"
PORT = 5050

def reader(sock):
    buf = b""
    while True:
        data = sock.recv(4096)
        if not data:
            break
        buf += data
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if line.strip():
                try:
                    print("RX", json.loads(line.decode()))
                except:
                    pass

def send(sock, obj):
    sock.sendall((json.dumps(obj) + "\n").encode())

def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))
    send(s, {"type": "register"})
    print("CLIENT READY. comenzi: arm | disarm | exit")

    threading.Thread(target=reader, args=(s,), daemon=True).start()

    while True:
        cmd = input("> ").strip().lower()
        if cmd == "arm":
            send(s, {"type": "cmd", "action": "arm"})
        elif cmd == "disarm":
            send(s, {"type": "cmd", "action": "disarm"})
        elif cmd == "exit":
            break

    s.close()

if __name__ == "__main__":
    main()
