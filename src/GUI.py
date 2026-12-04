import os
import queue
import sys
import threading
from datetime import datetime
import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk

# Ensure src directory is in path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import database
import pdf_generator
import pincode_lookup
import widgets
from widgets import FormBuilder, SearchableDropdown, list_font

# Blue Theme Palette Colors
BLUE_ACCENT = "#1F538D"
BLUE_HOVER = "#143D69"
ERROR_RED = "#E53E3E"
MUTED_GREY = "grey"

class PincodeAutoFill:
    """Wires a form's Pincode field to its State / District / City / Locality fields.

    Whichever of those keys the form actually has get filled; the client form has
    the full set plus Place of Supply, the branch form only needs the address
    parts. The lookup runs on a worker thread and results are handed back to the
    Tk thread through a queue, because tkinter is not thread-safe.
    """

    def __init__(self, window, form, status_label, on_applied=None):
        self.window = window
        self.form = form
        self.status = status_label
        self.on_applied = on_applied
        self._job = None
        self._request = 0
        self._results = queue.Queue()

    def on_changed(self, _event=None):
        pincode = self.form.get("pincode")
        if self._job:
            self.window.after_cancel(self._job)
            self._job = None
        if not pincode_lookup.is_valid_pincode(pincode):
            self.status.configure(
                text="Enter a 6-digit pincode." if pincode else "", text_color=MUTED_GREY
            )
            return
        # Debounce so a fast typist triggers one lookup, not six.
        self._job = self.window.after(400, self.trigger)

    def trigger(self):
        self._job = None
        pincode = self.form.get("pincode")
        if not pincode_lookup.is_valid_pincode(pincode):
            self.status.configure(text="Enter a 6-digit pincode.", text_color=ERROR_RED)
            return

        self._request += 1
        request_id = self._request
        self.status.configure(text=f"Looking up {pincode}...", text_color=MUTED_GREY)

        def worker():
            try:
                result = pincode_lookup.lookup_pincode(pincode)
            except Exception:  # a lookup failure must not kill the worker silently
                result = None
            self._results.put((request_id, pincode, result))

        threading.Thread(target=worker, daemon=True).start()
        self._poll()

    def _poll(self):
        try:
            request_id, pincode, result = self._results.get_nowait()
        except queue.Empty:
            if self.window.winfo_exists():
                self.window.after(120, self._poll)
            return
        if self.window.winfo_exists():
            self.apply(request_id, pincode, result)

    def apply(self, request_id, pincode, result):
        # A newer lookup already started, or the field moved on - drop this one.
        if request_id != self._request or self.form.get("pincode") != pincode:
            return

        if not result:
            self.status.configure(
                text=f"Could not resolve {pincode}. Enter State / District manually.",
                text_color=ERROR_RED,
            )
            return

        self._set_if_present("state", result["state"])
        self._set_if_present("place_of_supply", result["place_of_supply"])

        if result["source"] == "offline":
            self.status.configure(
                text="Offline: State estimated from the PIN prefix - please verify, "
                     "and fill District / City manually.",
                text_color="#D69E2E",
            )
        else:
            self._set_if_present("district", result["district"])
            self._set_if_present("city", result["city"])
            localities = result["localities"]
            if "locality" in self.form:
                self.form.widgets["locality"].configure(values=localities)
                if self.form.get("locality") not in localities:
                    self.form.set("locality", result["locality"])
            source = "India Post" if result["source"] == "api" else "cache"
            self.status.configure(
                text=f"Auto-filled from {source}: {result['state']} / {result['district']}"
                     + (f" ({len(localities)} areas)" if localities else ""),
                text_color="#38A169",
            )

        if self.on_applied:
            self.on_applied()

    def _set_if_present(self, key, value):
        if key in self.form:
            self.form.set(key, value)


