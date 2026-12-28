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
        "dtc_found": "{n} active fault codes (DTC)",
        "dtc_off": "fault codes switched off",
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
        "recommended": "recommended",
        "not_available": "no rule for this ECU yet",
        "already_ok": "already correct",
        "hint": "Pick an action above. The result is saved as a new file next to the original, with the checksum corrected. The original file is never changed.",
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
        "dtc_found": "{n} coduri de eroare (DTC) active",
        "dtc_off": "coduri de eroare dezactivate",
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
        "recommended": "recomandat",
        "not_available": "nicio regulă pentru acest ECU",
        "already_ok": "deja corect",
        "hint": "Alege o acțiune de mai sus. Rezultatul se salvează ca fișier nou lângă original, cu checksum-ul corectat. Originalul nu se modifică.",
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
        "dtc_found": "{n} aktive Fehlercodes (DTC)",
        "dtc_off": "Fehlercodes deaktiviert",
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
        "recommended": "empfohlen",
        "not_available": "keine Regel für dieses Steuergerät",
        "already_ok": "bereits korrekt",
        "hint": "Wähle oben eine Aktion. Das Ergebnis wird als neue Datei neben dem Original gespeichert, mit korrigierter Prüfsumme. Das Original bleibt unverändert.",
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
        "dtc_found": "{n} codici errore (DTC) attivi",
        "dtc_off": "codici errore disattivati",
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
        "recommended": "consigliato",
        "not_available": "nessuna regola per questa ECU",
        "already_ok": "già corretto",
        "hint": "Scegli un'azione qui sopra. Il risultato è salvato come nuovo file accanto all'originale, con il checksum corretto. L'originale non viene modificato.",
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
        "dtc_found": "{n} codes défaut (DTC) actifs",
        "dtc_off": "codes défaut désactivés",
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
        "recommended": "recommandé",
        "not_available": "pas de règle pour ce calculateur",
        "already_ok": "déjà correct",
        "hint": "Choisissez une action ci-dessus. Le résultat est enregistré comme nouveau fichier à côté de l'original, somme de contrôle corrigée. L'original n'est pas modifié.",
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
        "dtc_found": "{n} códigos de avería (DTC) activos",
        "dtc_off": "códigos de avería desactivados",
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
        "recommended": "recomendado",
        "not_available": "aún sin regla para esta centralita",
        "already_ok": "ya correcto",
        "hint": "Elige una acción arriba. El resultado se guarda como un archivo nuevo junto al original, con el checksum corregido. El original no se modifica.",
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


# Palette: fixed colors, never inherited from the OS theme.
BG = "#16171a"; HEADER = "#1b1d21"; CARD = "#1e2024"; CARD_HOVER = "#24272d"
BORDER = "#2c2f36"; TEXT = "#e8e9ec"; MUTED = "#9aa0a8"; FAINT = "#6b7078"
ACCENT = "#f5a623"; ACCENT_HOVER = "#ffbf3f"; ACCENT_TEXT = "#1a1205"
GREEN = "#3ecf8e"; FOOT_BG = "#1a1412"; FOOT_TEXT = "#d98a6a"
PANEL = "#17191d"; DIM_CARD = "#191b1e"


