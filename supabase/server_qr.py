"""Show a private PQCN1 QR locally, without a file, URL or command-line secret."""
import re
import tkinter as tk
from tkinter import messagebox
import qrcode


def main():
    root = tk.Tk()
    root.title("PQC Messenger • Server QR")
    root.resizable(False, False)
    tk.Label(root, text="Supabase Vault server kodini joylang", pady=14).pack()
    entry = tk.Entry(root, show="*", width=46, exportselection=False)
    entry.pack(padx=20)
    entry.focus_set()

    def render(event=None):
        code = entry.get().strip()
        entry.delete(0, tk.END)
        if not re.fullmatch(r"PQCN1\|zufswxmeinjbexahmhri\.supabase\.co\|13feed00[0-9a-f]{56}", code):
            messagebox.showerror("Xato", "PQC Messenger uchun to‘liq PQCN1 qatorini kiriting.")
            return
        qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(code)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        size = len(matrix)
        scale = max(2, min(9, (root.winfo_screenheight() - 220) // size))
        for child in root.winfo_children():
            child.destroy()
        root.unbind("<Return>")
        tk.Label(root, text="Faqat o‘z telefoningizda skanerlang. 60 soniyada yopiladi.").pack()
        canvas = tk.Canvas(root, width=size*scale, height=size*scale, bg="white", highlightthickness=0)
        canvas.pack(padx=12, pady=12)
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    canvas.create_rectangle(x*scale, y*scale, (x+1)*scale, (y+1)*scale,
                                            fill="black", outline="")
        tk.Button(root, text="Yopish", command=root.destroy).pack(pady=6)
        root.after(60000, root.destroy)

    tk.Button(root, text="QR yaratish", command=render).pack(pady=14)
    root.bind("<Return>", render)
    root.bind("<Escape>", lambda event: root.destroy())
    root.mainloop()


if __name__ == "__main__":
    main()
