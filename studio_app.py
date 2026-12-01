# SPDX-License-Identifier: GPL-3.0-only
"""Native Tk application for Radius 1225 Studio."""

import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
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
from m1225 import (AccessoryAudio, BUTTON_FUNCTIONS, GeneralSettings, MAX_DRAFT_CHANNELS, MODEL,
                   SCAN_BUTTONS, MobileCodeplug, ScanSettings, ScanTiming, build_rss_archive, open_mobile, preview_uhf_mobile,
                   rss_frequency_entry)
from m1225_accessories import (PACKAGE_CODES, PINS, PinSetting, accessory_mode, directions, functions,
                               package_pins, read_pins, set_rx_audio, store_pins)
from m1225_signalling import DTMF_DEFAULT, GENERIC_HEADER, QCII_HEADER, DtmfSystem, PhoneEntry, decode_dtmf
from m1225_ls import conventional_channel, set_conventional_channel
import native_read
import native_write
from programming import accessory_settings, button_name, format_frequency, prepare_write, program
from radius_core import Archive, compare_archives, mhz_to_hz
from tone import CTCSS, DCS_WORDS

VERSION = '0.8.2'
TITLE = 'Radius 1225 Studio'
FILE_TYPES = [('RSS archives and native backups', '*.arc *.450 *.bin'), ('All files', '*')]
AUDIO_OPTIONS = ('Muted / de-emphasized', 'Unmuted / flat')
TONE_OPTIONS = ('None', *(f'{tone / 10:.1f}' for tone in CTCSS),
                *(f'D{code:03o}{polarity}' for code in sorted(DCS_WORDS) for polarity in 'NI'))
LS_TONE_OPTIONS = tuple(tone for tone in TONE_OPTIONS if not tone.endswith('I'))
ROW_FIELDS = ('alias', 'rx_hz', 'tx_hz', 'rx_tone', 'tx_tone', 'bandwidth', 'power', 'busy_lockout',
              'xpand', 'display', 'receiver', 'phone_system')
ROW_LABELS = ('Alias', 'RX (MHz)', 'TX (MHz)', 'RX tone', 'TX tone', 'Bandwidth', 'Power', 'Busy channel lockout',
              'X-Pand', 'Display type', 'Local/Distance', 'Phone system')
ROW_CHOICES = {'rx_tone': TONE_OPTIONS, 'tx_tone': TONE_OPTIONS,
               'bandwidth': ('Wide', 'Narrow'), 'power': ('High', 'Low'), 'busy_lockout': ('Off', 'On'),
               'xpand': ('Off', 'On'), 'display': ('Alias', 'Default'), 'receiver': ('Local', 'Distance')}
TIME_STEP = Decimal('0.0165')
PHONE_SYSTEM_NAMES = ('None', 'DTMF/Phone #1', 'DTMF/Phone #2', 'DTMF/Phone #3')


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


def channel_text(channel, field):
    value = getattr(channel, field)
    if field.endswith('_hz'):
        return mhz(value)
    if field in ('busy_lockout', 'xpand'):
        return 'On' if value else 'Off'
    if field == 'phone_system':
        return PHONE_SYSTEM_NAMES[value]
    return value


def channel_value(field, text):
    if field == 'rx_hz':
        if any(character in '!@#$%^&*()' for character in text):
            return rss_frequency_entry(text)[0]
        return mhz_to_hz(text)
    if field == 'tx_hz':
        return None if not text.strip() else mhz_to_hz(text)
    if field in ('busy_lockout', 'xpand'):
        if text not in ROW_CHOICES[field]:
            raise ValueError('Select On or Off.')
        return text == 'On'
    if field == 'phone_system':
        if text not in PHONE_SYSTEM_NAMES:
            raise ValueError('Select a DTMF/Phone system or None.')
        return PHONE_SYSTEM_NAMES.index(text)
    return text


def time_text(value):
    return '' if value is None else str((value * TIME_STEP).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP))


def time_ticks(value):
    try:
        duration = Decimal(value)
    except InvalidOperation:
        raise ValueError('Enter time in seconds.') from None
    if not duration.is_finite() or not 0 <= duration <= Decimal('4.2'):
        raise ValueError('Enter time within 0–4.200 seconds.')
    return int((duration / TIME_STEP).to_integral_value(rounding=ROUND_HALF_UP))


