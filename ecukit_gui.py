#!/usr/bin/env python3
"""ecukit GUI: open an ECU file, see what can be done in plain language, and save a
corrected copy. Pick a language at the top. The original file is never changed; every
result is written to a new file next to it, with the checksum corrected.

Runs with the standard library only (Tkinter). Double-click, or: python3 ecukit_gui.py
"""
import io
import os
import sys
import contextlib
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import ecukit

# Each language gives the short UI strings. Keys are shared across languages.
LANGS = {
    "English": {
        "_native": "English",
        "title": "ecukit",
        "open": "Open file...",
        "no_file": "No file open. Click \"Open file...\" and pick a .bin or .ori file.",
        "lang": "Language",
        "advanced": "Advanced: also use rules not yet confirmed on a reference",
        "file": "File",
        "size": "Size",
        "checksum_ok": "Checksum: all blocks correct",
        "checksum_bad": "Checksum: {n} block(s) need correction",
        "checksum_none": "Checksum: not a Bosch EDC16 file (no blocks found)",
        "can_do": "What can be done with this file:",
        "none_found": "No automatic edit matched this file. You can still repair the checksum.",
        "act_fixsum": "Repair checksum",
        "act_dpf": "DPF off",
        "act_egr": "EGR off",
        "act_immo": "Immo off",
        "act_dtc": "Remove all fault codes (DTC)",
        "dtc_found": "{n} fault codes (DTC) found",
        "working": "Working...",
        "saved": "Saved",
        "saved_msg": "Saved to:\n{path}\n\n{detail}",
        "nothing": "Nothing to change for this action.",
        "error": "Error",
        "warn": "Experimental. Edits are reconstructed from real files and may be wrong. "
                "Always check the result against a known-good file before writing it to an "
                "ECU. A wrong edit can damage the ECU.",
        "done_fixsum": "Checksum corrected.",
        "done_edit": "{n} bytes changed. Checksum corrected.",
        "done_dtc": "{n} fault codes removed. Checksum corrected.",
    },
    "Română": {
        "_native": "Română",
        "title": "ecukit",
        "open": "Deschide fișier...",
        "no_file": "Niciun fișier deschis. Apasă „Deschide fișier...\" și alege un .bin sau .ori.",
        "lang": "Limbă",
        "advanced": "Avansat: folosește și reguli neconfirmate pe o referință",
        "file": "Fișier",
        "size": "Dimensiune",
        "checksum_ok": "Checksum: toate blocurile corecte",
        "checksum_bad": "Checksum: {n} bloc(uri) de corectat",
        "checksum_none": "Checksum: nu e fișier Bosch EDC16 (niciun bloc găsit)",
        "can_do": "Ce se poate face cu acest fișier:",
        "none_found": "Nicio editare automată nu se potrivește. Poți totuși corecta checksum-ul.",
        "act_fixsum": "Corectează checksum",
        "act_dpf": "DPF off",
        "act_egr": "EGR off",
        "act_immo": "Immo off",
        "act_dtc": "Șterge toate codurile de eroare (DTC)",
        "dtc_found": "{n} coduri de eroare (DTC) găsite",
        "working": "Se lucrează...",
        "saved": "Salvat",
        "saved_msg": "Salvat în:\n{path}\n\n{detail}",
        "nothing": "Nimic de schimbat pentru această acțiune.",
        "error": "Eroare",
        "warn": "Experimental. Editările sunt reconstruite din fișiere reale și pot fi greșite. "
                "Verifică mereu rezultatul cu un fișier bun cunoscut înainte să-l scrii în ECU. "
                "O editare greșită poate strica ECU-ul.",
        "done_fixsum": "Checksum corectat.",
        "done_edit": "{n} octeți schimbați. Checksum corectat.",
        "done_dtc": "{n} coduri de eroare șterse. Checksum corectat.",
    },
    "Deutsch": {
        "_native": "Deutsch",
        "title": "ecukit",
        "open": "Datei öffnen...",
        "no_file": "Keine Datei geöffnet. Auf \"Datei öffnen...\" klicken und eine .bin oder .ori wählen.",
        "lang": "Sprache",
        "advanced": "Erweitert: auch nicht an einer Referenz bestätigte Regeln verwenden",
        "file": "Datei",
        "size": "Größe",
        "checksum_ok": "Prüfsumme: alle Blöcke korrekt",
        "checksum_bad": "Prüfsumme: {n} Block/Blöcke zu korrigieren",
        "checksum_none": "Prüfsumme: keine Bosch EDC16 Datei (keine Blöcke gefunden)",
        "can_do": "Was mit dieser Datei möglich ist:",
        "none_found": "Keine automatische Änderung passte. Die Prüfsumme kann trotzdem korrigiert werden.",
        "act_fixsum": "Prüfsumme korrigieren",
        "act_dpf": "DPF aus",
        "act_egr": "AGR aus",
        "act_immo": "Immo aus",
        "act_dtc": "Alle Fehlercodes (DTC) entfernen",
        "dtc_found": "{n} Fehlercodes (DTC) gefunden",
        "working": "Wird bearbeitet...",
        "saved": "Gespeichert",
        "saved_msg": "Gespeichert unter:\n{path}\n\n{detail}",
        "nothing": "Für diese Aktion nichts zu ändern.",
        "error": "Fehler",
        "warn": "Experimentell. Änderungen sind aus echten Dateien rekonstruiert und können falsch sein. "
                "Das Ergebnis immer gegen eine bekannt gute Datei prüfen, bevor es ins Steuergerät "
                "geschrieben wird. Eine falsche Änderung kann das Steuergerät beschädigen.",
        "done_fixsum": "Prüfsumme korrigiert.",
        "done_edit": "{n} Bytes geändert. Prüfsumme korrigiert.",
        "done_dtc": "{n} Fehlercodes entfernt. Prüfsumme korrigiert.",
    },
    "Italiano": {
        "_native": "Italiano",
        "title": "ecukit",
        "open": "Apri file...",
        "no_file": "Nessun file aperto. Clicca \"Apri file...\" e scegli un .bin o .ori.",
        "lang": "Lingua",
        "advanced": "Avanzato: usa anche regole non confermate su un riferimento",
        "file": "File",
        "size": "Dimensione",
        "checksum_ok": "Checksum: tutti i blocchi corretti",
        "checksum_bad": "Checksum: {n} blocco/i da correggere",
        "checksum_none": "Checksum: non è un file Bosch EDC16 (nessun blocco trovato)",
        "can_do": "Cosa si può fare con questo file:",
        "none_found": "Nessuna modifica automatica corrisponde. Puoi comunque correggere il checksum.",
        "act_fixsum": "Correggi checksum",
        "act_dpf": "DPF off",
        "act_egr": "EGR off",
        "act_immo": "Immo off",
        "act_dtc": "Rimuovi tutti i codici errore (DTC)",
        "dtc_found": "{n} codici errore (DTC) trovati",
        "working": "In corso...",
        "saved": "Salvato",
        "saved_msg": "Salvato in:\n{path}\n\n{detail}",
        "nothing": "Niente da cambiare per questa azione.",
        "error": "Errore",
        "warn": "Sperimentale. Le modifiche sono ricostruite da file reali e possono essere errate. "
                "Verifica sempre il risultato con un file noto buono prima di scriverlo nella "
                "centralina. Una modifica errata può danneggiare la centralina.",
        "done_fixsum": "Checksum corretto.",
        "done_edit": "{n} byte cambiati. Checksum corretto.",
        "done_dtc": "{n} codici errore rimossi. Checksum corretto.",
    },
    "Français": {
        "_native": "Français",
        "title": "ecukit",
        "open": "Ouvrir un fichier...",
        "no_file": "Aucun fichier ouvert. Cliquez sur \"Ouvrir un fichier...\" et choisissez un .bin ou .ori.",
        "lang": "Langue",
        "advanced": "Avancé : utiliser aussi les règles non confirmées sur une référence",
        "file": "Fichier",
        "size": "Taille",
        "checksum_ok": "Somme de contrôle : tous les blocs corrects",
        "checksum_bad": "Somme de contrôle : {n} bloc(s) à corriger",
        "checksum_none": "Somme de contrôle : pas un fichier Bosch EDC16 (aucun bloc trouvé)",
        "can_do": "Ce qui est possible avec ce fichier :",
        "none_found": "Aucune modification automatique ne correspond. Vous pouvez corriger la somme de contrôle.",
        "act_fixsum": "Corriger la somme de contrôle",
        "act_dpf": "FAP off",
        "act_egr": "EGR off",
        "act_immo": "Immo off",
        "act_dtc": "Supprimer tous les codes défaut (DTC)",
        "dtc_found": "{n} codes défaut (DTC) trouvés",
        "working": "En cours...",
        "saved": "Enregistré",
        "saved_msg": "Enregistré dans :\n{path}\n\n{detail}",
        "nothing": "Rien à changer pour cette action.",
        "error": "Erreur",
        "warn": "Expérimental. Les modifications sont reconstruites à partir de fichiers réels et "
                "peuvent être fausses. Vérifiez toujours le résultat avec un fichier de référence "
                "avant de l'écrire dans le calculateur. Une mauvaise modification peut l'endommager.",
        "done_fixsum": "Somme de contrôle corrigée.",
        "done_edit": "{n} octets modifiés. Somme de contrôle corrigée.",
        "done_dtc": "{n} codes défaut supprimés. Somme de contrôle corrigée.",
    },
    "Español": {
        "_native": "Español",
        "title": "ecukit",
        "open": "Abrir archivo...",
        "no_file": "Ningún archivo abierto. Haz clic en \"Abrir archivo...\" y elige un .bin o .ori.",
        "lang": "Idioma",
        "advanced": "Avanzado: usar también reglas no confirmadas en una referencia",
        "file": "Archivo",
        "size": "Tamaño",
        "checksum_ok": "Checksum: todos los bloques correctos",
        "checksum_bad": "Checksum: {n} bloque(s) por corregir",
        "checksum_none": "Checksum: no es un archivo Bosch EDC16 (sin bloques)",
        "can_do": "Qué se puede hacer con este archivo:",
        "none_found": "Ninguna edición automática coincide. Aún puedes corregir el checksum.",
        "act_fixsum": "Corregir checksum",
        "act_dpf": "DPF off",
        "act_egr": "EGR off",
        "act_immo": "Immo off",
        "act_dtc": "Eliminar todos los códigos de avería (DTC)",
        "dtc_found": "{n} códigos de avería (DTC) encontrados",
        "working": "Trabajando...",
        "saved": "Guardado",
        "saved_msg": "Guardado en:\n{path}\n\n{detail}",
        "nothing": "Nada que cambiar para esta acción.",
        "error": "Error",
        "warn": "Experimental. Las ediciones se reconstruyen de archivos reales y pueden ser "
                "erróneas. Comprueba siempre el resultado con un archivo de referencia antes de "
                "escribirlo en la centralita. Una edición errónea puede dañarla.",
        "done_fixsum": "Checksum corregido.",
        "done_edit": "{n} bytes cambiados. Checksum corregido.",
        "done_dtc": "{n} códigos de avería eliminados. Checksum corregido.",
    },
}


