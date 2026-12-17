#!/usr/bin/env python3
"""Two-device LAN test relay. No message persistence. Forward opaque packets."""
import argparse, asyncio, hashlib, hmac, ipaddress, json, os, secrets, shutil
import ssl, subprocess, sys, tempfile
from pathlib import Path
from aiohttp import web, WSMsgType
import qrcode

def private(s):
    try:
        addr = ipaddress.IPv4Address(s)
        return any(addr in ipaddress.ip_network(n) for n in
                   ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    except ValueError:
        return False

def local_ip():
    rows = json.loads(subprocess.check_output(["ip","-j","-4","addr","show","up"]))
    choices = [(i["ifname"], a["local"]) for i in rows for a in i["addr_info"]
               if a.get("scope")=="global" and private(a["local"])]
    wifi = [e for e in choices if e[0].startswith(("wl","wifi"))]
    if len(wifi or choices)==1:
        return (wifi or choices)[0][1]
    raise SystemExit("Wi-Fi IP ni ko‘rsating. Masalan --ip 192.168.1.10   " + str(choices))

def identity(folder, host):
    cert, key = folder/"cert.pem", folder/"key.pem"
    subprocess.run(["openssl","req","-new","-x509","-newkey","rsa:2048","-nodes",
                    "-days","1","-subj","/CN=PQC LAN","-addext",f"subjectAltName=IP:{host}",
                    "-keyout",str(key),"-out",str(cert)], check=True, stderr=subprocess.PIPE)
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    key.unlink()
    return ctx, pin

def envelope(data):
    if len(data) < 12 or data[4] != 1:
        return False
    if data[:4] == b"PQCH":
        return (len(data) == {1:8601, 2:4601, 3:76, 4:76}.get(data[5])
                and data[6:8] == bytes([0, 1])
                and int.from_bytes(data[8:12], "big") == len(data)-12)
    return (data[:4] == b"PQCM" and 67 <= len(data) <= 65602
            and data[5] in (1, 2)
            and int.from_bytes(data[46:50], "big") == len(data)-66)


def relay(token, pqch=False):
    paired = False
    peers = set()
    lock = asyncio.Lock()
    async def status():
        for peer in tuple(peers):
            if not peer.closed:
                try:
                    await peer.send_str("READY" if len(peers)==2 else "WAIT")
                except ConnectionError:
                    pass

    async def connect(req):
        nonlocal paired
        if not hmac.compare_digest(req.headers.get("Authorization","").encode(),
                                   ("Bearer "+token).encode()):
            raise web.HTTPUnauthorized()
        if req.headers.get("Origin") is not None:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=65603 if pqch else 12288, compress=False)
        async with lock:
            if paired or len(peers)>=2:
                raise web.HTTPConflict()
            await ws.prepare(req)
            peers.add(ws)
            paired = pqch and len(peers) == 2
            await status()
        print("Ulangan telefonlar",len(peers),flush=True)
        try:
            async for msg in ws:
                if pqch:
                    other = next((p for p in peers if p is not ws and not p.closed), None)
                    if (not paired or other is None or msg.type != WSMsgType.BINARY
                            or not envelope(msg.data)):
                        await ws.close(code=1008)
                        break
                    try:
                        await asyncio.wait_for(other.send_bytes(msg.data), 10)
                    except (ConnectionError, asyncio.TimeoutError):
                        break
                    continue
                if msg.type!=WSMsgType.TEXT or not msg.data.startswith("L3 ") or not msg.data[3:].strip():
                    await ws.close(code=1008)
                    break
                async with lock:
                    other = next((p for p in peers if p is not ws and not p.closed),None)
                    if other is None:
                        await ws.send_str("WAIT")
                        continue
                    try:
                        await other.send_str(msg.data)
                    except ConnectionError:
                        await ws.send_str("WAIT")
                        continue
        finally:
            async with lock:
                peers.discard(ws)
                remaining = tuple(peers)
                if not paired:
                    await status()
            if paired:
                for peer in remaining:
                    await peer.close(code=1001)
            print("Ulangan telefonlar",len(peers),flush=True)
        return ws

    async def shutdown(app):
        await asyncio.gather(*(p.close(code=1001) for p in tuple(peers)), return_exceptions=True)

    app=web.Application()
    app.router.add_get("/pqch" if pqch else "/chat",connect)
    app.on_shutdown.append(shutdown)
    return app

async def serve(folder,host,port,pqch=False):
    ctx,pin=identity(folder,host)
    token=secrets.token_hex(16)
    runner=web.AppRunner(relay(token,pqch),access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner,host,port,ssl_context=ctx).start()
        qr=qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
        mode = "PQCH1" if pqch else "PQCL3"
        qr.add_data(f"{mode}|{host}|{port}|{pin}|{token}")
        qr.make(fit=True)
        image=folder/"pair.png"
        qr.make_image().save(str(image))
        print(f"PQC LAN   {host}:{port}   •   2 ta telefon")
        if pqch:
            print("PQCH1. Ikkala qurilma uchun bitta QR. Juftlik uzilsa serverni qayta ishga tushiring.")
        else:
            print("Bir xil Wi-Fi orqali birinchi telefonda ushbu QR-kodni skanerlang.")
            print("QR-kodni ulashmang. Faqat birinchi telefon skanerlasin. Chiqish uchun Ctrl+C.")
        qr.print_ascii(invert=True, tty=False)
        print("QR rasm",image,flush=True)
        if (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")) and shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open",str(image)], stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--pqch", action="store_true", help="Binary PQCH1 and PQCM1 only")
    parser.add_argument("--ip")
    parser.add_argument("--port",type=int,default=8767)
    args=parser.parse_args()
    host=args.ip or local_ip()
    if (host!="127.0.0.1" and not private(host)) or not 1024<=args.port<=65535:
        parser.error("LAN IPv4 va 1024–65535 port talab qilinadi")
    with tempfile.TemporaryDirectory(prefix="pqc-lan-") as tmp:
        try:
            asyncio.run(serve(Path(tmp),host,args.port,args.pqch))
        except KeyboardInterrupt:
            print("Server yopildi.")
        except OSError as exc:
            sys.exit(f"Server ochilmadi. IP va portni tekshiring. {exc}")

if __name__=="__main__":
    main()
