"""One-terminal demo using the local synthetic handshake. Never enter secrets."""
import argparse
import sys

from integrated_message_v1 import HEADER, MAX_BODY, MessageRejected
from test_integrated_message_v1 import channel


HELP = """Matn yozib Enter bosing. Har xabardan so‘ng navbat almashadi.
  /a       A nomidan yozish        /b        B nomidan yozish
  /packet  Oxirgi paketni ko‘rish  /replay   Oxirgi paketni qayta uzatish
  /stats   Yetkazilgan xabarlar    /new      Yangi sessiya
  /help    Buyruqlar               /quit     Chiqish
Xabarni / bilan boshlash uchun // yozing."""


def chat(read=input, write=print, mode="WAL"):
    write("PQC Messenger  |  Mahalliy demo  |  AES-256-GCM")
    write("Sintetik handshake va ochiq test kalitlari. Maxfiy ma’lumot kiritmang.")
    write("Ikkala tomon shu terminalda. Vaqtinchalik bazalar chiqishda o‘chadi.")
    write(HELP)
    while True:
        with channel(mode) as (left, ih, right, rh, _, _, _):
            peers = {"A": (left, ih), "B": (right, rh)}
            side = "A"
            counts = {"A": 0, "B": 0}
            last = None
            write(f"Yangi sessiya ochildi  |  SQLite {mode}")
            while True:
                other = "B" if side == "A" else "A"
                line = read(f"{side} → {other}  › ")
                if not line.strip():
                    continue
                if line.startswith("/") and not line.startswith("//"):
                    cmd = line.strip().lower()
                    if cmd == "/quit":
                        return
                    if cmd == "/new":
                        break
                    if cmd in ("/a", "/b"):
                        side = cmd[-1].upper()
                    elif cmd == "/help":
                        write(HELP)
                    elif cmd == "/stats":
                        write(f"A → B  {counts['A']}    B → A  {counts['B']}")
                    elif cmd in ("/packet", "/replay"):
                        if last is None:
                            write("Hali paket yo‘q.")
                            continue
                        target, packet = last
                        if cmd == "/packet":
                            _, _, _, sid, counter, size = HEADER.unpack_from(packet)
                            write(f"SID {sid.hex()}  |  №{counter}  |  matn {size} bayt")
                            write(f"Paket HEX ({len(packet)} bayt)  {packet.hex()}")
                        else:
                            receiver, handle = peers[target]
                            try:
                                receiver.decrypt_message(handle, packet)
                            except MessageRejected:
                                write("Takroriy paket rad etildi.")
                            else:
                                raise RuntimeError("Takroriy paket qabul qilindi")
                    else:
                        write("Noma’lum buyruq. /help orqali ro‘yxatni ko‘ring.")
                    continue

                if line.startswith("//"):
                    line = line[1:]
                try:
                    body = line.encode("utf-8")
                except UnicodeEncodeError:
                    write("UTF-8 matn kiriting.")
                    continue
                if len(body) > MAX_BODY:
                    write(f"Xabar juda uzun. Chegara {MAX_BODY} bayt.")
                    continue
                sender, source = peers[side]
                receiver, target = peers[other]
                packet = sender.encrypt_message(source, body)
                decoded = receiver.decrypt_message(target, packet).decode("utf-8")
                # Escape control characters before rendering decrypted text.
                visible = "".join(ch if ch.isprintable() else ascii(ch)[1:-1] for ch in decoded)
                write(f"{other} qabul qildi  › {visible}")
                counts[side] += 1
                last = (other, packet)
                side = other


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("WAL", "DELETE"), default="WAL")
    args = parser.parse_args()
    try:
        chat(mode=args.mode)
    except (EOFError, KeyboardInterrupt):
        print()
    except MessageRejected:
        print("Xabar rad etildi. Sessiya to‘xtatildi.", file=sys.stderr)
        return 1
    print("Demo yakunlandi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