class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.title("QuickQuote Settings & Masters Catalog")
        self.geometry("800x600")
        self.minsize(700, 500)
        self.transient(parent)
        self.grab_set()
        
        # Grid layout
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        
        # Tabview for all configurations (Blue Accent)
        self.tabs = ctk.CTkTabview(self, segmented_button_selected_color=BLUE_ACCENT, segmented_button_selected_hover_color=BLUE_HOVER)
        self.tabs.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")
        
        self.tabs.add("Clients")
        self.tabs.add("Products")
        self.tabs.add("Branches")
        self.tabs.add("Bank Details")

        self.setup_clients_tab()
        self.setup_products_tab()
        self.setup_branches_tab()
        self.setup_bank_details_tab()

        # Initial loads
        self.load_clients()
        self.load_products()
        self.load_branches()
        self.load_company_identity()
        self.load_bank_details()

    # --- CLIENTS TAB ---
    # Fields that cannot be submitted empty. Their labels carry a red asterisk.
    CLIENT_REQUIRED_FIELDS = [
        ("name", "Company Name"),
        ("address_line1", "Address Line 1"),
        ("pincode", "Pincode"),
        ("city", "City / Town"),
        ("district", "District"),
        ("state", "State"),
        ("place_of_supply", "Place of Supply"),
        ("contact_person", "Contact Person"),
        ("contact_number", "Phone / Contact Number"),
    ]

    def setup_clients_tab(self):
        tab = self.tabs.tab("Clients")
        tab.grid_columnconfigure(0, weight=4) # Left: List
        tab.grid_columnconfigure(1, weight=6) # Right: Inputs
        tab.grid_rowconfigure(0, weight=1)

        # Left side: Listbox of clients
        list_frame = ctk.CTkFrame(tab)
        list_frame.grid(row=0, column=0, padx=5, pady=5, sticky="nsew")
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)

        self.client_listbox = tk.Listbox(
            list_frame, bg="#2d2d2d", fg="white",
            selectbackground=BLUE_ACCENT, borderwidth=0, highlightthickness=0, font=list_font()
        )
        self.client_listbox.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        self.client_listbox.bind("<<ListboxSelect>>", self.on_client_list_select)

        btn_del = ctk.CTkButton(list_frame, text="Delete Client", fg_color="#C53030", hover_color="#9B2C2C", command=self.delete_client)
        btn_del.grid(row=1, column=0, padx=10, pady=10, sticky="ew")

        # Right side: Add/Edit inputs
        form_frame = ctk.CTkFrame(tab)
        form_frame.grid(row=0, column=1, padx=5, pady=5, sticky="nsew")
        form_frame.grid_columnconfigure(0, weight=1)
        form_frame.grid_rowconfigure(1, weight=1)

        self.lbl_client_action = ctk.CTkLabel(form_frame, text="Add / Edit Client Company", font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_client_action.grid(row=0, column=0, padx=10, pady=(10, 0), sticky="w")

        form = ctk.CTkScrollableFrame(form_frame, fg_color="transparent")
        form.grid(row=1, column=0, padx=0, pady=5, sticky="nsew")
        form.grid_columnconfigure(0, weight=1)

        self.client_form = FormBuilder(form, required=[key for key, _ in self.CLIENT_REQUIRED_FIELDS])
        builder = self.client_form

        builder.add_field("name", "Company Name", placeholder="Registered name of the client")

        builder.add_field("gstin", "GSTIN", placeholder="15-character GSTIN (leave blank if unregistered)")
        self.lbl_gstin_status = builder.add_status()
        builder.widgets["gstin"].bind("<KeyRelease>", self.on_gstin_changed)

        builder.add_field("address_line1", "Address Line 1", placeholder="Building / plot / street")
        builder.add_field("address_line2", "Address Line 2", placeholder="Landmark, industrial estate, etc. (optional)")

        # Pincode drives the State / District / Locality / Place of Supply fields.
        builder.add_field("pincode", "Pincode", with_button=("Look Up", self.trigger_pincode_lookup),
                          placeholder="6-digit PIN")
        self.lbl_pincode_status = builder.add_status()
        builder.widgets["pincode"].bind("<KeyRelease>", self.on_pincode_changed)

        # Editable combobox: the best-ranked area is pre-selected, and every other
        # area the pincode covers is one click away.
        builder.add_field(
            "locality", "Locality / Area (auto-filled)",
            widget_factory=lambda holder: ctk.CTkComboBox(
                holder, values=[], button_color=BLUE_ACCENT, button_hover_color=BLUE_HOVER
            ),
        )

        builder.add_field("city", "City / Town")
        builder.add_field("district", "District (auto-filled)")
        builder.add_field("state", "State (auto-filled)")

        builder.add_field("place_of_supply", "Place of Supply (auto-filled)")
        self.lbl_supply_type = builder.add_status()
        builder.widgets["place_of_supply"].bind("<KeyRelease>", lambda _e: self.refresh_supply_type())

        builder.add_field("contact_person", "Contact Person")
        builder.add_field("contact_number", "Phone / Contact Number")

        self.client_autofill = PincodeAutoFill(
            self, builder, self.lbl_pincode_status,
            on_applied=lambda: (self.refresh_supply_type(), self.on_gstin_changed()),
        )

        # Button bar for Edit/Add
        btn_bar = ctk.CTkFrame(form_frame, fg_color="transparent")
        btn_bar.grid(row=2, column=0, padx=10, pady=10, sticky="ew")
        btn_bar.grid_columnconfigure(0, weight=1)
        btn_bar.grid_columnconfigure(1, weight=1)
        btn_bar.grid_columnconfigure(2, weight=1)

        self.btn_save_client = ctk.CTkButton(btn_bar, text="Save As New", fg_color=BLUE_ACCENT, hover_color=BLUE_HOVER, command=self.save_client)
        self.btn_save_client.grid(row=0, column=0, padx=5, pady=5, sticky="ew")

        self.btn_update_client = ctk.CTkButton(btn_bar, text="Update Selected", fg_color="#3182CE", hover_color="#2B6CB0", command=self.update_client)
        self.btn_update_client.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        self.btn_clear_client = ctk.CTkButton(btn_bar, text="Clear Form", fg_color="transparent", border_width=1,
                                              text_color=("gray10", "gray90"), command=self.clear_client_form)
        self.btn_clear_client.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(
            form_frame,
            text="Fields marked * are mandatory.",
            font=ctk.CTkFont(size=11),
            text_color=MUTED_GREY,
        ).grid(row=3, column=0, padx=15, pady=(0, 10), sticky="w")

    # --- Client form construction helpers ---
    # Thin delegates so the client form reads the same as before the shared
    # FormBuilder was introduced.
    def _get_client_field(self, key):
        return self.client_form.get(key)

    def _set_client_field(self, key, value):
        self.client_form.set(key, value)

    def _reset_field_highlights(self):
        self.client_form.reset_highlights()

    def clear_client_form(self):
        self.client_form.clear()
        self.client_form.widgets["locality"].configure(values=[])
        self.client_listbox.selection_clear(0, tk.END)
        self.lbl_pincode_status.configure(text="")
        self.lbl_gstin_status.configure(text="")
        self.lbl_supply_type.configure(text="")

    # --- Pincode driven auto-fill ---
    def on_pincode_changed(self, _event=None):
        self.client_autofill.on_changed()

    def trigger_pincode_lookup(self):
        self.client_autofill.trigger()

    def on_gstin_changed(self, _event=None):
        gstin = self._get_client_field("gstin").upper()
        if not gstin:
            self.lbl_gstin_status.configure(text="")
            return
        if len(gstin) < 15:
            self.lbl_gstin_status.configure(text=f"{len(gstin)}/15 characters.", text_color=MUTED_GREY)
            return
        if not pincode_lookup.is_valid_gstin(gstin):
            self.lbl_gstin_status.configure(text="Invalid GSTIN (format or check digit).", text_color=ERROR_RED)
            return
        gstin_state = pincode_lookup.state_from_gstin(gstin)
        pin_state = self._get_client_field("state")
        if pin_state and pincode_lookup.gst_state_code(pin_state) != pincode_lookup.state_code_from_gstin(gstin):
            self.lbl_gstin_status.configure(
                text=f"Valid GSTIN, but it is registered in {gstin_state} while the pincode "
                     f"resolves to {pin_state}. Check which state applies.",
                text_color="#D69E2E",
            )
        else:
            self.lbl_gstin_status.configure(text=f"Valid GSTIN - {gstin_state}.", text_color="#38A169")

    def refresh_supply_type(self):
        buyer_code = pincode_lookup.state_code_from_place_of_supply(self._get_client_field("place_of_supply"))
        # Judged against whichever branch is currently set to issue quotations.
        seller_code = self.parent.selected_branch_state_code()
        kind = pincode_lookup.supply_type(buyer_code, seller_code)
        if not kind:
            self.lbl_supply_type.configure(text="", text_color=MUTED_GREY)
            return
        seller_state = pincode_lookup.state_name_for_code(seller_code)
        if kind == "Intrastate":
            self.lbl_supply_type.configure(
                text=f"Intrastate supply (same state as {seller_state}) - CGST + SGST apply.",
                text_color="#38A169",
            )
        else:
            self.lbl_supply_type.configure(
                text=f"Interstate supply (supplier is in {seller_state}) - IGST applies.",
                text_color="#63B3ED",
            )

    # --- Client CRUD ---
    def load_clients(self):
        self.client_listbox.delete(0, tk.END)
        self.clients = database.get_all_companies()
        for c in self.clients:
            self.client_listbox.insert(tk.END, f"{c['id']} - {c['name']}")

    def on_client_list_select(self, event):
        selection = self.client_listbox.curselection()
        if not selection:
            return
        idx = selection[0]
        c = self.clients[idx]

        self.client_form.reset_highlights()
        self.client_form.fill(c)

        localities = []
        if c.get("pincode"):
            cached = database.get_cached_pincode(c["pincode"])
            if cached:
                localities = cached.get("localities", [])
        self.client_form.widgets["locality"].configure(values=localities)
        self._set_client_field("locality", c.get("locality", ""))

        self.lbl_pincode_status.configure(text="")
        self.on_gstin_changed()
        self.refresh_supply_type()

    def collect_client_form(self):
        """Read the form, or return None after reporting what is missing/invalid."""
        self.client_form.reset_highlights()
        data = self.client_form.values()
        data["gstin"] = data["gstin"].upper()
        data["state"] = pincode_lookup.canonical_state_name(data["state"])
        data["state_code"] = pincode_lookup.gst_state_code(data["state"])

        missing = [(key, label) for key, label in self.CLIENT_REQUIRED_FIELDS if not data.get(key)]
        problems = [f"- {label}" for _, label in missing]

        if data["pincode"] and not pincode_lookup.is_valid_pincode(data["pincode"]):
            problems.append("- Pincode must be 6 digits")
            missing.append(("pincode", "Pincode"))
        if data["gstin"] and not pincode_lookup.is_valid_gstin(data["gstin"]):
            problems.append("- GSTIN is not a valid 15-character GSTIN")
            missing.append(("gstin", "GSTIN"))

        if problems:
            self.client_form.flag(key for key, _ in missing)
            messagebox.showerror(
                "Missing / invalid details",
                "Please correct the following before saving:\n\n" + "\n".join(problems),
            )
            return None
        return data

    def save_client(self):
        data = self.collect_client_form()
        if data is None:
            return
        try:
            database.add_company(data)
            self.load_clients()
            self.parent.refresh_all_dropdowns()
            messagebox.showinfo("Success", "Client company added successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save client: {e}")

    def update_client(self):
        selection = self.client_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a client to update.")
            return
        client_id = self.clients[selection[0]]['id']

        data = self.collect_client_form()
        if data is None:
            return
        try:
            database.edit_company(client_id, data)
            self.load_clients()
            self.parent.refresh_all_dropdowns()
            messagebox.showinfo("Success", "Client details updated successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to update client: {e}")

    def delete_client(self):
        selection = self.client_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a client to delete.")
            return
        client_id = self.clients[selection[0]]['id']
        
        if messagebox.askyesno("Confirm", "Are you sure you want to delete this client?"):
            try:
                database.delete_company(client_id)
                self.load_clients()
                self.parent.refresh_all_dropdowns()
                messagebox.showinfo("Success", "Client deleted successfully.")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete client: {e}")

    # --- PRODUCTS TAB ---
    def setup_products_tab(self):
        tab = self.tabs.tab("Products")
        tab.grid_columnconfigure(0, weight=4)
        tab.grid_columnconfigure(1, weight=6)
        tab.grid_rowconfigure(0, weight=1)
        
        list_frame = ctk.CTkFrame(tab)
        list_frame.grid(row=0, column=0, padx=5, pady=5, sticky="nsew")
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)
        
        self.product_listbox = tk.Listbox(
            list_frame, bg="#2d2d2d", fg="white", 
            selectbackground=BLUE_ACCENT, borderwidth=0, highlightthickness=0, font=list_font()
        )
        self.product_listbox.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        
        btn_del = ctk.CTkButton(list_frame, text="Delete Product", fg_color="#C53030", hover_color="#9B2C2C", command=self.delete_product)
        btn_del.grid(row=1, column=0, padx=10, pady=10, sticky="ew")
        
        form_frame = ctk.CTkFrame(tab)
        form_frame.grid(row=0, column=1, padx=5, pady=5, sticky="nsew")
        form_frame.grid_columnconfigure(0, weight=1)
        
        ctk.CTkLabel(form_frame, text="Add New Product Catalog Entry", font=ctk.CTkFont(size=14, weight="bold")).grid(row=0, column=0, padx=10, pady=10, sticky="w")
        
        self.entry_prod_type = ctk.CTkEntry(form_frame, placeholder_text="Category / Item Type")
        self.entry_prod_type.grid(row=1, column=0, padx=10, pady=5, sticky="ew")
        
        self.entry_prod_sub = ctk.CTkEntry(form_frame, placeholder_text="Sub-item / Part Name")
        self.entry_prod_sub.grid(row=2, column=0, padx=10, pady=5, sticky="ew")
        
        self.entry_prod_price = ctk.CTkEntry(form_frame, placeholder_text="Default Price (Rs.)")
        self.entry_prod_price.grid(row=3, column=0, padx=10, pady=5, sticky="ew")
        
        btn_save = ctk.CTkButton(form_frame, text="Add Product", fg_color=BLUE_ACCENT, hover_color=BLUE_HOVER, command=self.save_product)
        btn_save.grid(row=4, column=0, padx=10, pady=15, sticky="ew")

    def load_products(self):
        self.product_listbox.delete(0, tk.END)
        self.products = database.get_all_products()
        for p in self.products:
            self.product_listbox.insert(tk.END, f"{p['id']} - {p['item_type']} | {p['sub_item']}")

    def save_product(self):
        cat = self.entry_prod_type.get().strip()
        sub = self.entry_prod_sub.get().strip()
        price_str = self.entry_prod_price.get().strip()
        
        if not cat or not sub or not price_str:
            messagebox.showerror("Error", "All product fields must be filled.")
            return
            
        try:
            price = float(price_str)
        except ValueError:
            messagebox.showerror("Error", "Price must be a valid number.")
            return
            
        try:
            database.add_product(cat, sub, price)
            self.load_products()
            self.parent.refresh_all_dropdowns()
            self.entry_prod_type.delete(0, tk.END)
            self.entry_prod_sub.delete(0, tk.END)
            self.entry_prod_price.delete(0, tk.END)
            messagebox.showinfo("Success", "Product added successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save product: {e}")

    def delete_product(self):
        selection = self.product_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a product to delete.")
            return
        product_id = self.products[selection[0]]['id']
        
        if messagebox.askyesno("Confirm", "Are you sure you want to delete this product?"):
            try:
                database.delete_product(product_id)
                self.load_products()
                self.parent.refresh_all_dropdowns()
                messagebox.showinfo("Success", "Product deleted successfully.")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete product: {e}")

    # --- BRANCHES TAB ---
    # Address / GSTIN live on the branch, so every field the PDF header and the
    # CGST-vs-IGST decision depend on has to be filled in.
    BRANCH_REQUIRED_FIELDS = [
        ("name", "Branch Name / Identifier"),
        ("gstin", "GSTIN"),
        ("address_line1", "Address Line 1"),
        ("pincode", "Pincode"),
        ("city", "City / Area"),
        ("district", "District"),
        ("state", "State"),
    ]

    def setup_branches_tab(self):
        tab = self.tabs.tab("Branches")
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_columnconfigure(1, weight=2)
        tab.grid_rowconfigure(1, weight=1)

        # Company identity is shared by every branch - name, PAN and CIN belong to
        # the legal entity, not to any one registration.
        identity = ctk.CTkFrame(tab)
        identity.grid(row=0, column=0, columnspan=2, padx=5, pady=(5, 0), sticky="ew")
        for col in range(3):
            identity.grid_columnconfigure(col, weight=1)

        ctk.CTkLabel(identity, text="Company Identity (shared by all branches)",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, columnspan=3, padx=10, pady=(10, 5), sticky="w")

        self.entry_my_name = ctk.CTkEntry(identity, placeholder_text="Legal Company Name *")
        self.entry_my_name.grid(row=1, column=0, padx=10, pady=5, sticky="ew")

        self.entry_my_pan = ctk.CTkEntry(identity, placeholder_text="PAN")
        self.entry_my_pan.grid(row=1, column=1, padx=10, pady=5, sticky="ew")

        self.entry_my_cin = ctk.CTkEntry(identity, placeholder_text="CIN")
        self.entry_my_cin.grid(row=1, column=2, padx=10, pady=5, sticky="ew")

        ctk.CTkButton(identity, text="Save Company Identity", fg_color=BLUE_ACCENT,
                      hover_color=BLUE_HOVER, command=self.save_company_identity).grid(
            row=2, column=2, padx=10, pady=(0, 10), sticky="ew")

        # Left side: Listbox of branches
        list_frame = ctk.CTkFrame(tab)
        list_frame.grid(row=1, column=0, padx=5, pady=5, sticky="nsew")
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)

        self.branch_listbox = tk.Listbox(
            list_frame, bg="#2d2d2d", fg="white",
            selectbackground=BLUE_ACCENT, borderwidth=0, highlightthickness=0, font=list_font()
        )
        self.branch_listbox.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        self.branch_listbox.bind("<<ListboxSelect>>", self.on_branch_list_select)

        ctk.CTkButton(list_frame, text="Make Default", fg_color="#3182CE", hover_color="#2B6CB0",
                      command=self.make_branch_default).grid(row=1, column=0, padx=10, pady=(0, 5), sticky="ew")
        ctk.CTkButton(list_frame, text="Delete Branch", fg_color="#C53030", hover_color="#9B2C2C",
                      command=self.delete_branch).grid(row=2, column=0, padx=10, pady=(0, 10), sticky="ew")

        # Right side: Add/Edit inputs
        form_frame = ctk.CTkFrame(tab)
        form_frame.grid(row=1, column=1, padx=5, pady=5, sticky="nsew")
        form_frame.grid_columnconfigure(0, weight=1)
        form_frame.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(form_frame, text="Add / Edit Branch", font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, padx=10, pady=(10, 0), sticky="w")

        form = ctk.CTkScrollableFrame(form_frame, fg_color="transparent")
        form.grid(row=1, column=0, padx=0, pady=5, sticky="nsew")
        form.grid_columnconfigure(0, weight=1)

        self.branch_form = FormBuilder(form, required=[key for key, _ in self.BRANCH_REQUIRED_FIELDS])
        builder = self.branch_form

        builder.add_field("name", "Branch Name / Identifier",
                          placeholder="e.g. Mumbai Office, Assam Works")
        builder.add_field("gstin", "GSTIN", placeholder="15-character GSTIN for this registration")
        self.lbl_branch_gstin_status = builder.add_status()
        builder.widgets["gstin"].bind("<KeyRelease>", self.on_branch_gstin_changed)

        builder.add_field("address_line1", "Address Line 1", placeholder="Building / plot / street")
        builder.add_field("address_line2", "Address Line 2", placeholder="Landmark, industrial estate, etc. (optional)")

        builder.add_field("pincode", "Pincode",
                          with_button=("Look Up", lambda: self.branch_autofill.trigger()),
                          placeholder="6-digit PIN")
        self.lbl_branch_pincode_status = builder.add_status()

        builder.add_field("city", "City / Area")
        builder.add_field("district", "District (auto-filled)")
        builder.add_field("state", "State (auto-filled)")

        builder.add_field("phone", "Phone / Contact Number")
        builder.add_field("email", "Email Address")
        builder.add_field("web", "Website")

        self.branch_autofill = PincodeAutoFill(
            self, builder, self.lbl_branch_pincode_status,
            on_applied=self.on_branch_gstin_changed,
        )
        builder.widgets["pincode"].bind("<KeyRelease>", self.branch_autofill.on_changed)

        btn_bar = ctk.CTkFrame(form_frame, fg_color="transparent")
        btn_bar.grid(row=2, column=0, padx=10, pady=10, sticky="ew")
        for col in range(3):
            btn_bar.grid_columnconfigure(col, weight=1)

        ctk.CTkButton(btn_bar, text="Save As New", fg_color=BLUE_ACCENT, hover_color=BLUE_HOVER,
                      command=self.save_branch).grid(row=0, column=0, padx=5, pady=5, sticky="ew")
        ctk.CTkButton(btn_bar, text="Update Selected", fg_color="#3182CE", hover_color="#2B6CB0",
                      command=self.update_branch).grid(row=0, column=1, padx=5, pady=5, sticky="ew")
        ctk.CTkButton(btn_bar, text="Clear Form", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.clear_branch_form).grid(
            row=0, column=2, padx=5, pady=5, sticky="ew")

        ctk.CTkLabel(form_frame, text="Fields marked * are mandatory.",
                     font=ctk.CTkFont(size=11), text_color=MUTED_GREY).grid(
            row=3, column=0, padx=15, pady=(0, 10), sticky="w")

    # --- Company identity (name / PAN / CIN) ---
    def load_company_identity(self):
        settings = database.get_company_settings()
        if settings:
            self.set_entry_text(self.entry_my_name, settings['name'])
            self.set_entry_text(self.entry_my_pan, settings['pan'])
            self.set_entry_text(self.entry_my_cin, settings['cin'])

    def save_company_identity(self):
        name = self.entry_my_name.get().strip()
        if not name:
            messagebox.showerror("Error", "Legal Company Name is required.")
            return
        current = database.get_company_settings() or {}
        try:
            # Address / GSTIN / phone / email / web now live on the branches, so
            # the legacy columns are carried through untouched.
            database.save_company_settings(
                name,
                current.get('address', ''),
                current.get('gstin', ''),
                self.entry_my_pan.get().strip(),
                self.entry_my_cin.get().strip(),
                current.get('phone', ''),
                current.get('email', ''),
                current.get('web', ''),
            )
            messagebox.showinfo("Success", "Company identity updated successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save company identity: {e}")

    # --- Branch CRUD ---
    def load_branches(self):
        self.branch_listbox.delete(0, tk.END)
        self.branches = database.get_all_branches()
        for b in self.branches:
            suffix = "  (default)" if b['is_default'] else ""
            self.branch_listbox.insert(tk.END, f"{b['name']}{suffix}")

    def on_branch_list_select(self, _event=None):
        selection = self.branch_listbox.curselection()
        if not selection:
            return
        branch = self.branches[selection[0]]
        self.branch_form.reset_highlights()
        self.branch_form.fill(branch)
        self.lbl_branch_pincode_status.configure(text="")
        self.on_branch_gstin_changed()

    def clear_branch_form(self):
        self.branch_form.clear()
        self.branch_listbox.selection_clear(0, tk.END)
        self.lbl_branch_pincode_status.configure(text="")
        self.lbl_branch_gstin_status.configure(text="")

    def on_branch_gstin_changed(self, _event=None):
        gstin = self.branch_form.get("gstin").upper()
        state = self.branch_form.get("state")
        if not gstin:
            self.lbl_branch_gstin_status.configure(text="")
            return
        if len(gstin) < 15:
            self.lbl_branch_gstin_status.configure(text=f"{len(gstin)}/15 characters.", text_color=MUTED_GREY)
            return
        if not pincode_lookup.is_valid_gstin(gstin):
            self.lbl_branch_gstin_status.configure(
                text="Invalid GSTIN (format or check digit).", text_color=ERROR_RED)
            return
        gstin_state = pincode_lookup.state_from_gstin(gstin)
        if state and pincode_lookup.gst_state_code(state) != pincode_lookup.state_code_from_gstin(gstin):
            self.lbl_branch_gstin_status.configure(
                text=f"Valid GSTIN, but it is registered in {gstin_state} while this branch's "
                     f"pincode resolves to {state}. Check which state applies.",
                text_color="#D69E2E",
            )
        else:
            self.lbl_branch_gstin_status.configure(
                text=f"Valid GSTIN - {gstin_state}. Quotations issued from this branch use "
                     f"it as the supplier.", text_color="#38A169")

    def collect_branch_form(self):
        """Read the branch form, or return None after reporting what is wrong."""
        self.branch_form.reset_highlights()
        data = self.branch_form.values()
        data["gstin"] = data["gstin"].upper()
        data["state"] = pincode_lookup.canonical_state_name(data["state"])
        # The GSTIN is authoritative for the state code - it is what decides
        # CGST+SGST vs IGST on every quotation issued from this branch.
        data["state_code"] = (pincode_lookup.state_code_from_gstin(data["gstin"])
                              or pincode_lookup.gst_state_code(data["state"]))

        missing = [(key, label) for key, label in self.BRANCH_REQUIRED_FIELDS if not data.get(key)]
        problems = [f"- {label}" for _, label in missing]

        if data["pincode"] and not pincode_lookup.is_valid_pincode(data["pincode"]):
            problems.append("- Pincode must be 6 digits")
            missing.append(("pincode", "Pincode"))
        if data["gstin"] and not pincode_lookup.is_valid_gstin(data["gstin"]):
            problems.append("- GSTIN is not a valid 15-character GSTIN")
            missing.append(("gstin", "GSTIN"))

        if problems:
            self.branch_form.flag(key for key, _ in missing)
            messagebox.showerror(
                "Missing / invalid details",
                "Please correct the following before saving:\n\n" + "\n".join(problems),
            )
            return None
        return data

    def save_branch(self):
        data = self.collect_branch_form()
        if data is None:
            return
        try:
            database.add_branch(data)
            self.load_branches()
            self.parent.refresh_branch_dropdown()
            messagebox.showinfo("Success", "Branch added successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save branch: {e}")

    def update_branch(self):
        selection = self.branch_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a branch to update.")
            return
        branch_id = self.branches[selection[0]]['id']

        data = self.collect_branch_form()
        if data is None:
            return
        try:
            database.edit_branch(branch_id, data)
            self.load_branches()
            self.parent.refresh_branch_dropdown()
            messagebox.showinfo("Success", "Branch updated successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to update branch: {e}")

    def make_branch_default(self):
        selection = self.branch_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a branch first.")
            return
        branch = self.branches[selection[0]]
        database.set_default_branch(branch['id'])
        self.load_branches()
        self.parent.refresh_branch_dropdown()
        messagebox.showinfo("Success", f"\"{branch['name']}\" is now the default issuing branch.")

    def delete_branch(self):
        selection = self.branch_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a branch to delete.")
            return
        branch = self.branches[selection[0]]

        if messagebox.askyesno("Confirm", f"Delete the branch \"{branch['name']}\"?"):
            try:
                database.delete_branch(branch['id'])
                self.load_branches()
                self.clear_branch_form()
                self.parent.refresh_branch_dropdown()
                messagebox.showinfo("Success", "Branch deleted successfully.")
            except ValueError as e:
                messagebox.showwarning("Cannot delete", str(e))
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete branch: {e}")

    # --- BANK DETAILS TAB ---
    def setup_bank_details_tab(self):
        tab = self.tabs.tab("Bank Details")
        tab.grid_columnconfigure(0, weight=1)
        
        ctk.CTkLabel(tab, text="Bank Account Configurations", font=ctk.CTkFont(size=14, weight="bold")).grid(row=0, column=0, padx=15, pady=10, sticky="w")
        
        self.entry_bank_name = ctk.CTkEntry(tab, placeholder_text="Bank Name (e.g. State Bank of India)")
        self.entry_bank_name.grid(row=1, column=0, padx=15, pady=5, sticky="ew")
        
        self.entry_bank_acc = ctk.CTkEntry(tab, placeholder_text="Account Number")
        self.entry_bank_acc.grid(row=2, column=0, padx=15, pady=5, sticky="ew")
        
        self.entry_bank_ifsc = ctk.CTkEntry(tab, placeholder_text="IFSC Code")
        self.entry_bank_ifsc.grid(row=3, column=0, padx=15, pady=5, sticky="ew")
        
        self.entry_bank_branch = ctk.CTkEntry(tab, placeholder_text="Branch Name")
        self.entry_bank_branch.grid(row=4, column=0, padx=15, pady=5, sticky="ew")
        
        btn_save = ctk.CTkButton(tab, text="Save Bank Details", fg_color=BLUE_ACCENT, hover_color=BLUE_HOVER, command=self.save_bank_details)
        btn_save.grid(row=5, column=0, padx=15, pady=15, sticky="ew")

    def load_bank_details(self):
        bank = database.get_bank_details()
        if bank:
            self.set_entry_text(self.entry_bank_name, bank['bank_name'])
            self.set_entry_text(self.entry_bank_acc, bank['account_number'])
            self.set_entry_text(self.entry_bank_ifsc, bank['ifsc_code'])
            self.set_entry_text(self.entry_bank_branch, bank['branch_name'])

    def save_bank_details(self):
        bname = self.entry_bank_name.get().strip()
        bacc = self.entry_bank_acc.get().strip()
        bifsc = self.entry_bank_ifsc.get().strip()
        bbranch = self.entry_bank_branch.get().strip()
        
        if not bname or not bacc or not bifsc:
            messagebox.showerror("Error", "Bank Name, Account Number, and IFSC Code are required.")
            return
            
        try:
            database.save_bank_details(bname, bacc, bifsc, bbranch)
            messagebox.showinfo("Success", "Bank Details updated successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save bank details: {e}")

    def set_entry_text(self, entry, text):
        entry.delete(0, tk.END)
        entry.insert(0, text)


class QuickQuoteApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        # Initialize DB
        database.init_db()

        # Catalog lists and the client dropdown honour "ui_font_size" from config.
        try:
            widgets.LIST_FONT_SIZE = int(database.load_config().get("ui_font_size", widgets.LIST_FONT_SIZE))
        except (TypeError, ValueError):
            pass
        
        # Configure window
        self.title("QuickQuote - Premium Quotation Desktop Maker")
        self.geometry("1200x800")
        self.minsize(1050, 700)
        
        # Cart state
        self.cart_items = []
        self.selected_company_id = None
        self.selected_branch_id = None
        
        # Grid layout (1 row, 2 columns: Sidebar and Workspace)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=2) # Minimal Sidebar
        self.grid_columnconfigure(1, weight=8) # Main Workspace
        
        self.create_sidebar()
        self.create_workspace()
        
        # Load initial values
        self.refresh_all_dropdowns()
        
        # Set up auto-update for quotation number
        self.last_auto_generated_quotation_number = self.entry_quotation_number.get().strip()
        self.schedule_quotation_number_check()

    # --- SIDEBAR: CLEANED UP FOR SETTINGS ONLY ---
    def create_sidebar(self):
        self.sidebar_frame = ctk.CTkFrame(self, corner_radius=0)
        self.sidebar_frame.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
        self.sidebar_frame.grid_rowconfigure(3, weight=1)
        self.sidebar_frame.grid_columnconfigure(0, weight=1)
        
        # Logo branding (Blue Theme)
        self.logo_label = ctk.CTkLabel(
            self.sidebar_frame, 
            text="QuickQuote", 
            font=ctk.CTkFont(size=24, weight="bold", family="Outfit"),
            text_color=BLUE_ACCENT
        )
        self.logo_label.grid(row=0, column=0, padx=20, pady=(30, 5))
        
        self.sub_logo = ctk.CTkLabel(
            self.sidebar_frame, 
            text="Quotation Creator", 
            font=ctk.CTkFont(size=12, slant="italic"),
            text_color="grey"
        )
        self.sub_logo.grid(row=1, column=0, padx=20, pady=(0, 30))
        
        # Settings Trigger Button (Blue Theme)
        self.btn_open_settings = ctk.CTkButton(
            self.sidebar_frame, 
            text="Catalog & Settings", 
            fg_color=BLUE_ACCENT,
            hover_color=BLUE_HOVER,
            font=ctk.CTkFont(weight="bold"),
            command=self.open_settings_window
        )
        self.btn_open_settings.grid(row=2, column=0, padx=20, pady=10, sticky="ew")

        # Stats/Status Frame
        self.stats_frame = ctk.CTkFrame(self.sidebar_frame, fg_color="transparent")
        self.stats_frame.grid(row=4, column=0, padx=20, pady=20, sticky="ew")
        
        self.lbl_stats = ctk.CTkLabel(self.stats_frame, text="Active Session", font=ctk.CTkFont(size=11, weight="bold"), text_color="grey")
        self.lbl_stats.pack(anchor="w")

    def open_settings_window(self):
        SettingsWindow(self)

    # --- WORKSPACE ---
    def create_workspace(self):
        self.workspace_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.workspace_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)
        self.workspace_frame.grid_rowconfigure(3, weight=1) # Scrollable cart
        self.workspace_frame.grid_columnconfigure(0, weight=1)
        
        # Sections
        self.create_quotation_info_section()
        self.create_cart_add_section()
        self.create_action_panel()
        self.create_cart_table_section()

    def create_quotation_info_section(self):
        info_frame = ctk.CTkFrame(self.workspace_frame)
        info_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        info_frame.grid_columnconfigure(0, weight=1)
        info_frame.grid_columnconfigure(1, weight=1)
        info_frame.grid_columnconfigure(2, weight=1)
        info_frame.grid_columnconfigure(3, weight=1)

        # Client Dropdown (Blue Theme)
        vendor_container = ctk.CTkFrame(info_frame, fg_color="transparent")
        vendor_container.grid(row=0, column=0, padx=15, pady=15, sticky="ew")
        vendor_container.grid_columnconfigure(0, weight=1)
        
        lbl_v = ctk.CTkLabel(vendor_container, text="Select Client / Company", font=ctk.CTkFont(size=12, weight="bold"))
        lbl_v.grid(row=0, column=0, sticky="w", pady=(0, 5))

        # Type-to-filter dropdown: substring match on the company name.
        self.vendor_dropdown = SearchableDropdown(
            vendor_container, values=[], command=self.on_vendor_select,
            placeholder="Type to search clients..."
        )
        self.vendor_dropdown.grid(row=1, column=0, sticky="ew")

        self.lbl_vendor_info = ctk.CTkLabel(
            vendor_container, text="", font=ctk.CTkFont(size=11),
            text_color=MUTED_GREY, anchor="w", justify="left"
        )
        self.lbl_vendor_info.grid(row=2, column=0, sticky="ew", pady=(4, 0))

        # Quotation Number
        po_container = ctk.CTkFrame(info_frame, fg_color="transparent")
        po_container.grid(row=0, column=1, padx=15, pady=15, sticky="ew")
        po_container.grid_columnconfigure(0, weight=1)
        
        lbl_p = ctk.CTkLabel(po_container, text="Quotation Number", font=ctk.CTkFont(size=12, weight="bold"))
        lbl_p.grid(row=0, column=0, sticky="w", pady=(0, 5))
        
        self.entry_quotation_number = ctk.CTkEntry(po_container)
        self.entry_quotation_number.grid(row=1, column=0, sticky="ew")
        self.entry_quotation_number.insert(0, self.generate_next_quotation_number())
        
        # Date Created
        date_container = ctk.CTkFrame(info_frame, fg_color="transparent")
        date_container.grid(row=0, column=2, padx=15, pady=15, sticky="ew")
        date_container.grid_columnconfigure(0, weight=1)
        
        lbl_d = ctk.CTkLabel(date_container, text="Quotation Date", font=ctk.CTkFont(size=12, weight="bold"))
        lbl_d.grid(row=0, column=0, sticky="w", pady=(0, 5))
        
        self.entry_quotation_date = ctk.CTkEntry(date_container)
        self.entry_quotation_date.grid(row=1, column=0, sticky="ew")
        self.entry_quotation_date.insert(0, datetime.now().strftime(database.DATE_INPUT_FORMAT))

        # Issuing branch - decides the PDF header and the supplier state for GST.
        branch_container = ctk.CTkFrame(info_frame, fg_color="transparent")
        branch_container.grid(row=0, column=3, padx=15, pady=15, sticky="ew")
        branch_container.grid_columnconfigure(0, weight=1)

        lbl_b = ctk.CTkLabel(branch_container, text="Issued From Branch", font=ctk.CTkFont(size=12, weight="bold"))
        lbl_b.grid(row=0, column=0, sticky="w", pady=(0, 5))

        self.branch_dropdown = ctk.CTkOptionMenu(
            branch_container, values=[], command=self.on_branch_select,
            button_color=BLUE_ACCENT, button_hover_color=BLUE_HOVER
        )
        self.branch_dropdown.grid(row=1, column=0, sticky="ew")

        self.lbl_branch_info = ctk.CTkLabel(
            branch_container, text="", font=ctk.CTkFont(size=11),
            text_color=MUTED_GREY, anchor="w", justify="left"
        )
        self.lbl_branch_info.grid(row=2, column=0, sticky="ew", pady=(4, 0))

    def create_cart_add_section(self):
        add_frame = ctk.CTkFrame(self.workspace_frame)
        add_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for i in range(4):
            add_frame.grid_columnconfigure(i, weight=1)
            
        # 1. Item Category Dropdown
        cat_container = ctk.CTkFrame(add_frame, fg_color="transparent")
        cat_container.grid(row=0, column=0, padx=10, pady=10, sticky="ew")
        cat_container.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(cat_container, text="Item Type", font=ctk.CTkFont(size=11, weight="bold")).grid(row=0, column=0, sticky="w")
        self.type_dropdown = ctk.CTkOptionMenu(cat_container, values=[], command=self.on_item_type_select, button_color=BLUE_ACCENT, button_hover_color=BLUE_HOVER)
        self.type_dropdown.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        
        # 2. Sub-item Dropdown
        sub_container = ctk.CTkFrame(add_frame, fg_color="transparent")
        sub_container.grid(row=0, column=1, padx=10, pady=10, sticky="ew")
        sub_container.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(sub_container, text="Sub-Item", font=ctk.CTkFont(size=11, weight="bold")).grid(row=0, column=0, sticky="w")
        self.sub_dropdown = ctk.CTkOptionMenu(sub_container, values=[], command=self.on_sub_item_select, button_color=BLUE_ACCENT, button_hover_color=BLUE_HOVER)
        self.sub_dropdown.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        
        # 3. Unit Price (Editable override)
        price_container = ctk.CTkFrame(add_frame, fg_color="transparent")
        price_container.grid(row=0, column=2, padx=10, pady=10, sticky="ew")
        price_container.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(price_container, text="Unit Price (Rs.)", font=ctk.CTkFont(size=11, weight="bold")).grid(row=0, column=0, sticky="w")
        self.entry_cart_price = ctk.CTkEntry(price_container)
        self.entry_cart_price.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        
        # 4. Quantity & Add Button
        qty_container = ctk.CTkFrame(add_frame, fg_color="transparent")
        qty_container.grid(row=0, column=3, padx=10, pady=10, sticky="ew")
        qty_container.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(qty_container, text="Quantity", font=ctk.CTkFont(size=11, weight="bold")).grid(row=0, column=0, sticky="w")
        self.entry_cart_qty = ctk.CTkEntry(qty_container)
        self.entry_cart_qty.grid(row=1, column=0, sticky="ew", pady=(5, 0))
        self.entry_cart_qty.insert(0, "1")
        
        # Button to Add Item (Blue Theme)
        self.btn_add_to_cart = ctk.CTkButton(
            add_frame, 
            text="Add Item", 
            command=self.handle_add_to_cart,
            fg_color=BLUE_ACCENT,
            hover_color=BLUE_HOVER
        )
        self.btn_add_to_cart.grid(row=0, column=4, padx=15, pady=(25, 10), sticky="ew")

    def create_cart_table_section(self):
        lbl_cart = ctk.CTkLabel(self.workspace_frame, text="Quotation Line Items (Inline Editable)", font=ctk.CTkFont(size=14, weight="bold"))
        lbl_cart.grid(row=3, column=0, sticky="w", pady=(10, 5))
        
        self.cart_scroll_frame = ctk.CTkScrollableFrame(self.workspace_frame)
        self.cart_scroll_frame.grid(row=4, column=0, sticky="nsew", pady=(0, 10))
        self.cart_scroll_frame.grid_columnconfigure(0, weight=1)
        
        self.render_cart()

    def create_action_panel(self):
        action_frame = ctk.CTkFrame(self.workspace_frame)
        action_frame.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        action_frame.grid_columnconfigure(0, weight=1)
        action_frame.grid_columnconfigure(1, weight=1)
        
        # Total Amount Display (Blue theme text accent)
        self.lbl_total_price = ctk.CTkLabel(
            action_frame, 
            text="Total: Rs. 0.00", 
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#63B3ED"
        )
        self.lbl_total_price.grid(row=0, column=0, padx=20, pady=15, sticky="w")
        
        # Generate Quotation PDF Action Button (Blue Theme)
        btn_generate = ctk.CTkButton(
            action_frame, 
            text="Generate Quotation PDF", 
            command=self.handle_generate_quotation,
            font=ctk.CTkFont(size=16, weight="bold"),
            height=45,
            fg_color=BLUE_ACCENT,
            hover_color=BLUE_HOVER
        )
        btn_generate.grid(row=0, column=1, padx=20, pady=15, sticky="e")

    # --- EVENT & DATA BINDINGS ---
    def refresh_all_dropdowns(self):
        # Branches first: the client info line reports its GST position relative
        # to whichever branch is issuing.
        self.refresh_branch_dropdown()

        companies = database.get_all_companies()

        if companies:
            comp_names = [c['name'] for c in companies]
            self.vendor_dropdown.configure(values=comp_names)
            # Keep the current selection across a refresh where possible.
            current = self.vendor_dropdown.get()
            chosen = next((c for c in companies if c['name'] == current), companies[0])
            self.vendor_dropdown.set(chosen['name'])
            self.selected_company_id = chosen['id']
            self.update_vendor_info(chosen)
        else:
            self.vendor_dropdown.configure(values=[])
            self.vendor_dropdown.set("")
            self.selected_company_id = None
            self.update_vendor_info(None)

        unique_types = database.get_unique_item_types()
        if unique_types:
            self.type_dropdown.configure(values=unique_types)
            self.type_dropdown.set(unique_types[0])
            self.on_item_type_select(unique_types[0])
        else:
            self.type_dropdown.configure(values=["N/A"])
            self.type_dropdown.set("N/A")
            self.sub_dropdown.configure(values=["N/A"])
            self.sub_dropdown.set("N/A")
            self.set_entry_text(self.entry_cart_price, "")

    # --- Issuing branch ---
    def refresh_branch_dropdown(self):
        self.branches = database.get_all_branches(active_only=True)
        if not self.branches:
            self.branch_dropdown.configure(values=["No branches configured"])
            self.branch_dropdown.set("No branches configured")
            self.selected_branch_id = None
            self.update_branch_info(None)
            return

        names = [b['name'] for b in self.branches]
        self.branch_dropdown.configure(values=names)

        # Keep the current pick across a refresh, else fall back to the default.
        chosen = next((b for b in self.branches if b['id'] == self.selected_branch_id), None)
        if chosen is None:
            default = database.get_default_branch()
            chosen = next((b for b in self.branches if default and b['id'] == default['id']),
                          self.branches[0])
        self.branch_dropdown.set(chosen['name'])
        self.selected_branch_id = chosen['id']
        self.update_branch_info(chosen)

    def on_branch_select(self, selected_name):
        chosen = next((b for b in self.branches if b['name'] == selected_name), None)
        self.selected_branch_id = chosen['id'] if chosen else None
        self.update_branch_info(chosen)
        # The supplier state may have changed, so the client's GST position with it.
        self.on_vendor_select(self.vendor_dropdown.get())

    def selected_branch(self):
        if self.selected_branch_id is not None:
            branch = database.get_branch(self.selected_branch_id)
            if branch:
                return branch
        return database.get_default_branch()

    def selected_branch_state_code(self):
        """Supplier state code for GST - the branch GSTIN is authoritative."""
        branch = self.selected_branch()
        if not branch:
            return ""
        return (pincode_lookup.state_code_from_gstin(branch.get("gstin", ""))
                or branch.get("state_code", ""))

    def update_branch_info(self, branch):
        if not branch:
            self.lbl_branch_info.configure(text="No branch configured - add one in Catalog & Settings.")
            return
        bits = [f"GSTIN {branch['gstin']}"] if branch.get("gstin") else ["GSTIN not set"]
        state = branch.get("state") or pincode_lookup.state_name_for_code(
            pincode_lookup.state_code_from_gstin(branch.get("gstin", "")))
        if state:
            bits.append(state)
        self.lbl_branch_info.configure(text="  |  ".join(bits))

    def on_vendor_select(self, selected_name):
        companies = database.get_all_companies()
        for c in companies:
            if c['name'] == selected_name:
                self.selected_company_id = c['id']
                self.update_vendor_info(c)
                return
        self.selected_company_id = None
        self.update_vendor_info(None)

    def update_vendor_info(self, company):
        """Show the selected client's GST position under the dropdown."""
        if not company:
            self.lbl_vendor_info.configure(text="No client selected.", text_color=MUTED_GREY)
            return
        bits = []
        if company.get("gstin"):
            bits.append(f"GSTIN {company['gstin']}")
        else:
            bits.append("GSTIN not on record")
        if company.get("place_of_supply"):
            bits.append(f"Place of Supply: {company['place_of_supply']}")

        seller_code = self.selected_branch_state_code()
        buyer_code = (company.get("state_code")
                      or pincode_lookup.state_code_from_place_of_supply(company.get("place_of_supply", "")))
        kind = pincode_lookup.supply_type(buyer_code, seller_code)
        if kind == "Intrastate":
            bits.append("Intrastate - CGST + SGST")
        elif kind == "Interstate":
            bits.append("Interstate - IGST")
        self.lbl_vendor_info.configure(text="  |  ".join(bits), text_color=MUTED_GREY)

    def on_item_type_select(self, selected_type):
        sub_items = database.get_sub_items_for_type(selected_type)
        if sub_items:
            sub_names = [s['sub_item'] for s in sub_items]
            self.sub_dropdown.configure(values=sub_names)
            self.sub_dropdown.set(sub_names[0])
            self.on_sub_item_select(sub_names[0])
        else:
            self.sub_dropdown.configure(values=["N/A"])
            self.sub_dropdown.set("N/A")
            self.set_entry_text(self.entry_cart_price, "")

    def on_sub_item_select(self, selected_sub):
        item_type = self.type_dropdown.get()
        products = database.get_sub_items_for_type(item_type)
        for p in products:
            if p['sub_item'] == selected_sub:
                self.set_entry_text(self.entry_cart_price, f"{p['default_price']:.2f}")
                break

    def set_entry_text(self, entry, text):
        entry.configure(state="normal")
        entry.delete(0, tk.END)
        entry.insert(0, text)

    # --- HANDLERS: CART OPERATIONS & INLINE EDITING ---
    def handle_add_to_cart(self):
        item_type = self.type_dropdown.get()
        sub_item = self.sub_dropdown.get()
        price_str = self.entry_cart_price.get().strip()
        qty_str = self.entry_cart_qty.get().strip()
        
        if item_type == "N/A" or sub_item == "N/A":
            messagebox.showerror("Error", "Please select a valid product.")
            return
            
        try:
            price = float(price_str)
            if price <= 0:
                raise ValueError()
        except ValueError:
            messagebox.showerror("Error", "Unit price must be a positive number.")
            return
            
        try:
            qty = int(qty_str)
            if qty <= 0:
                raise ValueError()
        except ValueError:
            messagebox.showerror("Error", "Quantity must be a positive integer.")
            return
            
        products = database.get_sub_items_for_type(item_type)
        product_id = None
        for p in products:
            if p['sub_item'] == sub_item:
                product_id = p['id']
                break
                
        self.cart_items.append({
            "product_id": product_id,
            "item_type": item_type,
            "sub_item": sub_item,
            "description": f"{item_type} - {sub_item}",
            "quantity": qty,
            "price": price,
            "total": qty * price
        })
        
        self.render_cart()
        self.entry_cart_qty.delete(0, tk.END)
        self.entry_cart_qty.insert(0, "1")

    def handle_remove_from_cart(self, index):
        self.cart_items.pop(index)
        self.render_cart()

    def update_cart_row_value(self, index, field, value, total_lbl):
        """Callback to handle real-time changes to description, quantity, or price in cart rows."""
        try:
            if field == "description":
                self.cart_items[index]['description'] = value
            elif field == "quantity":
                qty = float(value) if "." in value else int(value)
                if qty >= 0:
                    self.cart_items[index]['quantity'] = qty
                    self.cart_items[index]['total'] = qty * self.cart_items[index]['price']
                    total_lbl.configure(text=f"{self.cart_items[index]['total']:.2f}")
            elif field == "price":
                price = float(value)
                if price >= 0:
                    self.cart_items[index]['price'] = price
                    self.cart_items[index]['total'] = self.cart_items[index]['quantity'] * price
                    total_lbl.configure(text=f"{self.cart_items[index]['total']:.2f}")
                    
            self.lbl_total_price.configure(text=f"Total: Rs. {self.calculate_total_amount():.2f}")
        except Exception:
            pass

    def calculate_total_amount(self):
        return sum(item['total'] for item in self.cart_items)

    def render_cart(self):
        for widget in self.cart_scroll_frame.winfo_children():
            widget.destroy()
            
        if not self.cart_items:
            empty_lbl = ctk.CTkLabel(
                self.cart_scroll_frame, 
                text="Your Quotation Cart is currently empty.", 
                font=ctk.CTkFont(slant="italic")
            )
            empty_lbl.grid(row=0, column=0, padx=20, pady=20, sticky="ew")
            self.lbl_total_price.configure(text="Total: Rs. 0.00")
            return
            
        headers = ["Sr", "Description / Part Name (Editable)", "Qty", "Unit Price (Rs.)", "Total (Rs.)", "Action"]
        
        # Header Row (Blue theme selection color)
        header_row_frame = ctk.CTkFrame(self.cart_scroll_frame, fg_color=BLUE_ACCENT, corner_radius=4)
        header_row_frame.grid(row=0, column=0, sticky="ew", pady=(0, 5))
        for col_idx, col_name in enumerate(headers):
            weight = 4 if col_idx == 1 else (0.5 if col_idx in [0, 2] else 1)
            header_row_frame.grid_columnconfigure(col_idx, weight=int(weight * 10))
            
            lbl = ctk.CTkLabel(
                header_row_frame, 
                text=col_name, 
                font=ctk.CTkFont(weight="bold", size=11),
                text_color="white"
            )
            lbl.grid(row=0, column=col_idx, padx=5, pady=6, sticky="ew")
            
        # Cart Rows with Inline Editable Entries
        for row_idx, item in enumerate(self.cart_items):
            bg_col = "#2B2D30" if row_idx % 2 == 0 else "#232528"
            row_frame = ctk.CTkFrame(self.cart_scroll_frame, fg_color=bg_col, corner_radius=2)
            row_frame.grid(row=row_idx + 1, column=0, sticky="ew", pady=1)
            
            row_frame.grid_columnconfigure(0, weight=5)   # Sr No
            row_frame.grid_columnconfigure(1, weight=40)  # Description Entry
            row_frame.grid_columnconfigure(2, weight=5)   # Qty Entry
            row_frame.grid_columnconfigure(3, weight=10)  # Price Entry
            row_frame.grid_columnconfigure(4, weight=10)  # Row Total Label
            row_frame.grid_columnconfigure(5, weight=10)  # Delete Button
            
            lbl_sr = ctk.CTkLabel(row_frame, text=str(row_idx + 1), font=ctk.CTkFont(size=11))
            lbl_sr.grid(row=0, column=0, padx=5, pady=4, sticky="ew")
            
            lbl_row_total = ctk.CTkLabel(row_frame, text=f"{item['total']:.2f}", font=ctk.CTkFont(size=11, weight="bold"))
            
            entry_desc = ctk.CTkEntry(row_frame, height=22, font=ctk.CTkFont(size=11))
            entry_desc.insert(0, item['description'])
            entry_desc.grid(row=0, column=1, padx=5, pady=4, sticky="ew")
            entry_desc.bind("<KeyRelease>", lambda e, idx=row_idx, ed=entry_desc: self.update_cart_row_value(idx, "description", ed.get(), lbl_row_total))
            
            entry_qty = ctk.CTkEntry(row_frame, height=22, width=40, font=ctk.CTkFont(size=11), justify="center")
            entry_qty.insert(0, str(item['quantity']))
            entry_qty.grid(row=0, column=2, padx=5, pady=4, sticky="ew")
            entry_qty.bind("<KeyRelease>", lambda e, idx=row_idx, eq=entry_qty: self.update_cart_row_value(idx, "quantity", eq.get(), lbl_row_total))
            
            entry_price = ctk.CTkEntry(row_frame, height=22, width=60, font=ctk.CTkFont(size=11), justify="right")
            entry_price.insert(0, f"{item['price']:.2f}")
            entry_price.grid(row=0, column=3, padx=5, pady=4, sticky="ew")
            entry_price.bind("<KeyRelease>", lambda e, idx=row_idx, ep=entry_price: self.update_cart_row_value(idx, "price", ep.get(), lbl_row_total))
            
            lbl_row_total.grid(row=0, column=4, padx=5, pady=4, sticky="ew")
            
            btn_del = ctk.CTkButton(
                row_frame, 
                text="Remove", 
                fg_color="#C53030", 
                hover_color="#9B2C2C",
                height=20,
                width=60,
                font=ctk.CTkFont(size=10),
                command=lambda index=row_idx: self.handle_remove_from_cart(index)
            )
            btn_del.grid(row=0, column=5, padx=5, pady=4)
            
        self.lbl_total_price.configure(text=f"Total: Rs. {self.calculate_total_amount():.2f}")

    # --- HANDLERS: QUOTATION EXPORT & SAVE ---
    def handle_generate_quotation(self):
        if not self.selected_company_id:
            messagebox.showerror("Error", "Please select a valid Client/Company first.")
            return
            
        if not self.cart_items:
            messagebox.showerror("Error", "Cannot generate quotation: Cart is empty.")
            return
            
        quotation_number = self.entry_quotation_number.get().strip()
        date_created = self.entry_quotation_date.get().strip()
        
        if not quotation_number or not date_created:
            messagebox.showerror("Error", "Quotation Number and Date must not be empty.")
            return
            
        companies = database.get_all_companies()
        company_details = None
        for c in companies:
            if c['id'] == self.selected_company_id:
                company_details = c
                break
                
        if not company_details:
            messagebox.showerror("Error", "Company details not found in database.")
            return

        branch = self.selected_branch()
        if not branch:
            messagebox.showerror(
                "Error",
                "No issuing branch is configured. Add one under Catalog & Settings > Branches."
            )
            return

        total_amount = self.calculate_total_amount()

        try:
            database.create_quotation(
                company_id=self.selected_company_id,
                quotation_number=quotation_number,
                date_created=date_created,
                total_amount=total_amount,
                items=self.cart_items,
                branch_id=branch['id']
            )

            pdf_path = pdf_generator.generate_quotation_pdf(
                company=company_details,
                quotation_number=quotation_number,
                date_created=date_created,
                items=self.cart_items,
                total_amount=total_amount,
                branch=branch
            )
            
            self.cart_items = []
            self.render_cart()
            
            next_num = self.generate_next_quotation_number()
            self.entry_quotation_number.delete(0, tk.END)
            self.entry_quotation_number.insert(0, next_num)
            self.last_auto_generated_quotation_number = next_num
            
            messagebox.showinfo(
                "Quotation Generated", 
                f"Successfully saved Quotation to database and generated PDF file:\n\n{pdf_path}"
            )
            
        except Exception as e:
            messagebox.showerror("Database/PDF Error", f"An error occurred while generating quotation: {e}")

    def generate_next_quotation_number(self):
        config = database.load_config()
        now = datetime.now()
        fmt = config.get("quotation_number_format", "QT-{year}{month}{day}{hour}{minute}")
        try:
            base_num = fmt.format(
                year=now.strftime("%Y"),
                month=now.strftime("%m"),
                day=now.strftime("%d"),
                hour=now.strftime("%H"),
                minute=now.strftime("%M"),
                second=now.strftime("%S")
            )
        except Exception:
            base_num = f"QT-{now.strftime('%Y%m%d%H%M')}"
        
        # Ensure uniqueness by appending counter if base_num already exists in database
        candidate = base_num
        counter = 1
        while database.quotation_number_exists(candidate):
            candidate = f"{base_num}-{counter}"
            counter += 1
        return candidate

    def schedule_quotation_number_check(self):
        self.after(2000, self.check_and_update_quotation_number)

    def check_and_update_quotation_number(self):
        try:
            current_val = self.entry_quotation_number.get().strip()
            # Only update if the user has not manually edited the field
            if current_val == self.last_auto_generated_quotation_number:
                new_val = self.generate_next_quotation_number()
                if new_val != self.last_auto_generated_quotation_number:
                    self.entry_quotation_number.delete(0, tk.END)
                    self.entry_quotation_number.insert(0, new_val)
                    self.last_auto_generated_quotation_number = new_val
        except Exception:
            pass
        self.schedule_quotation_number_check()

def check_tk_version():
    # Apple's own Python ships Tk 8.5, which opens the window but draws nothing in it
    if tk.TkVersion < 8.6:
        sys.exit(
            f"QuickQuote needs Tk 8.6 or newer, but this Python ({sys.executable}) has Tk {tk.TkVersion}.\n"
            "On macOS, install Python from python.org, or run: brew install python-tk"
        )


if __name__ == "__main__":
    check_tk_version()
    app = QuickQuoteApp()
    app.mainloop()
