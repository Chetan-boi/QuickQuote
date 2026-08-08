"""Reusable CustomTkinter widgets for QuickQuote."""

import tkinter as tk

import customtkinter as ctk

BLUE_ACCENT = "#1F538D"
BLUE_HOVER = "#143D69"
REQUIRED_RED = "#E53E3E"

# Point size for name lists (catalog listboxes and the dropdown). Overridable
# from config.json via "ui_font_size".
LIST_FONT_SIZE = 13


def list_font(size=None):
    return ("Helvetica", size or LIST_FONT_SIZE)


def list_row_height(size=None):
    """Pixel height of one Listbox row at the given point size."""
    return (size or LIST_FONT_SIZE) + 9


def field_label(parent, text, required=False, size=12, weight="bold", text_color=None):
    """A field label, with a red asterisk appended when the field is mandatory.

    Returns a transparent frame that can be gridded like any other widget.
    """
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    label_kwargs = {"font": ctk.CTkFont(size=size, weight=weight)}
    if text_color:
        label_kwargs["text_color"] = text_color
    ctk.CTkLabel(frame, text=text, **label_kwargs).pack(side="left")
    if required:
        ctk.CTkLabel(
            frame,
            text=" *",
            font=ctk.CTkFont(size=size, weight="bold"),
            text_color=REQUIRED_RED,
        ).pack(side="left")
    return frame


class FormBuilder:
    """Builds a stacked label/field form inside `parent` and owns its widgets.

    Labels for keys listed in `required` get a red asterisk. Fields are stored by
    key so callers read and write them by name rather than juggling attributes.
    """

    def __init__(self, parent, required=()):
        self.parent = parent
        self.required = set(required)
        self.widgets = {}
        self._default_borders = {}
        self._row = 0

    def add_field(self, key, text, widget_factory=None, placeholder="", with_button=None):
        field_label(self.parent, text, required=key in self.required).grid(
            row=self._row, column=0, padx=12, pady=(8, 0), sticky="w"
        )
        self._row += 1

        holder = ctk.CTkFrame(self.parent, fg_color="transparent")
        holder.grid(row=self._row, column=0, padx=12, pady=(0, 0), sticky="ew")
        holder.grid_columnconfigure(0, weight=1)
        self._row += 1

        widget = (widget_factory(holder) if widget_factory
                  else ctk.CTkEntry(holder, placeholder_text=placeholder))
        widget.grid(row=0, column=0, sticky="ew")

        if with_button:
            label, command = with_button
            ctk.CTkButton(holder, text=label, width=80, fg_color=BLUE_ACCENT,
                          hover_color=BLUE_HOVER, command=command).grid(row=0, column=1, padx=(6, 0))

        self.widgets[key] = widget
        try:
            self._default_borders[key] = widget.cget("border_color")
        except (ValueError, AttributeError):
            pass
        return widget

    def add_status(self):
        """A muted one-line status label under the field just added."""
        label = ctk.CTkLabel(self.parent, text="", font=ctk.CTkFont(size=11),
                             text_color="grey", anchor="w", justify="left")
        label.grid(row=self._row, column=0, padx=14, pady=(2, 0), sticky="ew")
        self._row += 1
        return label

    # --- values -------------------------------------------------------------
    def get(self, key):
        return self.widgets[key].get().strip()

    def set(self, key, value):
        widget = self.widgets[key]
        if isinstance(widget, ctk.CTkComboBox):
            widget.set(value or "")
        else:
            widget.delete(0, tk.END)
            if value:
                widget.insert(0, value)

    def values(self):
        return {key: self.get(key) for key in self.widgets}

    def fill(self, data):
        for key in self.widgets:
            self.set(key, data.get(key, ""))

    def clear(self):
        for key in self.widgets:
            self.set(key, "")
        self.reset_highlights()

    def keys(self):
        return self.widgets.keys()

    def __contains__(self, key):
        return key in self.widgets

    # --- validation feedback ------------------------------------------------
    def reset_highlights(self):
        for key, border in self._default_borders.items():
            try:
                self.widgets[key].configure(border_color=border)
            except (ValueError, AttributeError):
                pass

    def flag(self, keys):
        for key in keys:
            try:
                self.widgets[key].configure(border_color=REQUIRED_RED)
            except (ValueError, AttributeError, KeyError):
                pass

    def missing_required(self, data):
        """Required keys that are empty in `data`, in form order."""
        return [key for key in self.widgets if key in self.required and not data.get(key)]


