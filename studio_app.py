# SPDX-License-Identifier: GPL-3.0-only
"""Native Tk application for Radius 1225 Studio."""

from pathlib import Path
import io
import os
import queue
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from channel_csv import export_channels, import_channels
from diagnostics import report, report_to
from m1225 import BUTTON_FUNCTIONS, MAX_DRAFT_CHANNELS, MODEL, SCAN_BUTTONS, ScanSettings, open_mobile, rss_frequency_entry
import native_read
import native_write
from programming import accessory_settings, apply_accessories, button_name, format_frequency, prepare_write, program
from radius_core import Archive, compare_archives, mhz_to_hz

VERSION = '0.6.0'
TITLE = 'Radius 1225 Studio'
FILE_TYPES = [('RSS archives and native backups', '*.arc *.450 *.bin'), ('All files', '*')]
COS_OPTIONS = {
    'Disabled': 'null',
    'PL/DPL-qualified carrier detect': 'pl',
    'Raw carrier detect': 'csq',
}
AUDIO_OPTIONS = {'Muted / de-emphasized': 'muted', 'Unmuted / flat': 'flat'}


def atomic_save(path, data):
    fd, temporary = tempfile.mkstemp(prefix='.radius-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def mhz(value):
    return '' if value is None else f'{value / 1_000_000:.6f}'


class Studio:
    def __init__(self, root):
        self.root = root
        self.archive = self.mobile = self.path = self.save_path = None
        self.layout_issue = ''
        self.saved = b''
        self.radio_baseline = b''
        self.live_session = False
        self.busy = False
        self.port = None
        self.summary = tk.StringVar(value='Open an RSS archive or read a radio to get started.')
        self.status = tk.StringVar(value='Ready')
        self.port_label = tk.StringVar(value='Cable · Auto detect')
        root.geometry('1040x690')
        root.minsize(790, 550)
        root.protocol('WM_DELETE_WINDOW', self.close)

        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('Treeview', rowheight=29, borderwidth=0, background='#ffffff',
                        fieldbackground='#ffffff', foreground='#1d2d3f')
        style.configure('Treeview.Heading', background='#e2eaf2', foreground='#263c51',
                        font=('TkDefaultFont', 10, 'bold'), padding=(10, 8))
        style.map('Treeview', background=[('selected', '#175981')],
                  foreground=[('selected', '#ffffff')])
        style.configure('Accent.TButton', padding=(11, 6), foreground='white', background='#175981')
        style.map('Accent.TButton', background=[('disabled', '#d0dce6'), ('active', '#21739f')])
        style.configure('TButton', padding=(8, 5))
        style.configure('TNotebook.Tab', padding=(12, 7))
        style.configure('Status.TLabel', background='#e2eaf2', foreground='#263c51')

        header = tk.Frame(root, background='#10273b')
        header.pack(fill='x')
        tk.Label(header, text=TITLE, foreground='#ffffff', background='#10273b',
                 font=('TkDefaultFont', 19, 'bold')).pack(side='left', padx=20, pady=15)
        tk.Label(header, text=f'v{VERSION}', foreground='#d7e6f0',
                 background='#10273b').pack(side='right', padx=20)

        body = ttk.Frame(root, padding=(18, 12))
        body.pack(fill='both', expand=True)
        toolbar = ttk.Frame(body)
        toolbar.pack(fill='x')
        self.toolbar = {}
        for name, action, needs_document in (
            ('Open', self.open_file, False), ('Save', self.save_file, True),
            ('Read radio', self.read_radio, False), ('Write radio', self.write_radio, True),
        ):
            button = ttk.Button(toolbar, text=name, command=lambda fn=action: self.run(fn),
                                style='Accent.TButton' if name == 'Read radio' else 'TButton')
            button.pack(side='left', padx=(0, 8))
            self.toolbar[name] = (button, needs_document)
        ttk.Button(toolbar, textvariable=self.port_label,
                   command=lambda: self.run(self.select_port)).pack(side='right')
        ttk.Label(body, textvariable=self.summary).pack(anchor='w', pady=(12, 8))

        self.tabs = ttk.Notebook(body)
        self.tabs.pack(fill='both', expand=True)
        self.make_channel_editor()
        self.make_radio_settings()
        self.make_accessories()
        self.make_menus()
        ttk.Label(root, textvariable=self.status, style='Status.TLabel',
                  padding=(18, 6)).pack(fill='x', side='bottom')
        self.refresh()

    def make_channel_editor(self):
        page = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(page, text='Channels')
        actions = ttk.Frame(page)
        actions.pack(fill='x', pady=(0, 8))
        self.channel_actions = {}
        for label in ('Insert below', 'Duplicate', 'Delete', 'Move up', 'Move down'):
            button = ttk.Button(actions, text=label,
                                command=lambda name=label: self.run(lambda: self.change_rows(name)))
            button.pack(side='left', padx=(0, 5))
            self.channel_actions[label] = button
        table = ttk.Frame(page)
        table.pack(fill='both', expand=True)
        self.table = ttk.Treeview(table, columns=('location', 'alias', 'rx', 'tx', 'rx_tone', 'tx_tone', 'bandwidth', 'power', 'mode'),
                                  show='headings', selectmode='browse')
        self.table.tag_configure('alternate', background='#f0f5f9')
        for column, name, width, anchor in (
            ('location', 'Channel', 84, 'center'), ('alias', 'Alias', 160, 'w'),
            ('rx', 'RX (MHz)', 130, 'e'), ('tx', 'TX (MHz)', 130, 'e'),
            ('rx_tone', 'RX tone', 104, 'center'), ('tx_tone', 'TX tone', 104, 'center'),
            ('bandwidth', 'Bandwidth', 105, 'center'), ('power', 'Power', 65, 'center'),
            ('mode', 'Mode', 105, 'w'),
        ):
            self.table.heading(column, text=name, anchor=anchor)
            self.table.column(column, width=width, anchor=anchor, stretch=column != 'location')
        scroll = ttk.Scrollbar(table, orient='vertical', command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        self.table.bind('<<TreeviewSelect>>', self.select_row)
        self.table.bind('<Double-1>', self.focus_cell)
        self.inputs = {}
        self.entries = {}
        editor = ttk.Frame(page, padding=(0, 12, 0, 0))
        editor.pack(fill='x')
        for column, field in enumerate(('Alias', 'RX (MHz)', 'TX (MHz)', 'RX tone', 'TX tone')):
            panel = ttk.Frame(editor)
            panel.grid(row=0, column=column, sticky='ew', padx=(0, 8))
            ttk.Label(panel, text=field).pack(anchor='w')
            self.inputs[field] = tk.StringVar()
            entry = ttk.Entry(panel, textvariable=self.inputs[field], width=12)
            entry.pack(fill='x', pady=(3, 0))
            entry.bind('<Return>', lambda event: self.run(self.apply_row))
            self.entries[field] = entry
            editor.columnconfigure(column, weight=1)
        self.rx_only = tk.BooleanVar()
        self.experimental = tk.BooleanVar()
        self.allow_reorder = tk.BooleanVar()
        self.receive_toggle = ttk.Checkbutton(editor, text='Receive only', variable=self.rx_only,
                                              command=self.update_editor)
        self.receive_toggle.grid(row=0, column=5, sticky='s', padx=(0, 8))
        self.apply_button = ttk.Button(editor, text='Apply to channel',
                                       command=lambda: self.run(self.apply_row))
        self.apply_button.grid(row=0, column=6, sticky='s')
        ttk.Label(editor, text='Tones accept None, CTCSS in Hz, or DCS such as D023N or D023I.').grid(
            row=1, column=0, columnspan=5, sticky='w', pady=(6, 0))
        self.experimental_toggle = ttk.Checkbutton(
            editor, text='Experimental RX', variable=self.experimental)
        self.experimental_toggle.grid(row=1, column=5, columnspan=2, sticky='w', pady=(6, 0))
        options = ttk.Frame(editor)
        options.grid(row=2, column=0, columnspan=7, sticky='w', pady=(8, 0))
        self.bandwidth = tk.StringVar()
        self.power = tk.StringVar()
        self.busy_lockout = tk.BooleanVar()
        self.radio_editors = []
        for label, value, choices in (('Bandwidth', self.bandwidth, ('Wide', 'Narrow')),
                                      ('Power', self.power, ('High', 'Low'))):
            ttk.Label(options, text=label).pack(side='left', padx=(0, 6))
            button = ttk.Combobox(options, textvariable=value, values=choices, width=9, state='readonly')
            button.pack(side='left', padx=(0, 15))
            self.radio_editors.append(button)
        self.lockout_toggle = ttk.Checkbutton(options, text='Busy channel lockout',
                                             variable=self.busy_lockout)
        self.lockout_toggle.pack(side='left')

    def make_radio_settings(self):
        page = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(page, text='Scan & Buttons')
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        scan = ttk.LabelFrame(page, text='Scan list', padding=10)
        scan.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        scan.columnconfigure(0, weight=1)
        scan.rowconfigure(0, weight=1)
        self.scan_list = tk.Listbox(scan, selectmode='multiple', exportselection=False, height=8)
        self.scan_list.grid(row=0, column=0, columnspan=2, sticky='nsew')
        scrollbar = ttk.Scrollbar(scan, command=self.scan_list.yview)
        scrollbar.grid(row=0, column=2, sticky='ns')
        self.scan_list.configure(yscrollcommand=scrollbar.set)
        self.scan_priority = tk.StringVar()
        ttk.Label(scan, text='Priority channel').grid(row=1, column=0, sticky='w', pady=(8, 0))
        self.priority_combo = ttk.Combobox(scan, textvariable=self.scan_priority, width=25)
        self.priority_combo.grid(row=1, column=1, sticky='ew', pady=(8, 0))
        self.dual_priority = tk.BooleanVar()
        self.dual_toggle = ttk.Checkbutton(scan, text='Dual priority', variable=self.dual_priority)
        self.dual_toggle.grid(row=2, column=1, sticky='w', pady=(5, 0))
        self.scan_button = tk.StringVar()
        ttk.Label(scan, text='Scan button').grid(row=3, column=0, sticky='w', pady=(6, 0))
        self.scan_combo = ttk.Combobox(scan, textvariable=self.scan_button, values=SCAN_BUTTONS, width=31)
        self.scan_combo.grid(row=3, column=1, sticky='ew', pady=(6, 0))
        self.apply_scan_button = ttk.Button(scan, text='Apply scan settings',
                                           command=lambda: self.run(self.apply_scan))
        self.apply_scan_button.grid(row=4, column=1, sticky='e', pady=(8, 0))
        self.scan_issue = tk.StringVar()
        ttk.Label(scan, textvariable=self.scan_issue, wraplength=340).grid(row=5, column=0, columnspan=2, sticky='w')
        buttons = ttk.LabelFrame(page, text='Programmable buttons', padding=10)
        buttons.grid(row=0, column=1, sticky='new')
        self.buttons = []
        for index, letter in enumerate('ABC'):
            ttk.Label(buttons, text=f'Button {letter}').grid(row=index, column=0, sticky='w', padx=(0, 8), pady=5)
            combo = ttk.Combobox(buttons, width=20)
            combo.grid(row=index, column=1, sticky='ew', pady=5)
            self.buttons.append(combo)
        self.apply_button_assignments = ttk.Button(buttons, text='Apply button assignments',
                                                   command=lambda: self.run(self.apply_buttons))
        self.apply_button_assignments.grid(row=3, column=1, sticky='e', pady=(8, 0))

    def refresh_radio_settings(self):
        settings = None
        self.scan_issue.set('')
        if self.mobile:
            try:
                settings = self.mobile.scan_settings()
            except ValueError as exc:
                self.scan_issue.set(str(exc))
        self.scan_list.configure(state='normal')
        self.scan_list.delete(0, 'end')
        labels = ['None']
        if settings is not None:
            labels.extend(f'{row.number:02d}  {row.alias or mhz(row.rx_hz)}'
                          for row in self.mobile.rows())
            self.scan_list.insert('end', *labels[1:])
            for number in settings.members:
                self.scan_list.selection_set(number - 1)
        self.priority_combo.configure(values=labels)
        self.scan_priority.set(labels[settings.priority or 0] if settings else '')
        self.dual_priority.set(settings is not None and settings.dual)
        self.scan_button.set(settings.button if settings else '')
        enabled = settings is not None and not self.busy
        for combo in (self.priority_combo, self.scan_combo):
            combo.configure(state='readonly' if enabled else 'disabled')
        for widget in (self.scan_list, self.apply_scan_button, self.dual_toggle):
            widget.configure(state='normal' if enabled else 'disabled')
        codes = self.mobile.button_codes() if self.mobile else (None,) * 3
        for combo, code in zip(self.buttons, codes):
            options = list(BUTTON_FUNCTIONS.values())
            if code is not None and code not in BUTTON_FUNCTIONS:
                options.append(button_name(code))
            combo.configure(values=options, state='readonly' if self.mobile and not self.busy else 'disabled')
            combo.set(button_name(code) if code is not None else '')
        self.apply_button_assignments.configure(state='normal' if self.mobile and not self.busy else 'disabled')

    def apply_scan(self):
        self.require_mobile()
        members = tuple(index + 1 for index in self.scan_list.curselection())
        priority = self.priority_combo.current() or None
        self.mobile.set_scan(ScanSettings(members, priority, self.scan_button.get(), self.dual_priority.get()))
        self.refresh(self.selected())
        self.status.set('Scan settings updated in Studio.')

    def apply_buttons(self):
        self.require_mobile()
        options = {name: code for code, name in BUTTON_FUNCTIONS.items()}
        self.mobile.set_buttons(tuple(options.get(combo.get(), original)
                                      for combo, original in zip(self.buttons, self.mobile.button_codes())))
        self.refresh(self.selected())
        self.status.set('Button assignments updated in Studio.')

    def make_accessories(self):
        page = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(page, text='Accessories')
        self.accessory = {}
        self.accessory_widgets = []
        for row, (label, options) in enumerate((
                ('Pin 8 · Active low', COS_OPTIONS), ('RX audio output', AUDIO_OPTIONS))):
            ttk.Label(page, text=label).grid(row=row, column=0, sticky='w', padx=(0, 16), pady=7)
            value = tk.StringVar()
            combo = ttk.Combobox(page, textvariable=value, values=tuple(options), width=32,
                                 state='readonly')
            combo.grid(row=row, column=1, sticky='ew', pady=7)
            self.accessory[label] = value
            self.accessory_widgets.append(combo)
        self.apply_accessory = ttk.Button(page, text='Apply accessory settings',
                                          command=lambda: self.run(self.apply_accessories))
        self.apply_accessory.grid(row=2, column=1, sticky='w', pady=12)

    def make_menus(self):
        bar = tk.Menu(self.root)
        file_menu = tk.Menu(bar, tearoff=False)
        for name, handler, shortcut in (
            ('New from template…', self.new_from_template, ''),
            ('Open…', self.open_file, 'Ctrl+O'), ('Save', self.save_file, 'Ctrl+S'),
            ('Save As…', self.save_as, 'Ctrl+Shift+S'),
            ('Export Motorola RSS archive…', self.export_rss, ''),
            ('Import channel CSV…', self.import_csv, ''), ('Export channel CSV…', self.export_csv, ''),
            ('Revert to last save', self.revert, ''), ('Quit', self.close, ''),
        ):
            file_menu.add_command(label=name, accelerator=shortcut,
                                  command=lambda fn=handler: self.run(fn))
        bar.add_cascade(label='File', menu=file_menu)
        tools = tk.Menu(bar, tearoff=False)
        for name, handler in (
            ('Compare codeplugs…', self.compare), ('Codeplug diagnostics', self.raw_info),
            ('Select serial port…', self.select_port), ('Classic archive workbench', self.classic),
        ):
            tools.add_command(label=name, command=lambda fn=handler: self.run(fn))
        tools.add_checkbutton(label='Bench mode for channel reordering', variable=self.allow_reorder)
        bar.add_cascade(label='Tools', menu=tools)
        self.root.configure(menu=bar)
        for key, handler in (('<Control-o>', self.open_file), ('<Control-s>', self.save_file),
                             ('<Control-Shift-S>', self.save_as)):
            self.root.bind(key, lambda event, fn=handler: self.run(fn))

    def run(self, action):
        if self.busy:
            return
        try:
            action()
        except (ValueError, OSError, RuntimeError, ImportError) as exc:
            messagebox.showerror(TITLE, str(exc), parent=self.root)

    def dirty(self):
        return self.archive is not None and bytes(self.archive.data) != self.saved

    def discard_ok(self):
        return not self.dirty() or messagebox.askyesno(
            'Discard edits?', 'Discard unsaved codeplug changes?', parent=self.root)

    def close(self):
        if not self.busy and self.discard_ok():
            self.root.destroy()

    def select_row(self, event=None):
        number = self.selected()
        channel = self.mobile.channel(number) if number and self.mobile else None
        self.inputs['Alias'].set(channel.alias if channel else '')
        self.inputs['RX (MHz)'].set(mhz(channel.rx_hz) if channel else '')
        self.inputs['TX (MHz)'].set(mhz(channel.tx_hz) if channel else '')
        self.inputs['RX tone'].set(channel.rx_tone if channel else '')
        self.inputs['TX tone'].set(channel.tx_tone if channel else '')
        self.rx_only.set(channel is not None and channel.tx_hz is None)
        self.bandwidth.set(channel.bandwidth if channel else '')
        self.power.set(channel.power if channel else '')
        self.busy_lockout.set(channel is not None and channel.busy_lockout)
        self.update_editor()

    def focus_cell(self, event):
        row = self.table.identify_row(event.y)
        number = self.table.identify_column(event.x)
        fields = {'#2': 'Alias', '#3': 'RX (MHz)', '#4': 'TX (MHz)',
                  '#5': 'RX tone', '#6': 'TX tone'}
        if row and number in fields and self.mobile and not self.busy:
            self.table.selection_set(row)
            self.select_row()
            entry = self.entries[fields[number]]
            entry.focus_set()
            entry.selection_range(0, 'end')

    def selected(self):
        selection = self.table.selection()
        return int(selection[0]) if selection else None

    def update_editor(self):
        enabled = bool(self.mobile and self.selected() and not self.busy)
        for name, widget in self.entries.items():
            widget.configure(state='normal' if enabled and
                             (name != 'TX (MHz)' or not self.rx_only.get()) else 'disabled')
        for editor in self.radio_editors:
            editor.configure(state='readonly' if enabled else 'disabled')
        for button in (self.apply_button, self.receive_toggle, self.experimental_toggle, self.lockout_toggle):
            button.configure(state='normal' if enabled else 'disabled')
        selected = self.selected()
        count = self.mobile.count if self.mobile else 0
        available = {
            'Insert below': count < MAX_DRAFT_CHANNELS, 'Duplicate': count < MAX_DRAFT_CHANNELS,
            'Delete': count > 1, 'Move up': selected is not None and selected > 1,
            'Move down': selected is not None and selected < count,
        }
        for label, button in self.channel_actions.items():
            button.configure(state='normal' if enabled and available[label] else 'disabled')

    def refresh(self, selected=None):
        self.table.delete(*self.table.get_children())
        if self.mobile:
            for row in self.mobile.rows():
                values = (row.number, row.alias, mhz(row.rx_hz), mhz(row.tx_hz), row.rx_tone, row.tx_tone,
                          row.bandwidth, row.power,
                          'Experimental RX' if row.experimental_rx else
                          'Receive only' if row.tx_hz is None else 'RX/TX')
                self.table.insert('', 'end', iid=str(row.number), values=values,
                                  tags=('alternate',) if row.number % 2 == 0 else ())
            try:
                settings = accessory_settings(self.mobile.data)
            except ValueError:
                settings = (None, None)
            for name, options, setting in zip(self.accessory, (COS_OPTIONS, AUDIO_OPTIONS), settings):
                self.accessory[name].set(next((label for label, code in options.items()
                                               if code == setting), 'Unsupported'))
            target = self.save_path or self.path
            source = target.name if target else 'Untitled copy'
            self.summary.set(f'{source}   ·   {MODEL}   ·   VHF 150–174 MHz   ·   '
                             f'{self.mobile.count} programmed channels')
        elif self.archive:
            self.summary.set(f'{self.path.name}   ·   {self.archive.model or "Unidentified"}   ·   '
                             'Read-only archive')
            if self.layout_issue:
                self.status.set(self.layout_issue)
        for combo in self.accessory_widgets:
            combo.configure(state='readonly' if self.mobile and not self.busy else 'disabled')
        self.apply_accessory.configure(state='normal' if self.mobile and not self.busy else 'disabled')
        self.refresh_radio_settings()
        for button, needs_document in self.toolbar.values():
            button.configure(state='normal' if not self.busy and
                             (not needs_document or self.mobile) else 'disabled')
        if self.table.exists(str(selected)):
            self.table.selection_set(str(selected))
            self.table.see(str(selected))
        self.select_row()
        self.root.title(f'{"• " if self.dirty() else ""}{TITLE}')

    def require_mobile(self):
        if not self.mobile:
            raise ValueError('Open a supported M1225 codeplug first.')

    def change_rows(self, action):
        self.require_mobile()
        number = self.selected()
        if number is None:
            return
        if action == 'Insert below':
            selected = self.mobile.insert_channel(number + 1, number)
        elif action == 'Duplicate':
            selected = self.mobile.duplicate_channel(number)
        elif action == 'Delete':
            selected = self.mobile.delete_channel(number)
        else:
            selected = self.mobile.move_channel(number, number - 1 if action == 'Move up' else number + 1)
        self.refresh(selected)
        self.status.set('Channel layout updated. Count changes can be saved as archive drafts.')

    def apply_row(self):
        self.require_mobile()
        selected = self.selected()
        if selected is None:
            return
        entered = self.inputs['RX (MHz)'].get()
        if any(character in '!@#$%^&*()' for character in entered):
            receive, _ = rss_frequency_entry(entered)
        else:
            receive = mhz_to_hz(entered)
        self.mobile.set_channel(
            selected, alias=self.inputs['Alias'].get(), rx_hz=receive,
            experimental_rx=self.experimental.get(),
            tx_hz=None if self.rx_only.get() else mhz_to_hz(self.inputs['TX (MHz)'].get()),
            rx_tone=self.inputs['RX tone'].get(), tx_tone=self.inputs['TX tone'].get(),
            bandwidth=self.bandwidth.get(), power=self.power.get(), busy_lockout=self.busy_lockout.get(),
        )
        self.refresh(selected)
        self.status.set(f'Channel {selected} updated in Studio.')

    def apply_accessories(self):
        self.require_mobile()
        apply_accessories(self.mobile.data, COS_OPTIONS.get(self.accessory['Pin 8 · Active low'].get()),
                          AUDIO_OPTIONS.get(self.accessory['RX audio output'].get()))
        self.refresh(self.selected())
        self.status.set('Accessory settings updated in Studio.')

    def open_path(self, path, *, new=False):
        self.open_codeplug(path, path.read_bytes(), new=new)

    def open_codeplug(self, path, data, *, new=False, live=False):
        archive = Archive.load(data)
        try:
            mobile, issue = open_mobile(archive), ''
        except ValueError as exc:
            mobile, issue = None, str(exc)
        if new and mobile is None:
            raise ValueError('Choose a supported M1225 codeplug as the template.')
        self.archive, self.mobile, self.path = archive, mobile, path
        self.radio_baseline = archive.baseline
        self.live_session = live
        self.layout_issue = issue
        self.experimental.set(False)
        self.allow_reorder.set(False)
        self.save_path = None
        self.saved = b'' if new else bytes(archive.data)
        self.status.set('New editable copy created from template.' if new else 'Codeplug opened.')
        self.refresh(1)

    def open_file(self):
        self.choose_source(new=False)

    def new_from_template(self):
        self.choose_source(new=True)

    def choose_source(self, *, new):
        if not self.discard_ok():
            return
        name = filedialog.askopenfilename(parent=self.root, filetypes=FILE_TYPES,
                                          title='Choose a template' if new else 'Open codeplug')
        if name:
            self.open_path(Path(name).resolve(), new=new)

    def save_file(self):
        self.require_mobile()
        if self.save_path:
            self.save_to(self.save_path)
        else:
            self.save_as()

    def save_as(self):
        self.require_mobile()
        suffix = '.bin' if self.archive.native else '.arc'
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension=suffix,
                                           initialfile=f'{self.path.stem}-edited{suffix}')
        if name:
            self.save_to(Path(name).resolve())

    def save_to(self, path):
        if path == self.path or (path.exists() and path.samefile(self.path)):
            raise ValueError('Choose a new path to preserve the source codeplug.')
        if self.archive.native != (path.suffix.lower() == '.bin'):
            raise ValueError('Use .bin for native backups and .arc or .450 for encrypted archives.')
        atomic_save(path, self.mobile.export())
        self.saved = bytes(self.archive.data)
        self.save_path = path
        self.refresh(self.selected())
        self.status.set(f'Saved {path.name}')

    def export_rss(self):
        self.require_mobile()
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension='.450',
                                            filetypes=[('Motorola mobile archive', '*.450')],
                                            initialfile=f'{self.path.stem[:8]}.450')
        if not name:
            return
        path = Path(name).resolve()
        if path.suffix.lower() != '.450':
            raise ValueError('Use the .450 Motorola mobile archive extension.')
        if path in (self.path, self.save_path) or (path.exists() and path.samefile(self.path)):
            raise ValueError('Choose a new path to preserve the source codeplug.')
        atomic_save(path, self.mobile.export_rss())
        self.status.set(f'Exported encrypted Motorola archive {path.name}.')

    def revert(self):
        if self.archive and self.dirty() and self.discard_ok():
            self.archive.data[:] = self.saved or self.archive.baseline
            self.saved = bytes(self.archive.data)
            self.refresh(self.selected())
            self.status.set('Reverted to last save.')

    def import_csv(self):
        self.require_mobile()
        name = filedialog.askopenfilename(parent=self.root, filetypes=[('CSV files', '*.csv')])
        if name:
            with open(name, encoding='utf-8-sig', newline='') as file:
                count = import_channels(self.mobile, file)
            self.refresh(self.selected())
            self.status.set(f'Imported {count} channel rows.')

    def export_csv(self):
        self.require_mobile()
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension='.csv',
                                           initialfile='channels.csv')
        if name:
            path = Path(name).resolve()
            if path == self.path or path == self.save_path:
                raise ValueError('Choose a different path for the CSV.')
            contents = io.StringIO(newline='')
            export_channels(self.mobile.rows(), contents)
            atomic_save(path, contents.getvalue().encode('utf-8'))
            self.status.set(f'Exported {path.name}')

    def text_window(self, title, content):
        window = tk.Toplevel(self.root)
        window.title(title)
        window.geometry('760x500')
        frame = ttk.Frame(window, padding=10)
        frame.pack(fill='both', expand=True)
        box = tk.Text(frame, wrap='none', padx=8, pady=8, font='TkFixedFont')
        scroll = ttk.Scrollbar(frame, command=box.yview)
        box.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        box.pack(side='left', fill='both', expand=True)
        box.insert('end', content)
        box.configure(state='disabled')

    def compare(self):
        if not self.archive:
            raise ValueError('Open a codeplug first.')
        name = filedialog.askopenfilename(parent=self.root, filetypes=FILE_TYPES,
                                          title='Choose a codeplug from the same radio')
        if name:
            source = Archive.load(self.mobile.export()) if self.mobile else self.archive
            other = Archive.load(Path(name).read_bytes())
            diff = compare_archives(source, other)
            lines = [f'{len(diff)} bytes differ in the normalized codeplug.', '']
            try:
                comparison = open_mobile(other)
            except ValueError:
                comparison = None
            if self.mobile and comparison and self.mobile.count == comparison.count:
                for left, right in zip(self.mobile.rows(), comparison.rows()):
                    for name, label in (('alias', 'Alias'), ('rx_hz', 'RX'), ('tx_hz', 'TX'),
                                        ('rx_tone', 'RX tone'), ('tx_tone', 'TX tone'),
                                        ('bandwidth', 'Bandwidth'), ('power', 'Power'),
                                        ('busy_lockout', 'Busy channel lockout')):
                        before, after = getattr(left, name), getattr(right, name)
                        if before != after:
                            if name.endswith('_hz'):
                                before, after = format_frequency(before), format_frequency(after)
                            lines.append(f'Channel {left.number} · {label}   {before} → {after}')
                try:
                    previous, following = accessory_settings(self.mobile.data), accessory_settings(comparison.data)
                except ValueError:
                    pass
                else:
                    for label, before, after in zip(('Pin 8', 'RX audio'), previous, following):
                        if before != after:
                            lines.append(f'{label}   {before} → {after}')
                if len(lines) > 2:
                    lines.append('')
            lines.extend(f'{i:04X}   {before:02X} → {after:02X}' for i, before, after in diff)
            self.text_window('Compare codeplugs', '\n'.join(lines))

    def raw_info(self):
        if not self.archive:
            raise ValueError('Open a codeplug first.')
        data = self.archive.data[:640]
        lines = [f'{i:04X}  {data[i:i + 16].hex(" ").upper()}' for i in range(0, len(data), 16)]
        self.text_window('Raw codeplug diagnostics', '\n'.join(lines))

    def classic(self):
        from radius_studio import App
        window = tk.Toplevel(self.root)
        App(window, archive_only=True)

    def select_port(self):
        from serial.tools import list_ports

        ports = sorted(list_ports.comports(), key=lambda item: item.device)
        window = tk.Toplevel(self.root)
        window.title('Programming cable')
        window.transient(self.root)
        window.grab_set()
        panel = ttk.Frame(window, padding=16)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text='Serial port').pack(anchor='w', pady=(0, 6))
        options = {'Auto detect Prolific cable': None}
        options.update((f'{port.device}  ·  {port.description}', port.device) for port in ports)
        current = next((label for label, port in options.items() if port == self.port), self.port or '')
        value = tk.StringVar(value=current)
        ttk.Combobox(panel, textvariable=value, values=list(options), width=45).pack(fill='x')

        def apply():
            selected = value.get().strip()
            self.port = options.get(selected, selected or None)
            self.port_label.set(f'Cable · {self.port or "Auto detect"}')
            window.destroy()

        ttk.Button(panel, text='Use this port', command=apply).pack(anchor='e', pady=(12, 0))

    def read_radio(self):
        if not self.discard_ok():
            return
        device = self.port or native_write.choose_port()
        if not messagebox.askokcancel('Read radio', f'Power-cycle the radio on {device} before starting.',
                                      parent=self.root):
            return

        def worker(confirm):
            with native_write.open_port(device) as port:
                data = native_read.read_radio(port)
            return native_write.save_unique(Path.home(), 'native-read', data), data

        def done(result):
            path, data = result
            self.open_codeplug(path, data, live=True)
            self.status.set(f'Read complete. Backup saved to {path.name}.')

        self.session('Read radio', worker, done)

    def write_radio(self):
        self.require_mobile()
        device = native_write.choose_port(self.port)
        baseline, edited = self.radio_baseline, bytes(self.mobile.data)
        experimental = self.experimental.get()
        allow_reorder = self.allow_reorder.get()
        live_session = self.live_session

        def worker(confirm):
            plan = prepare_write(device, baseline, edited, Path.home(), require_current=live_session,
                                 experimental_rx=experimental, allow_reorder=allow_reorder)
            if not plan.changes:
                report('Radio already has the requested configuration.')
                return None
            return plan.target if program(plan, Path.home(), confirm) else None

        def done(verified_target):
            if verified_target is not None:
                self.radio_baseline = verified_target
                self.live_session = True
                self.mobile.data[:len(verified_target)] = verified_target
                self.status.set('Complete. All 640 bytes verified.')
            else:
                self.status.set('No radio data written.')

        self.session('Write radio', worker, done)

    def session(self, title, worker, done):
        events = queue.Queue()
        self.busy = True
        self.update_editor()
        for button, _ in self.toolbar.values():
            button.configure(state='disabled')
        for combo in self.accessory_widgets:
            combo.configure(state='disabled')
        self.apply_accessory.configure(state='disabled')
        self.refresh_radio_settings()
        window = tk.Toplevel(self.root)
        window.title(title)
        window.geometry('760x480')
        window.transient(self.root)
        window.grab_set()
        window.protocol('WM_DELETE_WINDOW', lambda: None)
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill='both', expand=True)
        progress = ttk.Progressbar(frame, mode='indeterminate')
        progress.pack(fill='x', pady=(0, 10))
        progress.start()
        log = tk.Text(frame, wrap='word', state='disabled', font='TkFixedFont')
        log.pack(fill='both', expand=True)
        footer = ttk.Frame(frame)
        footer.pack(fill='x', pady=(8, 0))

        def export_log():
            name = filedialog.asksaveasfilename(parent=window, defaultextension='.log',
                                                 initialfile='radius-session.log')
            if name:
                try:
                    Path(name).write_text(log.get('1.0', 'end-1c'), encoding='utf-8')
                except OSError as exc:
                    messagebox.showerror('Could not save log', str(exc), parent=window)

        ttk.Button(footer, text='Export log…', command=export_log).pack(side='left')
        close = ttk.Button(footer, text='Close', command=window.destroy, state='disabled')
        close.pack(side='right')

        def log_line(line):
            log.configure(state='normal')
            log.insert('end', line + '\n')
            log.configure(state='disabled')
            log.see('end')
            if line.startswith('Programming observed RSS block '):
                block, total = map(int, line.split()[-1].split('/'))
                if progress.cget('mode') != 'determinate':
                    progress.stop()
                    progress.configure(mode='determinate', maximum=total)
                progress.configure(value=block)
            elif line.startswith('Stage 1:') and progress.cget('mode') == 'determinate':
                progress.configure(mode='indeterminate')
                progress.start()

        def confirm(phase, plan):
            response = queue.Queue(maxsize=1)
            events.put(('confirm', (phase, plan, response)))
            return response.get()

        def launch():
            try:
                with report_to(lambda line: events.put(('log', line))):
                    result = worker(confirm)
                events.put(('done', result))
            except Exception as exc:
                events.put(('error', str(exc)))

        def poll():
            while not events.empty():
                kind, value = events.get_nowait()
                if kind == 'log':
                    log_line(value)
                elif kind == 'confirm':
                    phase, plan, response = value
                    if phase == 'write':
                        for change in plan.changes:
                            log_line(change)
                        response.put(self.review_write(window, plan))
                    else:
                        messagebox.showinfo(
                            'Independent readback',
                            'After the radio restarts, select OK to verify every codeplug byte. '
                            'If it has not restarted automatically, power-cycle it first.',
                            parent=window,
                        )
                        response.put(True)
                else:
                    progress.stop()
                    self.busy = False
                    if kind == 'done':
                        try:
                            done(value)
                        except (OSError, ValueError) as exc:
                            kind, value = 'error', str(exc)
                    if kind == 'error':
                        log_line(f'STOP: {value}')
                        self.status.set('Session stopped. See the diagnostic log.')
                    self.refresh(self.selected())
                    window.grab_release()
                    window.protocol('WM_DELETE_WINDOW', window.destroy)
                    close.configure(state='normal')
                    return
            window.after(80, poll)

        threading.Thread(target=launch, daemon=True).start()
        window.after(80, poll)

    def review_write(self, parent, plan):
        dialog = tk.Toplevel(parent)
        dialog.title('Review radio changes')
        dialog.transient(parent)
        dialog.geometry('720x440')
        frame = ttk.Frame(dialog, padding=15)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text=f'{MODEL} on {plan.device}').pack(anchor='w')
        ttk.Label(frame, text=f'Complete backup saved to {plan.backup.name}').pack(anchor='w', pady=(4, 8))
        text_frame = ttk.Frame(frame)
        text_frame.pack(fill='both', expand=True)
        changes = tk.Text(text_frame, wrap='word', padx=8, pady=8)
        scroll = ttk.Scrollbar(text_frame, command=changes.yview)
        changes.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        changes.pack(side='left', fill='both', expand=True)
        changes.insert('end', '\n'.join(plan.changes))
        changes.configure(state='disabled')
        ttk.Label(frame, text='Confirm the same radio has restarted after the pre-write read.').pack(
            anchor='w', pady=(10, 8))
        footer = ttk.Frame(frame)
        footer.pack(fill='x')
        approved = False

        def authorize():
            nonlocal approved
            approved = True
            dialog.destroy()

        ttk.Button(footer, text='Write to radio', command=authorize).pack(side='right')
        cancel = ttk.Button(footer, text='Cancel', command=dialog.destroy)
        cancel.pack(side='right', padx=(0, 8))
        dialog.bind('<Escape>', lambda event: dialog.destroy())
        dialog.wait_visibility()
        dialog.grab_set()
        cancel.focus_set()
        parent.wait_window(dialog)
        parent.grab_set()
        return approved


def main():
    root = tk.Tk()
    icon = Path(__file__).with_name('assets') / 'radius1225.png'
    if icon.is_file():
        root.iconphoto(True, tk.PhotoImage(file=icon))
    Studio(root)
    root.mainloop()


if __name__ == '__main__':
    main()
