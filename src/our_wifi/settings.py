"""Native settings window, isolated from the tray event loop in its own process."""

from __future__ import annotations

import sys
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from PIL import ImageTk

from our_wifi.branding import APP_NAME, make_icon_image
from our_wifi.backend import get_backend

from our_wifi.config import (
    Config, ConfigError, Hotspot, MIN_POLL_INTERVAL_SEC, config_path,
    ensure_config_file, export_hotspots, import_hotspots, parse_config,
    resolve_export_passwords, save_config, serialize_config,
)


class HotspotEditor(tk.Toplevel):
    """Edit one hotspot without writing to disk or connecting to a network."""

    def __init__(self, parent: SettingsWindow, hotspot: Hotspot | None = None) -> None:
        super().__init__(parent)
        self.title("編輯熱點" if hotspot else "新增熱點")
        self.transient(parent)
        self.resizable(False, False)
        self.result: Hotspot | None = None
        body = ttk.Frame(self, padding=24)
        body.grid(sticky="nsew")
        self.name = tk.StringVar(value=hotspot.name if hotspot else "")
        self.ssid = tk.StringVar(value=hotspot.ssid if hotspot else "")
        self.password = tk.StringVar(value=hotspot.password or "" if hotspot else "")
        self.mine = tk.BooleanVar(value=hotspot.mine if hotspot else False)
        for index, (label, variable) in enumerate([
            ("顯示名稱", self.name), ("熱點名稱（SSID）", self.ssid),
            ("密碼（選填）", self.password),
        ]):
            ttk.Label(body, text=label).grid(row=index * 2, column=0, sticky="w", pady=(8, 4))
            entry = ttk.Entry(body, textvariable=variable, width=44, show="•" if index == 2 else "")
            entry.grid(row=index * 2 + 1, column=0, sticky="ew")
            if index == 0:
                entry.focus_set()
            if index == 2:
                password_entry = entry
        ttk.Checkbutton(
            body, text="顯示密碼", command=lambda: password_entry.configure(
                show="" if password_entry.cget("show") else "•"
            ),
        ).grid(row=6, column=0, sticky="w", pady=(6, 0))
        ttk.Label(
            body, text="密碼留白會沿用 Windows 已儲存的 WiFi 設定。\n填寫的密碼會保存在這台電腦的設定檔。",
            foreground="#555555",
        ).grid(row=7, column=0, sticky="w", pady=(8, 12))
        ttk.Checkbutton(body, text="這是我的熱點", variable=self.mine).grid(row=8, column=0, sticky="w")
        actions = ttk.Frame(body)
        actions.grid(row=9, column=0, sticky="e", pady=(20, 0))
        ttk.Button(actions, text="取消", command=self.destroy).pack(side="left", padx=8)
        ttk.Button(actions, text="確定", command=self._accept).pack(side="left")
        self.bind("<Escape>", lambda event: self.destroy())
        self.bind("<Return>", lambda event: self._accept())
        self.grab_set()

    def _accept(self) -> None:
        hotspot = Hotspot(
            self.name.get().strip() or self.ssid.get(), self.ssid.get(),
            self.password.get() or None, self.mine.get(),
        )
        try:
            parse_config(serialize_config(Config([hotspot])))
        except ConfigError as error:
            messagebox.showerror("請檢查熱點資料", str(error), parent=self)
            return
        self.result = hotspot
        self.destroy()