def _asset(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for cand in (os.path.join(base, name), os.path.join(base, "assets", name)):
        if os.path.exists(cand):
            return cand
    return None


class App:
    FONT = "Helvetica"

    def __init__(self, root):
        self.root = root
        self.path = None
        self.data = b""
        self.lang = "English"
        self.adv = tk.BooleanVar(value=False)
        root.configure(bg=BG)
        try:
            root.geometry("920x660")
        except tk.TclError:
            pass

        self.f_h1 = (self.FONT, 22, "bold")
        self.f_title = (self.FONT, 16, "bold")
        self.f_body = (self.FONT, 13)
        self.f_small = (self.FONT, 12)
        self.f_card = (self.FONT, 15, "bold")

        # header
        header = tk.Frame(root, bg=HEADER)
        header.pack(fill="x")
        bar = tk.Frame(header, bg=HEADER)
        bar.pack(fill="x", padx=20, pady=14)
        self._logo = self._logo_img()
        if self._logo is not None:
            tk.Label(bar, image=self._logo, bg=HEADER).pack(side="left", padx=(0, 10))
        tk.Label(bar, text="ecu", bg=HEADER, fg=TEXT, font=self.f_h1).pack(side="left")
        tk.Label(bar, text="kit", bg=HEADER, fg=ACCENT, font=self.f_h1).pack(side="left")
        self.lang_pill = self._pill(bar, LANGS[self.lang]["_native"] + "  \u25be", self._pick_language)
        self.lang_pill.pack(side="right")
        self.lang_lbl = tk.Label(bar, text="", bg=HEADER, fg=MUTED, font=self.f_body)
        self.lang_lbl.pack(side="right", padx=(0, 10))

        # body (rebuilt on every refresh)
        self.body = tk.Frame(root, bg=BG)
        self.body.pack(fill="both", expand=True, padx=20, pady=16)

        # footer disclaimer
        foot = tk.Frame(root, bg=FOOT_BG)
        foot.pack(fill="x", side="bottom")
        self.warn = tk.Label(foot, text="", bg=FOOT_BG, fg=FOOT_TEXT, font=self.f_small,
                             justify="left", anchor="w", wraplength=870)
        self.warn.pack(fill="x", padx=20, pady=10)

        self.retexts()
        self.refresh()

    # ---------- small UI helpers ----------
    def _logo_img(self):
        path = _asset("winicon.png")
        if not path:
            return None
        try:
            img = tk.PhotoImage(file=path)
            factor = max(1, img.width() // 36)
            return img.subsample(factor, factor)
        except Exception:  # noqa: BLE001
            return None

    def _bind_click(self, widget, cb):
        widget.bind("<Button-1>", lambda _e: cb())
        for child in widget.winfo_children():
            self._bind_click(child, cb)

    def _hoverize(self, frame, widgets, base, hover):
        def enter(_e):
            for w in widgets:
                w.configure(bg=hover)
        def leave(_e):
            for w in widgets:
                w.configure(bg=base)
        frame.bind("<Enter>", enter)
        frame.bind("<Leave>", leave)

    def _pill(self, parent, text, command):
        f = tk.Frame(parent, bg=CARD_HOVER, highlightbackground=BORDER,
                     highlightthickness=1, cursor="hand2")
        lbl = tk.Label(f, text=text, bg=CARD_HOVER, fg=TEXT, font=self.f_body,
                       padx=12, pady=5)
        lbl.pack()
        self._bind_click(f, command)
        self._hoverize(f, [f, lbl], CARD_HOVER, BORDER)
        f._label = lbl
        return f

    def _button(self, parent, text, command, primary=False):
        base = ACCENT if primary else CARD_HOVER
        hover = ACCENT_HOVER if primary else BORDER
        fg = ACCENT_TEXT if primary else TEXT
        f = tk.Frame(parent, bg=base, highlightbackground=BORDER,
                     highlightthickness=0 if primary else 1, cursor="hand2")
        lbl = tk.Label(f, text=text, bg=base, fg=fg, font=(self.FONT, 14, "bold"),
                       padx=18, pady=10)
        lbl.pack()
        self._bind_click(f, command)
        self._hoverize(f, [f, lbl], base, hover)
        return f

    def _pick_language(self):
        menu = tk.Menu(self.root, tearoff=0, bg=CARD, fg=TEXT,
                       activebackground=ACCENT, activeforeground=ACCENT_TEXT, bd=0)
        for k in LANGS:
            menu.add_command(label=LANGS[k]["_native"], command=lambda kk=k: self._set_lang(kk))
        try:
            menu.tk_popup(self.lang_pill.winfo_rootx(),
                          self.lang_pill.winfo_rooty() + self.lang_pill.winfo_height())
        finally:
            menu.grab_release()

    def _set_lang(self, k):
        self.lang = k
        self.lang_pill._label.configure(text=LANGS[k]["_native"] + "  \u25be")
        self.retexts()
        self.refresh()

    def _card(self, parent, title, subtitle, state, command):
        # state: "primary" | "normal" | "disabled"
        if state == "disabled":
            bg, fg, sub_fg, border = DIM_CARD, FAINT, FAINT, BORDER
        elif state == "primary":
            bg, fg, sub_fg, border = ACCENT, ACCENT_TEXT, "#5a3d08", ACCENT
        else:
            bg, fg, sub_fg, border = CARD, TEXT, MUTED, BORDER
        f = tk.Frame(parent, bg=bg, highlightbackground=border, highlightthickness=1,
                     width=262, height=86)
        f.pack_propagate(False)
        inner = tk.Frame(f, bg=bg)
        inner.pack(expand=True)
        tk.Label(inner, text=title, bg=bg, fg=fg, font=self.f_card).pack()
        if subtitle:
            tk.Label(inner, text=subtitle, bg=bg, fg=sub_fg, font=(self.FONT, 11)).pack()
        if state != "disabled":
            f.configure(cursor="hand2")
            self._bind_click(f, command)
            hover = ACCENT_HOVER if state == "primary" else CARD_HOVER
            self._hoverize(f, [f, inner] + list(inner.winfo_children()), bg, hover)
        return f

    # ---------- text / i18n ----------
    def t(self, key, **kw):
        d = LANGS[self.lang]
        s = d.get(key) or LANGS["English"].get(key) or key
        return s.format(**kw) if kw else s

    def retexts(self):
        self.root.title(self.t("title"))
        self.lang_lbl.config(text=self.t("lang"))
        self.warn.config(text=self.t("warn"))

    # ---------- open ----------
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

    # ---------- view ----------
    def refresh(self):
        for w in self.body.winfo_children():
            w.destroy()

        if not self.path:
            self._render_empty()
            return

        data = bytearray(self.data)
        regs = list(ecukit.regions(data))
        bad = sum(1 for s, e, c in regs if ecukit.block_sum(data, s, e) != ecukit.GOOD_SUM)
        dtc_type, dtc_n, self.dtc_table = self._dtc_probe(bytes(data))
        adv = self.adv.get()

        self._render_info(data, regs, bad, dtc_n)
        self._render_actions(data, regs, bad, dtc_type, dtc_n, adv)
        self._render_hint()

    def _render_empty(self):
        wrap = tk.Frame(self.body, bg=BG)
        wrap.pack(expand=True)
        card = self._card(wrap, self.t("open"), "", "primary", self.open_file)
        card.configure(width=320, height=120)
        card.pack(pady=(40, 16))
        tk.Label(wrap, text=self.t("no_file"), bg=BG, fg=MUTED, font=self.f_body,
                 wraplength=560, justify="center").pack()

    def _render_info(self, data, regs, bad, dtc_n):
        card = tk.Frame(self.body, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x")
        pad = tk.Frame(card, bg=CARD)
        pad.pack(fill="x", padx=18, pady=14)
        tk.Label(pad, text=os.path.basename(self.path), bg=CARD, fg=TEXT,
                 font=self.f_title, anchor="w").pack(fill="x")
        family = "Bosch EDC16" if regs else ""
        sub = f"{len(data):,} " + self.t("size").lower().replace(":", "") + (f"  \u00b7  {family}" if family else "")
        tk.Label(pad, text=f"{len(data):,} bytes" + (f"  \u00b7  {family}" if family else ""),
                 bg=CARD, fg=MUTED, font=self.f_small, anchor="w").pack(fill="x", pady=(2, 8))
        row = tk.Frame(pad, bg=CARD)
        row.pack(fill="x")
        if regs:
            self._dot(row, GREEN if bad == 0 else ACCENT,
                      self.t("checksum_ok") if bad == 0 else self.t("checksum_bad", n=bad))
        else:
            self._dot(row, FAINT, self.t("checksum_none"))
        if dtc_n:
            self._dot(row, ACCENT, self.t("dtc_found", n=dtc_n), padx=(28, 0))
        elif self.dtc_table:
            self._dot(row, GREEN, self.t("dtc_off"), padx=(28, 0))

    def _dot(self, parent, color, text, padx=(0, 0)):
        cell = tk.Frame(parent, bg=CARD)
        cell.pack(side="left", padx=padx)
        tk.Label(cell, text="\u25cf", bg=CARD, fg=color, font=(self.FONT, 11)).pack(side="left", padx=(0, 6))
        tk.Label(cell, text=text, bg=CARD, fg=TEXT, font=self.f_small).pack(side="left")

    def _render_actions(self, data, regs, bad, dtc_type, dtc_n, adv):
        head = tk.Frame(self.body, bg=BG)
        head.pack(fill="x", pady=(18, 8))
        tk.Label(head, text=self.t("can_do").upper(), bg=BG, fg=MUTED,
                 font=(self.FONT, 12, "bold")).pack(side="left")
        self._adv_toggle(head)

        # Build the standard action set with availability + reason.
        egr_ok = bool(_rule_hits(data, "egr", adv))
        dpf_ok = bool(_rule_hits(data, "dpf", adv))
        immo_ok = bool(_rule_hits(data, "immo", adv))
        fix_ok = bool(regs and bad)
        specs = [
            ("egr", self.t("act_egr"), egr_ok, self.t("not_available")),
            ("dpf", self.t("act_dpf"), dpf_ok, self.t("not_available")),
            ("immo", self.t("act_immo"), immo_ok, self.t("not_available")),
            ("dtc", self.t("act_dtc"), dtc_n > 0,
             self.t("dtc_off") if self.dtc_table else self.t("not_available")),
            ("fixsum", self.t("act_fixsum"), fix_ok,
             self.t("already_ok") if regs else self.t("not_available")),
        ]
        rec = next((op for op, *_ in specs if op in ("egr", "dpf", "immo")
                    and dict((s[0], s[2]) for s in specs)[op]), None)
        if rec is None:
            rec = "dtc" if dtc_n > 0 else ("fixsum" if fix_ok else None)

        grid = tk.Frame(self.body, bg=BG)
        grid.pack(fill="x")
        cols = 3
        for i, (op, label, ok, reason) in enumerate(specs):
            r, c = divmod(i, cols)
            if ok:
                state = "primary" if op == rec else "normal"
                sub = self.t("recommended") if op == rec else ""
                cmd = (lambda o=op, t=dtc_type: self.do(o, t))
            else:
                state, sub, cmd = "disabled", reason, None
            self._card(grid, label, sub, state, cmd).grid(
                row=r, column=c, padx=6, pady=6, sticky="w")

    def _adv_toggle(self, parent):
        box_txt = "\u2611" if self.adv.get() else "\u2610"
        f = tk.Frame(parent, bg=BG, cursor="hand2")
        f.pack(side="right")
        b = tk.Label(f, text=box_txt, bg=BG, fg=ACCENT if self.adv.get() else MUTED,
                     font=(self.FONT, 15))
        b.pack(side="left", padx=(0, 6))
        tk.Label(f, text=self.t("advanced"), bg=BG, fg=MUTED, font=self.f_small).pack(side="left")

        def toggle():
            self.adv.set(not self.adv.get())
            self.refresh()
        self._bind_click(f, toggle)

    def _render_hint(self):
        card = tk.Frame(self.body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x", pady=(16, 0))
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", padx=18, pady=14)
        btn = self._button(row, self.t("open"), self.open_file)
        btn.pack(side="left", padx=(0, 16))
        tk.Label(row, text=self.t("hint"), bg=PANEL, fg=MUTED, font=self.f_small,
                 justify="left", anchor="w", wraplength=640).pack(side="left", fill="x", expand=True)

    def _dtc_probe(self, data):
        for ecu in ("edc16u", "edc16cp", "me7"):
            try:
                *_, entries = ecukit._dtc_detect(data, ecu)
                if any(c for c, _ in entries):
                    return ecu, len(ecukit._dtc_active(data, entries)), True
            except Exception:
                continue
        return None, 0, False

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