def _capture(fn, *args, **kwargs):
    """Run an ecukit function, returning (return_value, combined_text)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rv = fn(*args, **kwargs)
    return rv, buf.getvalue()


def _rule_hits(data, tool, include_unvalidated):
    """Names of rules of a tool that would actually apply to this data."""
    hits = []
    for r in ecukit._load_rules():
        if r["tool"] != tool or not ecukit._applicable(r):
            continue
        if not include_unvalidated and r.get("status") != "validated":
            continue
        pos = data.find(ecukit._sig(r))
        if pos < 0:
            continue
        if r.get("expect"):
            cand = ecukit._collect(data, r["name"], r, pos)
            exp = bytes.fromhex(r["expect"].replace(" ", ""))
            if bytes(old for _, _, old, _ in cand) != exp:
                continue
        hits.append(r["name"])
    return hits


def _free_path(src, tag):
    stem, _ = os.path.splitext(src)
    cand = f"{stem}_{tag}.bin"
    i = 2
    while os.path.lexists(cand):
        cand = f"{stem}_{tag}_{i}.bin"
        i += 1
    return cand


class App:
    def __init__(self, root):
        self.root = root
        self.path = None
        self.data = b""
        self.lang = "English"
        self.adv = tk.BooleanVar(value=False)

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        self.open_btn = ttk.Button(top, text="", command=self.open_file)
        self.open_btn.pack(side="left")
        self.lang_lbl = ttk.Label(top, text="")
        self.lang_lbl.pack(side="left", padx=(16, 4))
        self.lang_box = ttk.Combobox(top, state="readonly", width=12,
                                     values=[LANGS[k]["_native"] for k in LANGS])
        self.lang_box.set(LANGS[self.lang]["_native"])
        self.lang_box.bind("<<ComboboxSelected>>", self.on_lang)
        self.lang_box.pack(side="left")
        self.adv_chk = ttk.Checkbutton(top, text="", variable=self.adv, command=self.refresh)
        self.adv_chk.pack(side="right")

        self.summary = tk.Text(root, height=12, width=74, wrap="word", state="disabled",
                               relief="flat", background="#f4f4f4")
        self.summary.pack(fill="both", expand=True, padx=10)

        self.actions = ttk.Frame(root, padding=(10, 6))
        self.actions.pack(fill="x")

        self.warn = ttk.Label(root, text="", wraplength=620, foreground="#8a1f1f",
                              padding=(10, 6))
        self.warn.pack(fill="x")

        self.retexts()

    def t(self, key, **kw):
        s = LANGS[self.lang].get(key, key)
        return s.format(**kw) if kw else s

    def on_lang(self, _evt):
        native = self.lang_box.get()
        for k, v in LANGS.items():
            if v["_native"] == native:
                self.lang = k
                break
        self.retexts()
        self.refresh()

    def retexts(self):
        self.root.title(self.t("title"))
        self.open_btn.config(text=self.t("open"))
        self.lang_lbl.config(text=self.t("lang") + ":")
        self.adv_chk.config(text=self.t("advanced"))
        self.warn.config(text=self.t("warn"))
        if not self.path:
            self.set_summary(self.t("no_file"))

    def set_summary(self, text):
        self.summary.config(state="normal")
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", text)
        self.summary.config(state="disabled")

    def open_file(self):
        # macOS Tk crashes its native open panel on some filetypes specs (mixed
        # case, multi-dot patterns like *.ori.dat), so there we filter nothing
        # and let the user pick any file. Other platforms get the ECU filter.
        kwargs = {}
        if sys.platform != "darwin":
            kwargs["filetypes"] = [
                ("ECU files", ("*.bin", "*.ori", "*.hex", "*.mod", "*.dat", "*.s19")),
                ("All files", "*.*"),
            ]
        try:
            p = filedialog.askopenfilename(**kwargs)
        except tk.TclError:
            p = filedialog.askopenfilename()  # fall back to no filter
        if not p:
            return
        try:
            with open(p, "rb") as f:
                self.data = f.read()
            self.path = p
            self.refresh()
        except Exception as e:  # noqa: BLE001 - never let opening a file crash the app
            messagebox.showerror(self.t("error"), str(e))

    def refresh(self):
        for w in self.actions.winfo_children():
            w.destroy()
        if not self.path:
            return
        data = bytearray(self.data)
        lines = [f"{self.t('file')}: {os.path.basename(self.path)}",
                 f"{self.t('size')}: {len(data):,} B"]

        regs = list(ecukit.regions(data))
        bad = 0
        if regs:
            from struct import unpack_from
            for s, e, c in regs:
                if ecukit.block_sum(data, s, e) != ecukit.GOOD_SUM:
                    bad += 1
            lines.append(self.t("checksum_ok") if bad == 0 else self.t("checksum_bad", n=bad))
        else:
            lines.append(self.t("checksum_none"))

        adv = self.adv.get()
        avail = []
        if regs and bad:
            avail.append(("fixsum", self.t("act_fixsum")))
        for tool, key in (("dpf", "act_dpf"), ("egr", "act_egr"), ("immo", "act_immo")):
            if _rule_hits(data, tool, adv):
                avail.append((tool, self.t(key)))
        dtc_type, dtc_n = self._dtc_probe(bytes(data))
        if dtc_n:
            lines.append(self.t("dtc_found", n=dtc_n))
            avail.append(("dtc", self.t("act_dtc")))

        lines.append("")
        lines.append(self.t("can_do"))
        if not avail or (len(avail) == 1 and avail[0][0] == "fixsum"):
            lines.append("  - " + self.t("none_found"))
        self.set_summary("\n".join(lines))

        for op, label in avail:
            ttk.Button(self.actions, text=label,
                       command=lambda o=op, t=dtc_type: self.do(o, t)).pack(side="left", padx=4)

    def _dtc_probe(self, data):
        for ecu in ("edc16u", "edc16cp", "me7"):
            try:
                *_, entries = ecukit._dtc_detect(data, ecu)
                codes = {c for c, _ in entries if c}
                if codes:
                    return ecu, len(codes)
            except Exception:
                continue
        return None, 0

    def do(self, op, dtc_type):
        try:
            if op == "fixsum":
                out = _free_path(self.path, "fixed")
                _, txt = _capture(ecukit.fixsum, self.path, out)
                detail = self.t("done_fixsum")
            elif op in ("dpf", "egr", "immo"):
                fn = {"dpf": ecukit.dpf, "egr": ecukit.egr, "immo": ecukit.immo}[op]
                out = _free_path(self.path, op)
                rv, txt = _capture(fn, self.path, out, True, True, [], [], self.adv.get())
                if not os.path.lexists(out):
                    messagebox.showinfo(self.t("saved"), self.t("nothing"))
                    return
                n = sum(1 for ln in txt.splitlines() if "->" in ln and "(unchanged)" not in ln)
                detail = self.t("done_edit", n=n)
            elif op == "dtc":
                tmp = _free_path(self.path, "dtc_tmp")
                rv, txt = _capture(ecukit.dtc, self.path, dtc_type, [], True, tmp)
                out = _free_path(self.path, "dtc_off")
                _capture(ecukit.fixsum, tmp, out)
                os.unlink(tmp)
                n = sum(1 for ln in txt.splitlines() if "Removed" in ln)
                detail = self.t("done_dtc", n=n)
            else:
                return
            messagebox.showinfo(self.t("saved"), self.t("saved_msg", path=out, detail=detail))
            self.refresh()
        except Exception as e:  # noqa: BLE001 - surface any failure to the user
            messagebox.showerror(self.t("error"), str(e))


def _set_window_icon(root):
    """Set the window/taskbar icon from the bundled PNG. Cosmetic: any failure
    is ignored so a missing or unreadable icon never stops the app."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for cand in (os.path.join(base, "winicon.png"),
                 os.path.join(base, "assets", "winicon.png")):
        if os.path.exists(cand):
            try:
                img = tk.PhotoImage(file=cand)
                root.iconphoto(True, img)
                root._icon_ref = img  # keep a reference so it is not garbage-collected
                return
            except Exception:  # noqa: BLE001
                pass


def main():
    root = tk.Tk()
    _set_window_icon(root)
    try:
        root.minsize(680, 460)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
