import json
import random
import socket
import time

HOST = "127.0.0.1"
PORT = 5050

def send(sock, obj):
    sock.sendall((json.dumps(obj) + "\n").encode())

def clamp(x, lo, hi):
    return max(lo, min(hi, x))

def main():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((HOST, PORT))
    print("SENSOR CONNECTED")

    temp = 25.5
    ph = 7.2
    level = 40.0

    while True:
        temp += random.uniform(-0.15, 0.15)
        ph += random.uniform(-0.05, 0.05)
        level += random.uniform(-0.10, 0.03) 

        temp = clamp(temp, 20.0, 30.0)
        ph = clamp(ph, 6.0, 8.5)
        level = clamp(level, 20.0, 50.0)

        send(s, {"type": "reading", "temp": round(temp, 2), "ph": round(ph, 2), "level": round(level, 2)})
        time.sleep(1)

if __name__ == "__main__":
    main()
