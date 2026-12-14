"""Local demonstration only. Synthetic handshake and public fixture keys."""
from integrated_message_v1 import MessageRejected
from test_integrated_message_v1 import channel


def main():
    print("Local demo | synthetic handshake | two temporary SQLite databases")
    with channel() as (left, ih, right, rh, _, _, _):
        packet = left.encrypt_message(ih, "Salom, PQC Messenger! 🔐".encode())
        print("Packet (hex)", packet.hex())
        print("Responder received", right.decrypt_message(rh, packet).decode())
        reply = right.encrypt_message(rh, "Xabaringiz yetib keldi!".encode())
        print("Initiator received", left.decrypt_message(ih, reply).decode())
        try:
            right.decrypt_message(rh, packet)
        except MessageRejected:
            print("Replay rejected")
        else:
            raise RuntimeError("Replay unexpectedly accepted")


if __name__ == "__main__":
    main()
