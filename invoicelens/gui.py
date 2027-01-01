"""Small offline desktop review interface (requires Python with Tk)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .report import export
from .runner import scan


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("InvoiceLens · Локальная проверка документов")
        root.geometry("1000x560")
        self.source = tk.StringVar()
        self.ocr = tk.BooleanVar(value=False)
        self.language = tk.StringVar(value="rus+eng")
        self.status = tk.StringVar(value="Выберите папку с копиями счетов или чеков.")
        self.records = []
        self.events: queue.Queue = queue.Queue()
        self.busy = False
        frame = ttk.Frame(root, padding=14)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Проверка счетов и чеков", font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Документы остаются на этом компьютере. Исходники не изменяются.").pack(anchor="w", pady=(2, 12))
        row = ttk.Frame(frame)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.source, state="readonly").pack(side="left", fill="x", expand=True)
        self.pick = ttk.Button(row, text="Выбрать папку", command=self.pick_folder)
        self.pick.pack(side="left", padx=5)
        self.single = ttk.Button(row, text="Файл", command=self.pick_file)
        self.single.pack(side="left")
        options = ttk.Frame(frame)
        options.pack(fill="x", pady=10)
        self.ocr_box = ttk.Checkbutton(options, text="OCR изображений (Tesseract)", variable=self.ocr)
        self.ocr_box.pack(side="left")
        self.lang_box = ttk.Combobox(options, textvariable=self.language, values=("rus+eng", "eng", "rus"), width=9, state="readonly")
        self.lang_box.pack(side="left", padx=8)
        self.run = ttk.Button(options, text="Проверить", command=self.start_scan)
        self.run.pack(side="right")
        self.save = ttk.Button(options, text="Экспорт отчёта", command=self.save_report, state="disabled")
        self.save.pack(side="right", padx=8)
        columns = ("source", "supplier", "invoice", "date", "total", "currency", "status", "flags")
        table = ttk.Frame(frame)
        table.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(table, columns=columns, show="headings", selectmode="browse")
        labels = ("Файл", "Поставщик", "Номер", "Дата", "Сумма", "Валюта", "Статус", "Замечания")
        widths = (140, 140, 90, 90, 85, 65, 75, 330)
        for col, label, width in zip(columns, labels, widths):
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, minwidth=55, stretch=(col == "flags"))
        vertical = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        ttk.Label(frame, textvariable=self.status, wraplength=950).pack(anchor="w", pady=(10, 0))
        root.after(100, self.poll)

    def reset(self):
        self.records = []
        self.save.configure(state="disabled")
        for item in self.tree.get_children():
            self.tree.delete(item)

    def pick_folder(self):
        path = filedialog.askdirectory(title="Папка с документами")
        if path:
            self.source.set(path)
            self.reset()
            self.status.set("Папка выбрана. Нажмите «Проверить».")

    def pick_file(self):
        path = filedialog.askopenfilename(title="Документ", filetypes=[
            ("Документы", "*.txt *.pdf *.png *.jpg *.jpeg *.tif *.tiff"), ("Все файлы", "*.*")])
        if path:
            self.source.set(path)
            self.reset()
            self.status.set("Файл выбран. Нажмите «Проверить».")

    def start_scan(self):
        if self.busy or not self.source.get():
            return
        self.reset()
        self.busy = True
        self.set_controls(False)
        source, ocr, lang = Path(self.source.get()), self.ocr.get(), self.language.get()
        self.status.set("Проверяю документы локально…")

        def worker():
            try:
                self.events.put(("ok", scan(source, ocr=ocr, language=lang)))
            except (ValueError, OSError) as exc:
                self.events.put(("error", str(exc)))
            except Exception:
                self.events.put(("error", "Не удалось завершить проверку. Проверьте файлы и зависимости."))

        threading.Thread(target=worker, daemon=True).start()

    def set_controls(self, enabled):
        state = "normal" if enabled else "disabled"
        for widget in (self.pick, self.single, self.run, self.ocr_box):
            widget.configure(state=state)
        self.lang_box.configure(state="readonly" if enabled else "disabled")

    def poll(self):
        try:
            kind, data = self.events.get_nowait()
        except queue.Empty:
            self.root.after(100, self.poll)
            return
        self.busy = False
        self.set_controls(True)
        if kind == "error":
            self.status.set("Проверка не завершена.")
            messagebox.showerror("InvoiceLens", data)
        else:
            self.records = data
            for record in data:
                row = record.public()
                self.tree.insert("", "end", values=(row["source"], row["supplier"], row["invoice_id"],
                    row["date"], row["total"], row["currency"], "Проверить" if record.flags else "Извлечено",
                    " | ".join(record.flags) + (f" · Дубликат: {record.duplicate_of}" if record.duplicate_of else "")))
            flagged = sum(bool(r.flags) for r in data)
            self.status.set(f"Документов: {len(data)}. Требуют проверки: {flagged}. Проверьте данные перед использованием.")
            self.save.configure(state="normal")
        self.root.after(100, self.poll)

    def save_report(self):
        if not self.records:
            return
        parent = filedialog.askdirectory(title="Куда сохранить новый отчёт")
        if not parent:
            return
        out = Path(parent) / ("InvoiceLens-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        try:
            export(self.records, out)
        except OSError as exc:
            messagebox.showerror("Экспорт", str(exc))
            return
        self.status.set(f"Отчёт сохранён: {out}")
        messagebox.showinfo("Экспорт", f"Созданы Excel, CSV и JSON:\n{out}")


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