class SettingsWindow(tk.Tk):
    """Manage the ordered hotspot list and save explicitly on user request."""

    def __init__(self, path: Path) -> None:
        super().__init__()
        self.title(f"{APP_NAME} 設定")
        self._brand_icon = ImageTk.PhotoImage(make_icon_image())
        self.iconphoto(True, self._brand_icon)
        self.geometry("840x560")
        self.minsize(740, 520)
        self.path = path
        self.saved = False
        ensure_config_file(path)
        self.original_text = path.read_text(encoding="utf-8")
        self.original = parse_config(self.original_text)
        self.hotspots = list(self.original.hotspots)
        self.interval = tk.StringVar(value=str(self.original.poll_interval_sec))
        self.include_passwords = tk.BooleanVar(value=True)
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Treeview", rowheight=32)
        body = ttk.Frame(self, padding=24)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(3, weight=1)
        ttk.Label(body, text="你的熱點與同事的熱點", font=("Microsoft JhengHei UI", 17, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(body, text="指定自己的熱點後，本地模式會提醒你切回。連線一律由你點選。",
                  wraplength=720).grid(row=1, column=0, sticky="w", pady=(8, 16))
        toolbar = ttk.Frame(body)
        toolbar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        for text, action in [
            ("新增熱點", self._add), ("編輯", self._edit), ("刪除", self._delete),
            ("設為我的熱點", self._mark_mine), ("上移", lambda: self._move(-1)),
            ("下移", lambda: self._move(1)),
        ]:
            ttk.Button(toolbar, text=text, command=action).pack(side="left", padx=(0, 6))
        table = ttk.Frame(body)
        table.grid(row=3, column=0, sticky="nsew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("mine", "name", "ssid", "password"), show="headings", selectmode="browse")
        for key, title, width in [
            ("mine", "我的", 55), ("name", "顯示名稱", 180),
            ("ssid", "熱點名稱（SSID）", 230), ("password", "密碼", 160),
        ]:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=45, stretch=key in ("name", "ssid"))
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind("<Double-1>", lambda event: self._edit())
        self.hint = ttk.Label(body, foreground="#555555")
        self.hint.grid(row=4, column=0, sticky="w", pady=(8, 14))
        options = ttk.Frame(body)
        options.grid(row=5, column=0, sticky="ew")
        ttk.Label(options, text="掃描間隔（秒）").pack(side="left")
        ttk.Spinbox(options, from_=MIN_POLL_INTERVAL_SEC, to=3600, textvariable=self.interval, width=7).pack(side="left", padx=8)
        ttk.Button(options, text="匯出共用清單…", command=self._export).pack(side="right")
        ttk.Checkbutton(options, text="包含密碼", variable=self.include_passwords).pack(side="right", padx=8)
        ttk.Button(options, text="匯入共用清單…", command=self._import).pack(side="right", padx=8)
        ttk.Separator(body).grid(row=6, column=0, sticky="ew", pady=18)
        footer = ttk.Frame(body)
        footer.grid(row=7, column=0, sticky="ew")
        ttk.Label(footer, text="包含密碼的匯出檔請妥善保管。", foreground="#555555").pack(side="left")
        ttk.Button(footer, text="儲存並套用", command=self._save).pack(side="right")
        ttk.Button(footer, text="取消", command=self._close).pack(side="right", padx=8)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh()

    def _selected(self) -> int | None:
        selection = self.tree.selection()
        return int(selection[0]) if selection else None

    def _refresh(self, selected: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for index, hotspot in enumerate(self.hotspots):
            self.tree.insert("", "end", iid=str(index), values=(
                "✓" if hotspot.mine else "", hotspot.name, hotspot.ssid,
                "已填寫" if hotspot.password else "沿用 Windows 設定",
            ))
        if selected is not None and 0 <= selected < len(self.hotspots):
            self.tree.selection_set(str(selected))
            self.tree.see(str(selected))
        mine = next((h.name for h in self.hotspots if h.mine), None)
        self.hint.configure(text=f"我的熱點：{mine}" if mine else "請新增熱點，再選取並按「設為我的熱點」。")

    def _update_hotspot(self, hotspot: Hotspot, index: int | None = None) -> None:
        if any(h.ssid == hotspot.ssid for i, h in enumerate(self.hotspots) if i != index):
            raise ConfigError("這個 SSID 已在清單內，請編輯既有項目")
        if hotspot.mine:
            self.hotspots = [replace(h, mine=False) for h in self.hotspots]
        if index is None:
            self.hotspots.append(hotspot)
            index = len(self.hotspots) - 1
        else:
            self.hotspots[index] = hotspot
        self._refresh(index)

    def _open_editor(self, index: int | None = None) -> None:
        editor = HotspotEditor(self, self.hotspots[index] if index is not None else None)
        self.wait_window(editor)
        if editor.result is not None:
            try:
                self._update_hotspot(editor.result, index)
            except ConfigError as error:
                messagebox.showerror("無法加入熱點", str(error), parent=self)

    def _add(self) -> None:
        self._open_editor()

    def _edit(self) -> None:
        if (index := self._selected()) is not None:
            self._open_editor(index)

    def _delete(self) -> None:
        if (index := self._selected()) is not None:
            if messagebox.askyesno("刪除熱點", f"從清單移除「{self.hotspots[index].name}」？", parent=self):
                self.hotspots.pop(index)
                self._refresh(min(index, len(self.hotspots) - 1))

    def _mark_mine(self) -> None:
        if (index := self._selected()) is not None:
            self.hotspots = [replace(h, mine=i == index) for i, h in enumerate(self.hotspots)]
            self._refresh(index)

    def _move(self, offset: int) -> None:
        index = self._selected()
        if index is not None and 0 <= index + offset < len(self.hotspots):
            target = index + offset
            self.hotspots[index], self.hotspots[target] = self.hotspots[target], self.hotspots[index]
            self._refresh(target)

    def _config(self) -> Config:
        try:
            interval = int(self.interval.get())
        except ValueError as error:
            raise ConfigError("掃描間隔必須是整數") from error
        config = Config(list(self.hotspots), interval)
        return parse_config(serialize_config(config))

    def _import(self) -> None:
        filename = filedialog.askopenfilename(parent=self, title="匯入共用熱點清單", filetypes=[("JSON 清單", "*.json")])
        if not filename:
            return
        try:
            config = import_hotspots(Path(filename).read_text(encoding="utf-8-sig"), self._config())
        except (OSError, ValueError) as error:
            messagebox.showerror("匯入失敗", str(error), parent=self)
            return
        if messagebox.askyesno("取代熱點清單", f"匯入 {len(config.hotspots)} 個熱點並取代目前清單？\n儲存並套用後才會生效。", parent=self):
            self.hotspots = list(config.hotspots)
            self._refresh()

    def _export(self) -> None:
        include_passwords = self.include_passwords.get()
        title = "匯出熱點清單（含密碼）" if include_passwords else "匯出熱點名稱清單"
        filename = filedialog.asksaveasfilename(parent=self, title=title, defaultextension=".json", initialfile="wifi-hotspots.json", filetypes=[("JSON 清單", "*.json")])
        if not filename:
            return
        backend = None
        try:
            config = self._config()
            if include_passwords and any(not hotspot.password for hotspot in config.hotspots):
                try:
                    backend = get_backend()
                except OSError:
                    raise ConfigError("無法讀取 Windows 已儲存密碼，請先在熱點設定填入密碼。") from None
                config = resolve_export_passwords(config, backend.get_saved_password)
            text = export_hotspots(config, include_passwords=include_passwords)
            Path(filename).write_text(text, encoding="utf-8")
        except (OSError, ValueError) as error:
            messagebox.showerror("匯出失敗", str(error), parent=self)
        finally:
            if backend is not None:
                backend.close()

    def _save(self) -> None:
        try:
            config = self._config()
            if self.path.read_text(encoding="utf-8") != self.original_text:
                raise ConfigError("設定已在其他地方變更，請重新開啟設定視窗後再編輯")
            save_config(self.path, config)
        except (OSError, ValueError) as error:
            messagebox.showerror("設定未儲存", str(error), parent=self)
            return
        self.saved = True
        self.destroy()

    def _close(self) -> None:
        changed = self.hotspots != self.original.hotspots or self.interval.get() != str(self.original.poll_interval_sec)
        if not changed or messagebox.askyesno("放棄變更", "尚未儲存，要放棄這次變更嗎？", parent=self):
            self.destroy()


def main() -> int:
    """Return zero only after saving, so the tray can reload the configuration."""
    try:
        window = SettingsWindow(config_path())
    except (OSError, ValueError) as error:
        messagebox.showerror("無法開啟設定", str(error))
        return 1
    window.mainloop()
    return 0 if window.saved else 1


if __name__ == "__main__":
    sys.exit(main())