class Studio:
    def __init__(self, root):
        self.root = root
        self.archive = self.mobile = self.path = self.save_path = None
        self.layout_issue = ''
        self.uhf_preview = ()
        self.saved = b''
        self.radio_baseline = b''
        self.live_session = False
        self.layout = []
        self.saved_layout = ()
        self.busy = False
        self.port = None
        self.cell_editor = None
        self.quick_number = None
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
        self.make_general()
        self.make_radio_settings()
        self.make_accessories()
        self.make_signalling()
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
        for label, command in (('Edit channel…', self.open_channel), ('Bulk edit…', self.bulk_edit)):
            button = ttk.Button(actions, text=label, command=lambda fn=command: self.run(fn))
            button.pack(side='right', padx=(5, 0))
            self.channel_actions[label] = button
        table = ttk.Frame(page)
        table.pack(fill='both', expand=True)
        self.table = ttk.Treeview(table, columns=('location', 'alias', 'rx', 'tx', 'rx_tone', 'tx_tone', 'bandwidth', 'power', 'mode'),
                                  show='headings', selectmode='extended')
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
        self.table.bind('<Return>', lambda event: self.run(self.open_channel))
        self.table.bind('<Control-c>', lambda event: self.channel_clipboard(self.copy_rows))
        self.table.bind('<Control-v>', lambda event: self.channel_clipboard(self.paste_rows))
        self.inputs = {}
        self.entries = {}
        editor = ttk.Frame(page, padding=(0, 12, 0, 0))
        editor.pack(fill='x')
        for column, (field, key) in enumerate(zip(ROW_LABELS[:5], ROW_FIELDS[:5])):
            panel = ttk.Frame(editor)
            panel.grid(row=0, column=column, sticky='ew', padx=(0, 8))
            ttk.Label(panel, text=field).pack(anchor='w')
            self.inputs[field] = tk.StringVar()
            entry = (ttk.Combobox(panel, textvariable=self.inputs[field], values=TONE_OPTIONS, width=12)
                     if field.endswith('tone') else ttk.Entry(panel, textvariable=self.inputs[field], width=12))
            entry.pack(fill='x', pady=(3, 0))
            self.bind_commit(entry, lambda label=field, name=key: self.quick_change(name, self.inputs[label].get()))
            entry.bind('<<ComboboxSelected>>', lambda event, label=field, name=key:
                       self.update_settings(lambda: self.quick_change(name, self.inputs[label].get())))
            self.entries[field] = entry
            editor.columnconfigure(column, weight=1)
        self.rx_only = tk.BooleanVar()
        self.experimental = tk.BooleanVar()
        self.allow_reorder = tk.BooleanVar()
        self.receive_toggle = ttk.Checkbutton(editor, text='Receive only', variable=self.rx_only,
                                              command=lambda: self.update_settings(self.quick_receive_only))
        self.receive_toggle.grid(row=0, column=5, sticky='s', padx=(0, 8))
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
        for key, label, value in (('bandwidth', 'Bandwidth', self.bandwidth), ('power', 'Power', self.power)):
            ttk.Label(options, text=label).pack(side='left', padx=(0, 6))
            button = ttk.Combobox(options, textvariable=value, values=ROW_CHOICES[key], width=9, state='readonly')
            button.pack(side='left', padx=(0, 15))
            button.bind('<<ComboboxSelected>>', lambda event, name=key, var=value:
                        self.update_settings(lambda: self.quick_change(name, var.get())))
            self.radio_editors.append(button)
        self.lockout_toggle = ttk.Checkbutton(options, text='Busy channel lockout',
                                             variable=self.busy_lockout, command=lambda: self.update_settings(
                                                 lambda: self.quick_change('busy_lockout',
                                                                           'On' if self.busy_lockout.get() else 'Off')))
        self.lockout_toggle.pack(side='left')

    def make_radio_settings(self):
        page = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(page, text='Scan')
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        scan = ttk.LabelFrame(page, text='Scan list', padding=10)
        scan.grid(row=0, column=0, sticky='nsew')
        scan.columnconfigure(0, weight=1)
        scan.rowconfigure(0, weight=1)
        self.scan_list = []
        members = ttk.Frame(scan)
        members.grid(row=0, column=0, columnspan=2, sticky='nsew')
        for column in range(3):
            members.columnconfigure(column, weight=1)
        for index in range(MAX_DRAFT_CHANNELS):
            selected = tk.BooleanVar()
            toggle = ttk.Checkbutton(members, variable=selected, command=self.change_scan)
            toggle.grid(row=index % 8, column=index // 8, sticky='w', padx=(0, 8), pady=2)
            self.scan_list.append((toggle, selected))
        self.scan_priority = tk.StringVar()
        ttk.Label(scan, text='Priority channel').grid(row=1, column=0, sticky='w', pady=(8, 0))
        self.priority_combo = ttk.Combobox(scan, textvariable=self.scan_priority, width=25)
        self.priority_combo.grid(row=1, column=1, sticky='ew', pady=(8, 0))
        self.priority_combo.bind('<<ComboboxSelected>>', self.change_scan)
        self.dual_priority = tk.BooleanVar()
        self.dual_toggle = ttk.Checkbutton(scan, text='Dual priority · second follows channel at scan start',
                                           variable=self.dual_priority, command=self.change_scan)
        self.dual_toggle.grid(row=2, column=1, sticky='w', pady=(5, 0))
        self.scan_button = tk.StringVar()
        ttk.Label(scan, text='Scan button').grid(row=3, column=0, sticky='w', pady=(6, 0))
        self.scan_combo = ttk.Combobox(scan, textvariable=self.scan_button, values=SCAN_BUTTONS, width=31)
        self.scan_combo.grid(row=3, column=1, sticky='ew', pady=(6, 0))
        self.scan_combo.bind('<<ComboboxSelected>>', self.change_scan)
        self.scan_issue = tk.StringVar()
        timing = ttk.LabelFrame(scan, text='Scan timing and talkback', padding=8)
        timing.grid(row=4, column=0, columnspan=2, sticky='ew', pady=(10, 0))
        self.scan_wait = tk.StringVar(), tk.StringVar()
        self.scan_wait_entries = []
        for column, (label, value) in enumerate(zip(('Hang time (s)', 'Priority sample (s)'), self.scan_wait)):
            ttk.Label(timing, text=label).grid(row=0, column=column * 2, padx=(0, 5))
            entry = ttk.Entry(timing, width=8, textvariable=value)
            entry.grid(row=0, column=column * 2 + 1, padx=(0, 14))
            self.bind_commit(entry, self.apply_scan_timing)
            self.scan_wait_entries.append(entry)
        self.scan_features = tk.BooleanVar(), tk.BooleanVar(), tk.BooleanVar()
        self.scan_feature_widgets = []
        for column, (label, value) in enumerate(zip(('Talkback', 'Active channel tone', 'Priority channel tone'),
                                                    self.scan_features)):
            toggle = ttk.Checkbutton(timing, text=label, variable=value,
                                     command=lambda: self.update_settings(self.apply_scan_timing))
            toggle.grid(row=1, column=column, columnspan=1, sticky='w', pady=(6, 0))
            self.scan_feature_widgets.append(toggle)
        ttk.Label(scan, textvariable=self.scan_issue, wraplength=340).grid(row=5, column=0, columnspan=2, sticky='w')
        buttons = ttk.Frame(self.tabs, padding=14)
        self.tabs.add(buttons, text='Buttons')
        self.buttons = []
        for index, letter in enumerate('ABC'):
            ttk.Label(buttons, text=f'Button {letter}').grid(row=index, column=0, sticky='w', padx=(0, 8), pady=5)
            combo = ttk.Combobox(buttons, width=20)
            combo.grid(row=index, column=1, sticky='ew', pady=5)
            combo.bind('<<ComboboxSelected>>', lambda event: self.update_settings(self.apply_buttons))
            self.buttons.append(combo)
        ttk.Label(buttons, text='Scan button behavior is configured on the Scan tab.').grid(
            row=3, column=0, columnspan=2, sticky='w', pady=(12, 0))

    def refresh_radio_settings(self):
        settings = None
        self.scan_issue.set('')
        if self.mobile:
            try:
                settings = self.mobile.scan_settings()
            except ValueError as exc:
                self.scan_issue.set(str(exc))
        labels = ['None']
        if settings is not None:
            labels.extend(f'{row.number:02d}  {row.alias or mhz(row.rx_hz)}'
                          for row in self.mobile.rows())
        for number, (toggle, value) in enumerate(self.scan_list, 1):
            if number < len(labels):
                toggle.grid()
                pinned = number == settings.priority
                toggle.configure(text=labels[number] + (' · Priority' if pinned else ''),
                                 state='disabled' if pinned or self.busy else 'normal')
                value.set(pinned or number in settings.members)
            else:
                toggle.grid_remove()
                value.set(False)
        self.priority_combo.configure(values=labels)
        self.scan_priority.set(labels[settings.priority or 0] if settings else '')
        self.dual_priority.set(settings is not None and settings.dual)
        self.scan_button.set(settings.button if settings else '')
        enabled = settings is not None and not self.busy
        for combo in (self.priority_combo, self.scan_combo):
            combo.configure(state='readonly' if enabled else 'disabled')
        self.dual_toggle.configure(state='normal' if enabled and settings.priority else 'disabled')
        timing = self.mobile.scan_timing() if settings else None
        for index, (entry, variable) in enumerate(zip(self.scan_wait_entries, self.scan_wait)):
            variable.set(time_text((timing.hang, timing.sample)[index]) if timing else '')
            entry.configure(state='normal' if enabled and (index == 0 or settings.priority) else 'disabled')
        for index, (toggle, variable) in enumerate(zip(self.scan_feature_widgets, self.scan_features)):
            variable.set((timing.talkback, timing.active_tone, timing.priority_tone)[index] if timing else False)
            toggle.configure(state='normal' if enabled and (index < 2 or settings.priority) else 'disabled')
        codes = self.mobile.button_codes() if self.mobile else (None,) * 3
        for combo, code in zip(self.buttons, codes):
            options = list(BUTTON_FUNCTIONS.values())
            if code is not None and code not in BUTTON_FUNCTIONS:
                options.append(button_name(code))
            combo.configure(values=options, state='readonly' if self.mobile and not self.busy else 'disabled')
            combo.set(button_name(code) if code is not None else '')

    def update_settings(self, change):
        if self.busy:
            return
        try:
            change()
        except (ValueError, OSError) as exc:
            self.refresh(self.selected())
            self.status.set(str(exc))

    def change_scan(self, event=None):
        self.update_settings(self.apply_scan)

    def apply_scan(self):
        self.require_mobile()
        previous = self.mobile.scan_settings()
        priority = self.priority_combo.current() or None
        members = tuple(number for number, (_, value) in enumerate(self.scan_list, 1)
                        if value.get() and number != previous.priority)
        self.mobile.set_scan(ScanSettings(members, priority, self.scan_button.get(),
                                          self.dual_priority.get() and priority is not None))
        self.refresh(self.selected())
        self.status.set('Scan settings updated in Studio.')

    def bind_commit(self, entry, action):
        for sequence in ('<Return>', '<FocusOut>'):
            entry.bind(sequence, lambda event: self.update_settings(action)
                       if entry.cget('state') != 'disabled' else None)

    def apply_scan_timing(self):
        self.require_mobile()
        prior = self.mobile.scan_timing()
        hang, sample = (variable.get() for variable in self.scan_wait)
        timing = ScanTiming(time_ticks(hang), time_ticks(sample) if sample else None,
                            *(item.get() for item in self.scan_features))
        if timing == prior:
            return
        self.mobile.set_scan_timing(timing)
        self.refresh(self.selected())
        self.status.set('Scan timing updated in Studio.')

    def apply_buttons(self):
        self.require_mobile()
        options = {name: code for code, name in BUTTON_FUNCTIONS.items()}
        self.mobile.set_buttons(tuple(options.get(combo.get(), original)
                                      for combo, original in zip(self.buttons, self.mobile.button_codes())))
        self.refresh(self.selected())
        self.status.set('Button assignments updated in Studio.')

    def make_accessories(self):
        tab = ttk.Frame(self.tabs)
        self.tabs.add(tab, text='Accessories')
        view = tk.Canvas(tab, highlightthickness=0, background=self.root.cget('background'))
        bar = ttk.Scrollbar(tab, orient='vertical', command=view.yview)
        bar.pack(side='right', fill='y')
        view.pack(side='left', fill='both', expand=True)
        view.configure(yscrollcommand=bar.set)
        page = ttk.Frame(view, padding=16)
        pane = view.create_window(0, 0, anchor='nw', window=page)
        page.bind('<Configure>', lambda event: view.configure(scrollregion=view.bbox('all')))
        view.bind('<Configure>', lambda event: view.itemconfigure(pane, width=event.width))
        self.accessory_view = view
        ttk.Label(page, text='Accessory package').grid(row=0, column=0, sticky='w', padx=(0, 12), pady=4)
        self.package_combo = ttk.Combobox(page, values=tuple(PACKAGE_CODES), width=26)
        self.package_combo.grid(row=0, column=1, sticky='w', pady=4)
        self.package_combo.bind('<<ComboboxSelected>>', lambda event: self.update_settings(self.apply_package))
        self.custom_mode = tk.StringVar()
        ttk.Label(page, textvariable=self.custom_mode).grid(row=0, column=2, sticky='w', padx=(12, 0))
        ttk.Label(page, text='RX audio output').grid(row=1, column=0, sticky='w', pady=4)
        self.rx_audio_combo = ttk.Combobox(page, values=AUDIO_OPTIONS, width=26)
        self.rx_audio_combo.grid(row=1, column=1, sticky='w', pady=4)
        self.rx_audio_combo.bind('<<ComboboxSelected>>', lambda event: self.update_settings(self.apply_rx_audio))
        self.accessory_delay = tk.StringVar()
        ttk.Label(page, text='Power-up delay (s)').grid(row=2, column=0, sticky='w', pady=7)
        self.delay_entry = ttk.Entry(page, width=12, textvariable=self.accessory_delay)
        self.delay_entry.grid(row=2, column=1, sticky='w', pady=7)
        self.bind_commit(self.delay_entry, self.apply_accessory_audio)
        self.accessory_options = tk.BooleanVar(), tk.BooleanVar()
        self.accessory_toggles = []
        for column, (label, variable) in enumerate(zip(('External microphone audio', 'TX flat audio after limiter'),
                                                       self.accessory_options), 1):
            widget = ttk.Checkbutton(page, text=label, variable=variable,
                                     command=lambda: self.update_settings(self.apply_accessory_audio))
            widget.grid(row=3, column=column, sticky='w', pady=6, padx=(0, 6))
            self.accessory_toggles.append(widget)
        pin_table = ttk.LabelFrame(page, text='Accessory connector pins', padding=8)
        pin_table.grid(row=4, column=0, columnspan=3, sticky='ew', pady=(10, 0))
        self.pin_widgets = {}
        for column, label in enumerate(('Pin', 'Direction', 'Function', 'Debounce', 'Active level')):
            ttk.Label(pin_table, text=label).grid(row=0, column=column, sticky='w', padx=(0, 6))
        for row, number in enumerate(PINS, 1):
            ttk.Label(pin_table, text=str(number)).grid(row=row, column=0, sticky='w', padx=(0, 6))
            direction = ttk.Combobox(pin_table, values=directions(number), width=9)
            function = ttk.Combobox(pin_table, width=27)
            debounce = ttk.Combobox(pin_table, values=('Off', 'On'), width=8)
            level = ttk.Combobox(pin_table, values=('Low', 'High'), width=8)
            for column, widget in enumerate((direction, function, debounce, level), 1):
                widget.grid(row=row, column=column, padx=(0, 8), pady=2, sticky='ew')
                widget.bind('<<ComboboxSelected>>', lambda event, pin=number, change_direction=column == 1:
                            self.update_settings(lambda: self.apply_pin(pin, change_direction)))
            self.pin_widgets[number] = direction, function, debounce, level

    def refresh_accessories(self):
        enabled = self.mobile is not None and not self.busy
        mode = accessory_mode(self.mobile.data) if self.mobile else None
        self.package_combo.set((mode or 'Unknown') if self.mobile else '')
        self.package_combo.configure(state='readonly' if enabled else 'disabled')
        self.custom_mode.set('Custom pin assignments' if self.mobile and self.mobile.data[0x52] & 0x80 else '')
        self.rx_audio_combo.set(AUDIO_OPTIONS[bool(self.mobile.data[0x46] & 2)] if self.mobile else '')
        self.rx_audio_combo.configure(state='readonly' if enabled else 'disabled')
        audio = self.mobile.accessory_audio() if self.mobile else None
        self.accessory_delay.set(time_text(audio.delay) if audio else '')
        self.delay_entry.configure(state='normal' if enabled else 'disabled')
        for index, (toggle, variable) in enumerate(zip(self.accessory_toggles, self.accessory_options)):
            variable.set((audio.external_mic, audio.post_limiter)[index] if audio else False)
            toggle.configure(state='normal' if enabled else 'disabled')
        pins = read_pins(self.mobile.data) if self.mobile else {}
        for number, (direction, function, debounce, level) in self.pin_widgets.items():
            settings = pins.get(number)
            direction.set(settings.direction if settings else '')
            function.set(settings.function if settings else '')
            debounce.set(('On' if settings.debounce else 'Off') if settings else '')
            level.set(('High' if settings.high else 'Low') if settings else '')
            pin_enabled = enabled and mode is not None
            direction.configure(state='readonly' if pin_enabled and len(directions(number)) > 1 else 'disabled')
            function.configure(values=functions(settings.direction) if settings else (),
                               state='readonly' if pin_enabled else 'disabled')
            debounce.configure(state='readonly' if pin_enabled and settings.direction == 'Input' else 'disabled')
            level.configure(state='readonly' if pin_enabled else 'disabled')

    def apply_package(self):
        self.require_mobile()
        mode = self.package_combo.get()
        store_pins(self.mobile.data, mode, package_pins(mode))
        self.refresh(self.selected())
        self.status.set(f'Loaded {mode} accessory defaults.')

    def apply_pin(self, number, change_direction):
        self.require_mobile()
        direction, function, debounce, level = (widget.get() for widget in self.pin_widgets[number])
        pins = read_pins(self.mobile.data)
        pins[number] = PinSetting(direction, 'Unassigned' if change_direction else function,
                                  not change_direction and direction == 'Input' and debounce == 'On', level == 'High')
        store_pins(self.mobile.data, accessory_mode(self.mobile.data), pins)
        self.refresh(self.selected())
        self.status.set(f'Pin {number} updated in Studio.')

    def apply_rx_audio(self):
        self.require_mobile()
        set_rx_audio(self.mobile.data, self.rx_audio_combo.current() == 1)
        self.refresh(self.selected())
        self.status.set('RX audio output updated in Studio.')

    def make_signalling(self):
        page = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(page, text='Signalling & Phone')
        page.columnconfigure(0, weight=1)
        page.columnconfigure(1, weight=1)
        page.rowconfigure(0, weight=1)
        self.signal_groups = {}
        for column, (name, editor) in enumerate((('Signalling systems', self.edit_dtmf),
                                                  ('Phone repertoire', self.edit_phone))):
            frame = ttk.LabelFrame(page, text=name, padding=8)
            frame.grid(row=0, column=column, sticky='nsew', padx=(0, 8))
            rows = tk.Listbox(frame, height=6, exportselection=False)
            rows.pack(fill='both', expand=True)
            actions = ttk.Frame(frame)
            actions.pack(fill='x', pady=(6, 0))
            buttons = []
            for symbol, function in (('Add…', lambda edit=editor: edit(None)),
                                      ('Edit…', lambda edit=editor, listing=rows: edit(self.list_index(listing))),
                                      ('Delete', lambda key=name, listing=rows: self.delete_signalling(key, self.list_index(listing)))):
                button = ttk.Button(actions, text=symbol, command=lambda action=function: self.run(action))
                button.pack(side='left', padx=(0, 4))
                buttons.append(button)
            rows.bind('<Double-1>', lambda event, edit=editor, listing=rows:
                      self.run(lambda: edit(self.list_index(listing))))
            self.signal_groups[name] = rows, buttons
        self.signal_status = tk.StringVar()
        ttk.Label(page, textvariable=self.signal_status, wraplength=680).grid(
            row=1, column=0, columnspan=2, sticky='w', pady=(6, 0))

    def list_index(self, listing):
        selection = listing.curselection()
        if not selection:
            raise ValueError('Select an entry.')
        return selection[0]

    def refresh_signalling(self):
        self.signal_status.set('')
        for name, (listing, buttons) in self.signal_groups.items():
            items, supported = (), False
            if self.mobile:
                try:
                    if name == 'Signalling systems':
                        records = self.mobile.system_records()
                        kinds = {DTMF_DEFAULT[0]: 'DTMF/Phone', GENERIC_HEADER: 'Generic · read only',
                                 QCII_HEADER: 'QCII · read only'}
                        items = tuple(kinds.get(record[0], 'Unrecognized system') for record in records)
                        self.mobile.dtmf_systems()
                    else:
                        entries = self.mobile.phone_entries()
                        items = tuple(f'{entry.digits}   ·   {entry.display}' for entry in entries)
                        if entries and (12 not in self.mobile.button_codes() or
                                        not any(channel.phone_system for channel in self.mobile.rows())):
                            self.signal_status.set('Phone repertoire requires a Phone Repertoire button and a channel assigned to DTMF/Phone.')
                except ValueError as exc:
                    self.signal_status.set(str(exc))
                else:
                    supported = True
            listing.delete(0, 'end')
            for number, item in enumerate(items, 1):
                listing.insert('end', f'{number}.  {item}')
            for index, button in enumerate(buttons):
                button.configure(state='normal' if supported and not self.busy and (items or index == 0) else 'disabled')

    def settings_dialog(self, title, update):
        window, frame = self.channel_dialog(title)
        issue = tk.StringVar()
        ttk.Label(frame, textvariable=issue, wraplength=350).grid(
            row=len(ROW_FIELDS) + 1, column=0, columnspan=2, sticky='w')

        def save():
            try:
                update()
            except ValueError as exc:
                issue.set(str(exc))
                return
            window.destroy()
            self.refresh(self.selected())

        ttk.Button(frame, text='Done', command=save).grid(row=len(ROW_FIELDS) + 2, column=1, sticky='e', pady=(12, 0))
        return frame

    def edit_dtmf(self, index):
        self.require_mobile()
        rows = list(self.mobile.dtmf_systems())
        settings = decode_dtmf(DTMF_DEFAULT) if index is None else rows[index]
        inputs, flags = [], []

        def update():
            access, deaccess, *timing = [value.get() for value in inputs]
            changed = DtmfSystem(access, deaccess, *(value.get() for value in flags),
                                 *(time_ticks(duration) for duration in timing))
            if index is None:
                self.mobile.set_dtmf_systems((*rows, changed))
            else:
                rows[index] = changed
                self.mobile.set_dtmf_systems(rows)

        frame = self.settings_dialog('DTMF/Phone system', update)
        for row, (label, value) in enumerate((('Access code', settings.access), ('Deaccess code', settings.deaccess),
                  ('Tone duration (s, 0 for continuous)', time_text(settings.duration)),
                  ('Tone interval (s)', time_text(settings.interval)), ('Pretime (s)', time_text(settings.pretime)),
                  ('Pause duration (s)', time_text(settings.pause)))):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=3)
            variable = tk.StringVar(value=value)
            ttk.Entry(frame, textvariable=variable).grid(row=row, column=1, sticky='ew', pady=3)
            inputs.append(variable)
        for row, (label, enabled) in enumerate((('Sidetone', settings.side_tone),
                ('Short sidetone', settings.short_side_tone), ('Auto monitor', settings.auto_monitor),
                ('Do not override busy channel lockout', settings.honor_lockout)), 6):
            variable = tk.BooleanVar(value=enabled)
            ttk.Checkbutton(frame, text=label, variable=variable).grid(row=row, column=0, columnspan=2, sticky='w')
            flags.append(variable)

    def edit_phone(self, index):
        self.require_mobile()
        rows = list(self.mobile.phone_entries())
        entry = PhoneEntry('', 'Phone entry') if index is None else rows[index]
        digits = tk.StringVar(value=entry.digits)
        display = tk.StringVar(value=entry.display)
        slots = tuple(f'{offset + 1}. {alias}'
                      for offset, alias in enumerate(self.mobile.alias_names()))

        def update():
            slot = aliases.current()
            changed = PhoneEntry(digits.get(), display.get(), slot if slot >= 0 else None)
            if index is None:
                self.mobile.set_phone_entries((*rows, changed))
            else:
                rows[index] = changed
                self.mobile.set_phone_entries(rows)

        frame = self.settings_dialog('Phone repertoire entry', update)
        ttk.Label(frame, text='Phone number').grid(row=0, column=0, sticky='w', padx=(0, 8), pady=4)
        ttk.Entry(frame, textvariable=digits).grid(row=0, column=1, sticky='ew')
        ttk.Label(frame, text='LCD display').grid(row=1, column=0, sticky='w', pady=4)
        choice = ttk.Combobox(frame, textvariable=display, values=('Phone entry', 'Phone number', 'Alias'), state='readonly')
        choice.grid(row=1, column=1, sticky='ew')
        ttk.Label(frame, text='Alias').grid(row=2, column=0, sticky='w', pady=4)
        aliases = ttk.Combobox(frame, values=slots, state='readonly' if entry.display == 'Alias' else 'disabled')
        aliases.grid(row=2, column=1, sticky='ew')
        if entry.alias_slot is not None:
            aliases.current(entry.alias_slot)
        choice.bind('<<ComboboxSelected>>', lambda event:
                    aliases.configure(state='readonly' if display.get() == 'Alias' else 'disabled'))

    def delete_signalling(self, name, index):
        if name == 'Signalling systems':
            self.mobile.delete_dtmf_system(index + 1)
        else:
            entries = self.mobile.phone_entries()
            self.mobile.set_phone_entries(entries[:index] + entries[index + 1:])
        self.refresh(self.selected())

    def apply_accessory_audio(self):
        self.require_mobile()
        settings = AccessoryAudio(time_ticks(self.accessory_delay.get()), *(v.get() for v in self.accessory_options))
        if settings != self.mobile.accessory_audio():
            self.mobile.set_accessory_audio(settings)
            self.refresh(self.selected())
            self.status.set('Accessory audio settings updated in Studio.')

    def make_general(self):
        page = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(page, text='General')
        self.identity = tk.StringVar()
        ttk.Label(page, textvariable=self.identity, font=('TkDefaultFont', 11, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w', pady=(0, 12))
        self.timeout = tk.StringVar()
        ttk.Label(page, text='Time-out timer (s, 0 disables)').grid(row=1, column=0, sticky='w', padx=(0, 8))
        self.timeout_entry = ttk.Entry(page, textvariable=self.timeout, width=10)
        self.timeout_entry.grid(row=1, column=1, sticky='w')
        self.bind_commit(self.timeout_entry, self.apply_general)
        self.general_options = tuple(tk.BooleanVar() for _ in range(5))
        self.general_widgets = []
        for row, (label, variable) in enumerate(zip(('Time-out rekey delay', 'AND/STD unmute and mute',
                'Talkaround carrier squelch', 'Amber display', 'Enable handset'), self.general_options), 2):
            widget = ttk.Checkbutton(page, text=label, variable=variable,
                                     command=lambda: self.update_settings(self.apply_general))
            widget.grid(row=row, column=0, sticky='w', pady=(7, 0))
            self.general_widgets.append(widget)

    def refresh_general(self):
        settings = self.mobile.general_settings() if self.mobile else None
        enabled = settings is not None and not self.busy
        serial = self.mobile.data[:10].decode('ascii', 'replace') if self.mobile else ''
        profile = self.mobile.profile if self.mobile else None
        band = 'UHF' if profile and profile.uhf else 'VHF'
        self.identity.set(f'{profile.model}   ·   Serial {serial}   ·   {band}' if settings else '')
        self.timeout.set(str(settings.timeout) if settings else '')
        self.timeout_entry.configure(state='normal' if enabled else 'disabled')
        for index, (widget, variable, field) in enumerate(zip(self.general_widgets, self.general_options,
                ('rekey_delay', 'standard_mute', 'talkaround_csq', 'amber_display', 'handset'))):
            variable.set(getattr(settings, field) if settings else False)
            widget.configure(state='normal' if enabled and (index != 2 or self.mobile.talk_enabled) else 'disabled')

    def apply_general(self):
        self.require_mobile()
        try:
            timeout = int(self.timeout.get())
        except ValueError:
            raise ValueError('Enter a time-out timer from 0 to 255 seconds.') from None
        settings = GeneralSettings(timeout, *(option.get() for option in self.general_options))
        if settings != self.mobile.general_settings():
            self.mobile.set_general(settings)
            self.refresh(self.selected())
            self.status.set('General radio settings updated in Studio.')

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
        self.quick_number = number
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
        column = self.table.identify_column(event.x)
        if row and self.ls_editable and not self.busy and int(row) <= self.archive.count:
            self.table.selection_set(row)
            self.run(self.open_channel)
            return 'break'
        if not row or not column or not self.mobile or self.busy:
            return
        index = int(column[1:]) - 2
        if not 0 <= index < 7:
            self.table.selection_set(row)
            self.run(self.open_channel)
            return 'break'
        field = ROW_FIELDS[index]
        self.close_cell_editor()
        x, y, width, height = self.table.bbox(row, column)
        editor = self.make_field(self.table, field, channel_text(self.mobile.channel(int(row)), field))
        self.cell_editor = editor
        editor.place(x=x, y=y, width=width, height=height)
        editor.focus_set()
        editor.selection_range(0, 'end')

        def commit(event=None):
            if self.cell_editor is editor:
                text = editor.get()
                self.close_cell_editor()
                self.update_settings(lambda: self.apply_cells(((int(row), {field: text}),)))
            return 'break'

        editor.bind('<Return>', commit)
        editor.bind('<<ComboboxSelected>>', commit)
        editor.bind('<Escape>', lambda event: self.close_cell_editor())
        if not isinstance(editor, ttk.Combobox):
            editor.bind('<FocusOut>', commit)
        return 'break'

    def close_cell_editor(self):
        if self.cell_editor is not None:
            editor, self.cell_editor = self.cell_editor, None
            editor.destroy()

    def make_field(self, parent, field, value):
        if field == 'phone_system':
            try:
                systems = self.mobile.dtmf_systems()
            except ValueError:
                systems = ()
            widget = ttk.Combobox(parent, values=PHONE_SYSTEM_NAMES[:len(systems) + 1],
                                  state='readonly' if systems else 'disabled')
            widget.set(value)
        elif field in ROW_CHOICES:
            widget = ttk.Combobox(parent, values=ROW_CHOICES[field],
                                  state='normal' if field.endswith('_tone') else 'readonly')
            widget.set(value)
            if field == 'receiver' and 10 in self.mobile.button_codes():
                widget.configure(state='disabled')
        else:
            widget = ttk.Entry(parent)
            widget.insert(0, value)
        return widget

    def apply_cells(self, changes):
        self.require_mobile()
        candidate = MobileCodeplug(Archive.load(self.mobile.export()))
        for number, values in changes:
            candidate.set_channel(number, experimental_rx=self.experimental.get(),
                                  **{field: channel_value(field, value) for field, value in values.items()})
        self.mobile.data[:] = candidate.data
        self.refresh(self.selected())
        self.status.set(f'Updated {len(changes)} channel(s).')

    def channel_dialog(self, title):
        window = tk.Toplevel(self.root)
        window.title(title)
        window.transient(self.root)
        window.grab_set()
        frame = ttk.Frame(window, padding=15)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(1, weight=1)
        ttk.Button(frame, text='Cancel', command=window.destroy).grid(row=len(ROW_FIELDS) + 2, column=0,
                                                                    sticky='w', pady=(12, 0))
        window.bind('<Escape>', lambda event: window.destroy())
        return window, frame

    def finish_channel_dialog(self, window, frame, changes):
        warning = tk.StringVar()
        ttk.Label(frame, textvariable=warning, wraplength=360).grid(row=len(ROW_FIELDS) + 1, column=0,
                                                                  columnspan=2, sticky='w')

        def accept():
            try:
                self.apply_cells(changes())
            except ValueError as exc:
                warning.set(str(exc))
            else:
                window.destroy()

        ttk.Button(frame, text='Done', command=accept).grid(row=len(ROW_FIELDS) + 2, column=1,
                                                           sticky='e', pady=(12, 0))

    def open_channel(self):
        number = self.selected()
        if number is None:
            return
        if self.ls_editable:
            if number <= self.archive.count:
                self.edit_ls_channel(number)
            return
        self.require_mobile()
        channel = self.mobile.channel(number)
        window, frame = self.channel_dialog(f'Channel {number}')
        editors = {}
        for row, (field, text) in enumerate(zip(ROW_FIELDS, ROW_LABELS)):
            ttk.Label(frame, text=text).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=4)
            editor = self.make_field(frame, field, channel_text(channel, field))
            editor.grid(row=row, column=1, sticky='ew', pady=4)
            editors[field] = editor
        if 10 in self.mobile.button_codes():
            editors['receiver'].configure(state='disabled')
        ttk.Label(frame, text='Leave TX frequency blank for receive-only operation.').grid(
            row=len(ROW_FIELDS), column=0, columnspan=2, sticky='w', pady=(8, 4))
        self.finish_channel_dialog(window, frame, lambda: ((number, {field: editor.get()
                                                                    for field, editor in editors.items()}),))

    def edit_ls_channel(self, number):
        channel = conventional_channel(self.archive, number)
        editors = {}
        flags = {field: tk.BooleanVar(value=getattr(channel, field))
                 for field in ('busy_lockout', 'xpand', 'scan_reply')}

        def update():
            values = {field: channel_value(field, widget.get()) for field, widget in editors.items()}
            set_conventional_channel(self.archive, number, **values,
                                     **{field: variable.get() for field, variable in flags.items()})
            self.uhf_preview = preview_uhf_mobile(self.archive)
            self.status.set(f'Conventional channel {number} updated in Studio.')

        frame = self.settings_dialog(f'Conventional channel {number}', update)
        for row, (field, label) in enumerate((('rx_hz', 'RX (MHz)'), ('tx_hz', 'TX (MHz)'),
                                             ('rx_tone', 'RX tone'), ('tx_tone', 'TX tone'),
                                             ('bandwidth', 'Channel spacing'))):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=4)
            editor = self.make_field(frame, field, channel_text(channel, field))
            editor.grid(row=row, column=1, sticky='ew', pady=4)
            editors[field] = editor
            if field.endswith('_tone'):
                editor.configure(values=LS_TONE_OPTIONS)
        for row, (field, label) in enumerate((('busy_lockout', 'Busy channel lockout'), ('scan_reply', 'Scan reply')),
                                             len(editors)):
            ttk.Checkbutton(frame, text=label, variable=flags[field]).grid(row=row, column=0, sticky='w')
        xpand = ttk.Checkbutton(frame, text='X-Pand', variable=flags['xpand'])
        xpand.grid(row=len(editors) + 2, column=0, sticky='w')

        def spacing_changed(event=None):
            narrow = editors['bandwidth'].get() == 'Narrow'
            xpand.configure(state='disabled' if narrow else 'normal')

        editors['bandwidth'].bind('<<ComboboxSelected>>', spacing_changed)
        spacing_changed()

        def update_tx_tone(event=None):
            editors['tx_tone'].configure(state='normal' if editors['tx_hz'].get().strip() else 'disabled')

        editors['tx_hz'].bind('<KeyRelease>', update_tx_tone)
        update_tx_tone()
        ttk.Label(frame, text='Leave TX frequency blank for receive-only operation.').grid(
            row=len(editors) + 3, column=0, columnspan=2, sticky='w', pady=(8, 4))

    def bulk_edit(self):
        selected = tuple(map(int, self.table.selection()))
        if len(selected) < 2:
            return
        window, frame = self.channel_dialog(f'Edit {len(selected)} channels')
        field = ttk.Combobox(frame, values=ROW_LABELS, state='readonly')
        field.grid(row=0, column=0, padx=(0, 8))
        field.current(5)
        cell = self.make_field(frame, 'bandwidth', 'Wide')
        cell.grid(row=0, column=1, sticky='ew')

        def select(event):
            nonlocal cell
            key = ROW_FIELDS[field.current()]
            cell.destroy()
            cell = self.make_field(frame, key, channel_text(self.mobile.channel(selected[0]), key))
            cell.grid(row=0, column=1, sticky='ew')

        field.bind('<<ComboboxSelected>>', select)
        self.finish_channel_dialog(window, frame, lambda: tuple((row, {ROW_FIELDS[field.current()]: cell.get()})
                                                                 for row in selected))

    def channel_clipboard(self, action):
        self.update_settings(action)
        return 'break'

    def copy_rows(self):
        self.require_mobile()
        rows = sorted(map(int, self.table.selection()))
        if not rows:
            return
        output = io.StringIO(newline='')
        writer = csv.writer(output, delimiter='\t')
        writer.writerow(ROW_LABELS)
        for number in rows:
            channel = self.mobile.channel(number)
            writer.writerow([channel_text(channel, field) for field in ROW_FIELDS])
        self.root.clipboard_clear()
        self.root.clipboard_append(output.getvalue())
        self.status.set(f'Copied {len(rows)} channel(s).')

    def paste_rows(self):
        self.require_mobile()
        number = self.selected()
        if number is None:
            return
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            raise ValueError('The clipboard contains no text.') from None
        rows = list(csv.reader(io.StringIO(text, newline=''), delimiter='\t'))
        if not rows or tuple(rows.pop(0)) != ROW_LABELS or not rows:
            raise ValueError('Paste channel rows copied from Studio or use CSV import.')
        if number + len(rows) - 1 > self.mobile.count or any(len(row) != len(ROW_FIELDS) for row in rows):
            raise ValueError('Pasted rows must fit the current channel list and match its columns.')
        self.apply_cells(tuple((number + index, dict(zip(ROW_FIELDS, row))) for index, row in enumerate(rows)))

    def selected(self):
        selection = self.table.selection()
        focus = self.table.focus()
        return int(focus if focus in selection else selection[0]) if selection else None

    def update_editor(self):
        enabled = bool(self.mobile and self.selected() and not self.busy)
        for name, widget in self.entries.items():
            widget.configure(state='normal' if enabled and
                             (name != 'TX (MHz)' or not self.rx_only.get()) else 'disabled')
        for editor in self.radio_editors:
            editor.configure(state='readonly' if enabled else 'disabled')
        for button in (self.receive_toggle, self.lockout_toggle):
            button.configure(state='normal' if enabled else 'disabled')
        self.experimental_toggle.configure(state='normal' if enabled and not self.mobile.profile.uhf else 'disabled')
        selected = self.selected()
        count = self.mobile.count if self.mobile else 0
        can_add = self.mobile and count < self.mobile.draft_capacity
        available = {
            'Insert below': can_add, 'Duplicate': can_add,
            'Delete': count > 1, 'Move up': selected is not None and selected > 1,
            'Move down': selected is not None and selected < count,
            'Edit channel…': selected is not None, 'Bulk edit…': len(self.table.selection()) > 1,
        }
        for label, button in self.channel_actions.items():
            ls_edit = (label == 'Edit channel…' and self.ls_editable and selected is not None
                       and selected <= self.archive.count and not self.busy)
            button.configure(state='normal' if ls_edit or enabled and available[label] else 'disabled')

    def refresh(self, selected=None):
        self.close_cell_editor()
        self.table.delete(*self.table.get_children())
        if self.mobile:
            for row in self.mobile.rows():
                values = (row.number, row.alias, mhz(row.rx_hz), mhz(row.tx_hz), row.rx_tone, row.tx_tone,
                          row.bandwidth, row.power,
                          'Experimental RX' if row.experimental_rx else
                          'Receive only' if row.tx_hz is None else 'RX/TX')
                self.table.insert('', 'end', iid=str(row.number), values=values,
                                  tags=('alternate',) if row.number % 2 == 0 else ())
            target = self.save_path or self.path
            source = target.name if target else 'Untitled copy'
            profile = self.mobile.profile
            band = 'UHF' if profile.uhf else 'VHF'
            lower, upper = (hz // 1_000_000 for hz in profile.band)
            self.summary.set(f'{source}   ·   {profile.model}   ·   {band} {lower}–{upper} MHz   ·   '
                             f'{self.mobile.count} programmed channels')
        elif self.archive:
            for number, receive, transmit in self.uhf_preview:
                channel = (conventional_channel(self.archive, number)
                           if self.archive.ls and number <= self.archive.count else None)
                mode = 'Conventional' if channel else 'LTR pair' if self.archive.ls else 'Read only'
                self.table.insert('', 'end', iid=str(number), values=(
                    number, channel.alias if channel else '', mhz(receive), mhz(transmit),
                    channel.rx_tone if channel else '', channel.tx_tone if channel else '',
                    channel.bandwidth if channel else '', '', mode))
            band = f'{self.archive.band_hint}   ·   ' if self.archive.band_hint else ''
            mode = 'Offline LS editing' if self.ls_editable else 'Read only'
            self.summary.set(f'{self.path.name}   ·   {self.archive.model or "Unidentified"}   ·   '
                             f'{band}{mode}')
            if self.layout_issue:
                self.status.set(self.layout_issue)
        self.refresh_accessories()
        self.refresh_signalling()
        self.refresh_general()
        self.refresh_radio_settings()
        for label, (button, needs_document) in self.toolbar.items():
            enabled = not self.busy and (not needs_document or self.mobile is not None)
            if label == 'Write radio' and self.mobile and self.mobile.profile.uhf:
                enabled = False
            if label == 'Save' and self.ls_editable and not self.busy:
                enabled = True
            button.configure(state='normal' if enabled else 'disabled')
        if self.table.exists(str(selected)):
            self.table.selection_set(str(selected))
            self.table.focus(str(selected))
            self.table.see(str(selected))
        self.select_row()
        self.root.title(f'{"• " if self.dirty() else ""}{TITLE}')

    def require_mobile(self):
        if not self.mobile:
            raise ValueError('Open a supported M1225 codeplug first.')

    @property
    def ls_editable(self):
        return bool(self.archive and self.archive.ls and self.uhf_preview)

    def change_rows(self, action):
        self.require_mobile()
        number = self.selected()
        if number is None:
            return
        if action == 'Insert below':
            selected = self.mobile.insert_channel(number + 1, number)
            self.layout.append(('insert', number + 1, number))
        elif action == 'Duplicate':
            selected = self.mobile.duplicate_channel(number)
            self.layout.append(('duplicate', number))
        elif action == 'Delete':
            selected = self.mobile.delete_channel(number)
            self.layout.append(('delete', number))
        else:
            selected = self.mobile.move_channel(number, number - 1 if action == 'Move up' else number + 1)
            self.layout.append(('move', number, selected))
        self.refresh(selected)
        self.status.set('Channel layout updated in Studio.')

    def quick_change(self, field, text):
        if not self.quick_number or not self.mobile:
            return
        channel = self.mobile.channel(self.quick_number)
        value = channel_value(field, text)
        if value != getattr(channel, field):
            self.mobile.set_channel(self.quick_number, experimental_rx=self.experimental.get(), **{field: value})
            self.refresh(self.selected())
            self.status.set(f'Channel {channel.number} updated in Studio.')

    def quick_receive_only(self):
        if not self.quick_number or not self.mobile:
            return
        channel = self.mobile.channel(self.quick_number)
        if not self.rx_only.get() and channel.experimental_rx:
            raise ValueError('Experimental channels must remain receive-only.')
        self.quick_change('tx_hz', '' if self.rx_only.get() else mhz(channel.rx_hz))

    def open_path(self, path, *, new=False):
        self.open_codeplug(path, path.read_bytes(), new=new)

    def open_codeplug(self, path, data, *, new=False, live=False):
        archive = Archive.load(data)
        preview = ()
        try:
            mobile, issue = open_mobile(archive), ''
        except ValueError as exc:
            mobile, issue = None, str(exc)
        if mobile is None:
            try:
                preview = preview_uhf_mobile(archive)
            except ValueError as exc:
                if archive.ls:
                    issue = str(exc)
        if new and mobile is None and not (archive.ls and preview):
            raise ValueError('Choose a supported M1225 codeplug as the template.')
        self.archive, self.mobile, self.path = archive, mobile, path
        self.uhf_preview = preview
        self.radio_baseline = archive.baseline
        self.live_session = live
        self.layout.clear()
        self.saved_layout = ()
        self.layout_issue = issue
        self.experimental.set(False)
        self.allow_reorder.set(False)
        self.save_path = None
        self.saved = b'' if new else bytes(archive.data)
        self.status.set('New editable copy created from template.' if new else
                        'UHF archive editing is available. Physical writing awaits hardware verification.'
                        if mobile and mobile.profile.uhf else 'Codeplug opened.')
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
        if not self.ls_editable:
            self.require_mobile()
        if self.save_path:
            self.save_to(self.save_path)
        else:
            self.save_as()

    def save_as(self):
        if not self.ls_editable:
            self.require_mobile()
        suffix = '.bin' if self.archive.native else '.arc'
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension=suffix,
                                           initialfile=f'{self.path.stem}-edited{suffix}')
        if name:
            self.save_to(Path(name).resolve())

    def save_to(self, path):
        if not self.ls_editable:
            self.require_mobile()
        if path == self.path or (path.exists() and path.samefile(self.path)):
            raise ValueError('Choose a new path to preserve the source codeplug.')
        if self.archive.native != (path.suffix.lower() == '.bin'):
            raise ValueError('Use .bin for native backups and .arc or .450 for encrypted archives.')
        atomic_save(path, self.archive.serialize() if self.ls_editable else self.mobile.export())
        self.saved = bytes(self.archive.data)
        self.saved_layout = tuple(self.layout)
        self.save_path = path
        self.refresh(self.selected())
        self.status.set(f'Saved {path.name}')

    def export_rss(self):
        if not self.ls_editable:
            self.require_mobile()
        suffix = '.arc' if self.ls_editable else '.450'
        name = filedialog.asksaveasfilename(parent=self.root, defaultextension=suffix,
                                            filetypes=[('Motorola mobile archive', f'*{suffix}')],
                                            initialfile=f'{self.path.stem[:8]}{suffix}')
        if not name:
            return
        path = Path(name).resolve()
        if path.suffix.lower() != suffix:
            raise ValueError(f'Use the {suffix} Motorola mobile archive extension.')
        if path in (self.path, self.save_path) or (path.exists() and path.samefile(self.path)):
            raise ValueError('Choose a new path to preserve the source codeplug.')
        if self.ls_editable:
            output = (self.archive.serialize() if self.archive.encrypted else
                      build_rss_archive(self.archive.data, self.archive.model))
        else:
            output = self.mobile.export_rss()
        atomic_save(path, output)
        self.status.set(f'Exported encrypted Motorola archive {path.name}.')

    def revert(self):
        if self.archive and self.dirty() and self.discard_ok():
            self.archive.data[:] = self.saved or self.archive.baseline
            if self.archive.ls:
                self.uhf_preview = preview_uhf_mobile(self.archive)
            self.saved = bytes(self.archive.data)
            self.layout[:] = self.saved_layout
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
            source = self.archive
            if self.mobile:
                source = Archive.load(self.mobile.export())
            elif self.ls_editable:
                source = Archive.load(self.archive.serialize())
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

        def worker(confirm):
            with native_write.open_port(device) as port:
                data = native_read.download_codeplug(port)
            return native_write.save_unique(Path.home(), 'native-read', data), data

        def done(result):
            path, data = result
            try:
                self.open_codeplug(path, data, live=True)
            except ValueError as exc:
                raise ValueError(f'{exc} Raw backup saved to {path}.') from exc
            if not self.layout_issue:
                self.status.set(f'Read complete. Backup saved to {path.name}.')

        self.session('Read radio', worker, done)

    def write_radio(self):
        self.require_mobile()
        if self.mobile.profile.uhf:
            raise ValueError('UHF radio programming requires hardware verification. Archive editing is available.')
        device = native_write.choose_port(self.port)
        baseline, edited = self.radio_baseline, bytes(self.mobile.data)
        experimental = self.experimental.get()
        allow_reorder = self.allow_reorder.get()
        live_session = self.live_session
        layout = tuple(self.layout)

        def worker(confirm):
            plan = prepare_write(device, baseline, edited, Path.home(), require_current=live_session,
                                 experimental_rx=experimental, allow_reorder=allow_reorder, layout=layout)
            if not plan.changes:
                report('Radio already has the requested configuration.')
                return None
            return plan.target if program(plan, Path.home(), confirm) else None

        def done(verified_target):
            if verified_target is not None:
                self.radio_baseline = verified_target
                self.live_session = True
                self.layout.clear()
                self.saved_layout = ()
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
        self.refresh_accessories()
        self.refresh_signalling()
        self.refresh_general()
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
                        log_line('Waiting seven seconds for the radio to restart before verification.')
                        window.after(7000, lambda result=response: result.put(True))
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
        ttk.Label(frame, text='Keep the same radio connected until independent verification finishes.').pack(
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