class SearchableDropdown(ctk.CTkFrame):
    """A dropdown you can type into to filter the options.

    Drop-in replacement for the parts of CTkOptionMenu that QuickQuote uses:
    ``configure(values=...)``, ``set(value)``, ``get()`` and a ``command``
    callback fired when the user picks an entry.

    The popup is a Listbox placed over the containing window (rather than a
    Toplevel), which keeps it glued to the widget when the window moves and
    avoids stray taskbar entries.
    """

    def __init__(self, master, values=None, command=None,
                 placeholder="Type to search...", max_visible=10, font_size=None,
                 **kwargs):
        kwargs.setdefault("fg_color", "transparent")
        super().__init__(master, **kwargs)
        # Resolved here, not as a default argument, so a config override applied
        # after import still takes effect.
        font_size = font_size or LIST_FONT_SIZE

        self._values = list(values or [])
        self._command = command
        self._selected = ""
        self._max_visible = max_visible
        self._font_size = font_size
        self._popup = None
        self._listbox = None
        self._close_job = None

        self.grid_columnconfigure(0, weight=1)

        self.entry = ctk.CTkEntry(self, placeholder_text=placeholder,
                                  font=ctk.CTkFont(size=font_size))
        self.entry.grid(row=0, column=0, sticky="ew")

        self.button = ctk.CTkButton(
            self, text="▼", width=30, command=self._toggle_popup,
            fg_color=BLUE_ACCENT, hover_color=BLUE_HOVER,
        )
        self.button.grid(row=0, column=1, padx=(4, 0))

        self.entry.bind("<KeyRelease>", self._on_key_release)
        self.entry.bind("<Button-1>", self._on_entry_click)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<Down>", self._on_arrow_down)
        self.entry.bind("<Up>", self._on_arrow_up)
        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<Escape>", self._on_escape)

    # --- public API (mirrors CTkOptionMenu) ---------------------------------
    def configure(self, **kwargs):
        if "values" in kwargs:
            self._values = list(kwargs.pop("values") or [])
            if self._selected and self._selected not in self._values:
                self._selected = ""
                self._set_entry_text("")
            if self._popup:
                self._refresh_list(self.entry.get())
        if "command" in kwargs:
            self._command = kwargs.pop("command")
        if "state" in kwargs:
            state = kwargs.pop("state")
            self.entry.configure(state=state)
            self.button.configure(state=state)
        if kwargs:
            super().configure(**kwargs)

    def cget(self, attribute):
        if attribute == "values":
            return list(self._values)
        return super().cget(attribute)

    def set(self, value):
        """Select a value without firing the command callback."""
        self._selected = value or ""
        self._set_entry_text(self._selected)
        self._close_popup()

    def get(self):
        return self._selected

    # --- internals ----------------------------------------------------------
    def _set_entry_text(self, text):
        self.entry.delete(0, tk.END)
        if text:
            self.entry.insert(0, text)

    def _matches(self, query):
        query = (query or "").strip().lower()
        if not query:
            return list(self._values)
        return [value for value in self._values if query in value.lower()]

    def _on_entry_click(self, _event):
        # Preselect the current value so typing replaces it instead of being
        # appended to the name that is already showing.
        self._open_popup()
        self.after(1, lambda: self.entry.select_range(0, tk.END))

    def _on_key_release(self, event):
        if event.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        self._open_popup()
        self._refresh_list(self.entry.get())

    def _toggle_popup(self):
        if self._popup:
            self._close_popup()
        else:
            self.entry.focus_set()
            self._open_popup()
            self._refresh_list("")

    def _open_popup(self):
        if self._close_job is not None:
            self.after_cancel(self._close_job)
            self._close_job = None
        if self._popup:
            return

        window = self.winfo_toplevel()
        self._popup = tk.Frame(window, bg=BLUE_ACCENT, bd=0, highlightthickness=1,
                               highlightbackground=BLUE_ACCENT)
        self._listbox = tk.Listbox(
            self._popup,
            bg="#2d2d2d", fg="white", selectbackground=BLUE_ACCENT,
            selectforeground="white", borderwidth=0, highlightthickness=0,
            activestyle="none", font=list_font(self._font_size), exportselection=False,
        )
        scrollbar = tk.Scrollbar(self._popup, command=self._listbox.yview,
                                 width=12, troughcolor="#2d2d2d")
        self._listbox.configure(yscrollcommand=scrollbar.set)
        self._listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # ButtonRelease rather than <<ListboxSelect>>, so moving the highlight
        # with the arrow keys doesn't count as picking an entry.
        self._listbox.bind("<ButtonRelease-1>", self._on_list_click)
        self._listbox.bind("<Return>", self._on_return)
        self._listbox.bind("<Escape>", self._on_escape)
        self._refresh_list(self.entry.get())
        self._place_popup()

    def _place_popup(self):
        if not self._popup:
            return
        window = self.winfo_toplevel()
        self.entry.update_idletasks()
        x = self.entry.winfo_rootx() - window.winfo_rootx()
        y = self.entry.winfo_rooty() - window.winfo_rooty() + self.entry.winfo_height() + 2
        rows = max(1, min(self._max_visible, self._listbox.size()))
        height = rows * list_row_height(self._font_size) + 6
        # Flip above the entry when there isn't room below it.
        if y + height > window.winfo_height() and self.entry.winfo_rooty() - window.winfo_rooty() > height:
            y = self.entry.winfo_rooty() - window.winfo_rooty() - height - 2
        self._popup.place(x=x, y=y, width=self.entry.winfo_width(), height=height)
        self._popup.lift()

    def _refresh_list(self, query):
        if not self._listbox:
            return
        self._listbox.delete(0, tk.END)
        matches = self._matches(query)
        if matches:
            for value in matches:
                self._listbox.insert(tk.END, value)
        else:
            self._listbox.insert(tk.END, "No matches")
        self._place_popup()

    def _close_popup(self):
        if self._close_job is not None:
            self.after_cancel(self._close_job)
            self._close_job = None
        if self._popup:
            self._popup.destroy()
            self._popup = None
            self._listbox = None

    def _on_focus_out(self, _event):
        # Delay so a click landing on the listbox is processed before we close.
        if self._close_job is not None:
            self.after_cancel(self._close_job)
        self._close_job = self.after(180, self._restore_and_close)

    def _pointer_over_popup(self):
        if not self._popup:
            return False
        try:
            widget = self._popup.winfo_containing(*self._popup.winfo_pointerxy())
        except (tk.TclError, KeyError):
            return False
        while widget is not None:
            if widget is self._popup:
                return True
            widget = getattr(widget, "master", None)
        return False

    def _restore_and_close(self):
        self._close_job = None
        # Keep the popup up while the user is on it (clicking, dragging the bar).
        if self._pointer_over_popup():
            self._close_job = self.after(180, self._restore_and_close)
            return
        self._close_popup()
        # Typing that never resolved to a pick shouldn't leave a phantom value.
        if self.entry.get() != self._selected:
            self._set_entry_text(self._selected)

    def _current_matches(self):
        return self._matches(self.entry.get())

    def _on_arrow_down(self, _event):
        self._open_popup()
        if not self._listbox or not self._current_matches():
            return "break"
        selection = self._listbox.curselection()
        index = min(selection[0] + 1, self._listbox.size() - 1) if selection else 0
        self._listbox.selection_clear(0, tk.END)
        self._listbox.selection_set(index)
        self._listbox.see(index)
        return "break"

    def _on_arrow_up(self, _event):
        if not self._listbox:
            return "break"
        selection = self._listbox.curselection()
        index = max(selection[0] - 1, 0) if selection else 0
        self._listbox.selection_clear(0, tk.END)
        self._listbox.selection_set(index)
        self._listbox.see(index)
        return "break"

    def _on_return(self, _event):
        matches = self._current_matches()
        if not matches:
            return "break"
        selection = self._listbox.curselection() if self._listbox else ()
        index = selection[0] if selection else 0
        self._choose(matches[index])
        return "break"

    def _on_escape(self, _event):
        self._close_popup()
        self._set_entry_text(self._selected)
        return "break"

    def _on_list_click(self, _event):
        if not self._listbox:
            return
        selection = self._listbox.curselection()
        matches = self._current_matches()
        if not selection or not matches:
            return
        index = selection[0]
        if index < len(matches):
            self._choose(matches[index])

    def _choose(self, value):
        self._selected = value
        self._set_entry_text(value)
        self._close_popup()
        if self._command:
            self._command(value)
