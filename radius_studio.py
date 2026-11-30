# SPDX-License-Identifier: GPL-3.0-only
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import csv, glob, os, sys, datetime, subprocess, threading, queue
from radius_core import Archive, mhz_to_hz, compare_archives

class App:
    def __init__(self, root, *, archive_only=False):
        self.root=root; self.archive=None; self.path=None; self.band=tk.StringVar(value=''); self.status=tk.StringVar(value='Open an original RSS archive or training file to begin.'); self.confirm=tk.BooleanVar(value=False); self.busy=False; self.events=queue.Queue(); self.read_window=None
        root.title('Radius 1225 Studio — experimental 0.4'); root.geometry('1100x660'); root.minsize(760,500)
        frame=ttk.Frame(root,padding=16); frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='RADIUS 1225 STUDIO',font=('TkDefaultFont',19,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Native M1225 reader + experimental accessory programmer').pack(anchor='w',pady=(2,12))
        bar=ttk.Frame(frame); bar.pack(fill='x',pady=4)
        self.buttons={}
        for name,cmd in [('Read radio',self.start_read),('Write accessories',self.start_write),('Open archive',self.open),('Export test copy',self.save),('Export CSV',self.export_csv),('Byte differences',self.show_diff),('Compare archive',self.compare),('USB ports',self.ports)]:
            if archive_only and name in ('Read radio', 'Write accessories'):
                continue
            btn=ttk.Button(bar,text=name,command=cmd); btn.pack(side='left',padx=(0,5)); self.buttons[name]=btn
        prof=ttk.Frame(frame); prof.pack(fill='x',pady=7)
        ttk.Label(prof,text='Radio band:').pack(side='left'); combo=ttk.Combobox(prof,textvariable=self.band,values=('VHF','UHF'),state='readonly',width=9); combo.pack(side='left',padx=6); combo.bind('<<ComboboxSelected>>',self.change_band)
        ttk.Label(prof,text='Band hint from model number, when available; frequency decoding is experimental.').pack(side='left',padx=8)
        self.tree=ttk.Treeview(frame,columns=('ch','alias','rx','filter','check','raw'),show='headings',selectmode='browse')
        for key,heading,w in [('ch','Channel',75),('alias','Channel name / alias',150),('rx','RX frequency (MHz)',175),('filter','RX filter',150),('check','Profile sanity',145),('raw','Raw record (hex)',340)]: self.tree.heading(key,text=heading); self.tree.column(key,width=w,anchor='center')
        self.tree.pack(fill='both',expand=True,pady=6); self.tree.bind('<<TreeviewSelect>>',self.select)
        self.editor=ttk.LabelFrame(frame,text='Experimental RX editor',padding=8); self.editor.pack(fill='x',pady=4)
        ttk.Checkbutton(self.editor,text='I compared these displayed frequencies to the original RSS archive.',variable=self.confirm).pack(anchor='w')
        r=ttk.Frame(self.editor); r.pack(fill='x',pady=5); self.freq=tk.StringVar(); self.filter=tk.StringVar(value='Unchanged')
        ttk.Label(r,text='RX MHz').pack(side='left'); ttk.Entry(r,textvariable=self.freq,width=15).pack(side='left',padx=5)
        ttk.Label(r,text='Filter').pack(side='left',padx=(10,0)); ttk.Combobox(r,textvariable=self.filter,values=('Unchanged','LO','MED','HI'),state='readonly',width=12).pack(side='left',padx=5)
        ttk.Button(r,text='Apply to selected',command=self.edit).pack(side='left',padx=5); ttk.Button(r,text='Revert all edits',command=self.revert).pack(side='left',padx=5)
        ttk.Label(frame,textvariable=self.status,wraplength=1020).pack(anchor='w',pady=5)
        self.active_band=''
        root.protocol('WM_DELETE_WINDOW',self.close)
        self.update_controls()
    def update_controls(self):
        enabled=bool(not self.busy and self.archive and self.archive.can_edit)
        for widget in self.editor.winfo_children():
            for child in ([widget] if not isinstance(widget,ttk.Frame) else widget.winfo_children()):
                if isinstance(child,(ttk.Button,ttk.Entry,ttk.Checkbutton,ttk.Combobox)):
                    child.state(['!disabled'] if enabled else ['disabled'])
        for name,button in self.buttons.items():
            button.state(['disabled'] if self.busy or (name=='Export test copy' and not enabled) else ['!disabled'])
    def safe(self,fn):
        try: fn()
        except Exception as exc: messagebox.showerror('Radius 1225 Studio',str(exc))
    def open(self):
        if self.archive and self.archive.changes() and not messagebox.askyesno('Discard edits?','Open a new file and discard unsaved edits?'): return
        p=filedialog.askopenfilename(filetypes=[('RSS archives','*.arc'),('Native backups','*.bin'),('All files','*')]);
        if not p: return
        def action():
            a=Archive.load(Path(p).read_bytes()); self.archive=a; self.path=Path(p).resolve(); self.band.set(a.band_hint); self.active_band=a.band_hint; self.confirm.set(False); self.refresh()
        self.safe(action)
    def change_band(self,event=None):
        if self.busy:
            self.band.set(self.active_band); return
        if self.archive and self.archive.changes():
            if not messagebox.askyesno('Change band?','Changing bands will discard all edits. Continue?'):
                self.band.set(self.active_band); return
            self.archive.revert()
        self.active_band=self.band.get(); self.confirm.set(False); self.refresh()
    def refresh(self):
        self.tree.delete(*self.tree.get_children()); self.freq.set(''); self.filter.set('Unchanged'); self.update_controls()
        if not self.archive: return
        a=self.archive; band=self.band.get(); label=f'{self.path.name} | {a.model or "Unknown model"} | {a.family} | {a.count} records × {a.stride} bytes | checksums valid | '+('encrypted input' if a.encrypted else 'plaintext input')
        if a.native: label+=' | Native block: model/band trailer absent; compare with original RSS archive.'
        if not a.can_edit:
            for ch in range(1,a.count+1):
                raw=a.raw_record(ch); alias=f'{raw[0]:02X}'
                if a.stride==15 and a.count==19 and bytes(a.data[0x0a:0x10])==bytes.fromhex('0c0231111502'):
                    name=bytes(a.data[0x18f+8*(ch-1):0x18f+8*ch]); alias=name.decode('ascii').strip() if all(32<=x<=126 for x in name) else alias
                self.tree.insert('', 'end',iid=str(ch),values=(ch,alias,'Unverified','—','Read-only',raw.hex(' ').upper()))
            label+=' | Frequency fields or layout not verified. Edits and test archive export disabled.'
        elif band:
            for row in a.rows(band): self.tree.insert('', 'end',iid=str(row['channel']),values=(row['channel'],row['alias'],f"{row['hz']/1e6:.6f}",row['filter'],'Plausible' if row['plausible'] else 'CHECK PROFILE',a.raw_record(row['channel']).hex(' ').upper()))
            label+=f' | {len(a.changes())} edited bytes'
        else: label+=' | Select the correct band.'
        self.status.set(label)
    def select(self,event=None):
        sel=self.tree.selection()
        if sel and self.archive and self.archive.can_edit and self.band.get():
            row=self.archive.get(int(sel[0]),self.band.get()); self.freq.set(f"{row['hz']/1e6:.6f}"); self.filter.set('Unchanged')
    def edit(self):
        def action():
            if not self.archive or not self.archive.can_edit: raise ValueError('This archive is read-only.')
            if not self.confirm.get(): raise ValueError('Compare the decoded frequencies with the original RSS first.')
            sel=self.tree.selection()
            if not sel: raise ValueError('Select a channel.')
            f=self.filter.get(); self.archive.set(int(sel[0]),self.band.get(),mhz_to_hz(self.freq.get()),None if f=='Unchanged' else f); self.refresh(); self.tree.selection_set(sel[0])
        self.safe(action)
    def revert(self):
        if self.busy: return
        if self.archive: self.archive.revert(); self.refresh()
    def destination(self,ext,default):
        p=filedialog.asksaveasfilename(initialfile=default,defaultextension=ext)
        if not p: return None
        p=Path(p).resolve()
        if p.exists(): raise ValueError('Choose a new filename. Existing files are never overwritten.')
        if p==self.path: raise ValueError('Original file is protected.')
        return p
    def save(self):
        def action():
            if self.archive and not self.archive.can_edit: raise ValueError('Test archive export is disabled for this model.')
            if not self.archive or not self.band.get() or not self.confirm.get(): raise ValueError('Open, select a band, and verify the decoded frequencies first.')
            if not all(r['plausible'] for r in self.archive.rows(self.band.get())): raise ValueError('Profile sanity check failed.')
            if not messagebox.askyesno('Experimental export','This is an unverified archive copy. Do not write it to a radio. Open in the original RSS for comparison only. Continue?'): return
            p=self.destination('.arc',self.path.stem+'-TEST.arc')
            if p:
                with p.open('xb') as f: f.write(self.archive.export())
                messagebox.showinfo('Exported',str(p))
        self.safe(action)
    def export_csv(self):
        def action():
            if not self.archive: raise ValueError('Open an archive first.')
            a=self.archive; band=self.band.get()
            p=self.destination('.csv',self.path.stem+'-channels.csv')
            if p:
                with p.open('x',newline='',encoding='utf-8') as f:
                    w=csv.writer(f); w.writerow(('channel','raw_alias_hex','rx_mhz','rx_filter','plausible','experimental_profile','raw_record_hex','model','layout_bytes'))
                    for ch in range(1,a.count+1):
                        raw=a.raw_record(ch)
                        r=a.get(ch,band) if a.can_edit and band else None
                        w.writerow((ch,f'{raw[0]:02X}',f"{r['hz']/1e6:.6f}" if r else '',r['filter'] if r else '',r['plausible'] if r else '',band,raw.hex(' ').upper(),a.model,a.stride))
        self.safe(action)
    def compare(self):
        if not self.archive: return
        p=filedialog.askopenfilename(title='Select another unmodified RSS archive from the same radio')
        if not p: return
        def action():
            other=Archive.load(Path(p).read_bytes()); differences=compare_archives(self.archive,other)
            window=tk.Toplevel(self.root); window.title('Normalized archive comparison'); window.geometry('680x520')
            ttk.Label(window,text=f'{len(differences)} differences in first 640 bytes; original inputs only.').pack(padx=10,pady=8)
            txt=tk.Text(window,wrap='none'); txt.pack(fill='both',expand=True,padx=10,pady=5)
            txt.insert('end','Offset    Original → Comparison\n'+ '\n'.join(f'0x{i:04X}    {x:02X} → {y:02X}' for i,x,y in differences)); txt.configure(state='disabled')
        self.safe(action)
    def show_diff(self):
        if not self.archive: return
        changes=self.archive.changes(); lines=['Offset   Original normalized → Edited']+[f'0x{i:04X}   {x:02X} → {y:02X}' for i,x,y in changes]
        if not changes: lines.append('No edits.')
        if self.archive.encrypted: lines.append('Archive decryption and header normalization are excluded from this edit diff.')
        messagebox.showinfo('Byte differences','\n'.join(lines[:200]))
    def close(self):
        if self.busy:
            messagebox.showwarning('Radio operation in progress','Allow the current operation to finish before closing Studio.'); return
        self.root.destroy()
    def start_read(self):
        if self.busy: return
        try:
            from serial.tools import list_ports
        except ImportError:
            messagebox.showerror('Missing pyserial','Ubuntu: sudo apt install python3-serial\nWindows: py -3 -m pip install pyserial'); return
        try:
            matches=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x067b,0x2303)]
        except Exception as exc:
            messagebox.showerror('Port detection failed',str(exc)); return
        if len(matches)!=1:
            messagebox.showerror('Programming cable',f'Expected exactly one Prolific 067B:2303 cable. Found {matches}. Connect the tested cable and try again.'); return
        if not messagebox.askyesno('Read-only M1225 session',f'Cable: {matches[0]}\n\nUse the same backed-up VHF M1225 tested with the native reader. Shut down the RSS VM, power-cycle the radio, and keep the cable connected. No codeplug write commands are implemented.\n\nProceed?'): return
        if self.archive and self.archive.changes() and not messagebox.askyesno('Discard edits?','A successful read will replace the current view and discard unsaved edits. Continue?'): return
        path=Path.home()/('M1225-native-read-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.bin')
        self.busy=True; self.update_controls(); self.status.set('Reading radio. Do not disconnect the cable or turn off the radio.')
        win=tk.Toplevel(self.root); self.read_window=win; win.title('Native M1225 read'); win.geometry('720x480')
        win.protocol('WM_DELETE_WINDOW',lambda: messagebox.showwarning('Read in progress','Allow the current read to finish.',parent=win) if self.busy else win.destroy())
        self.read_log=tk.Text(win,wrap='word',state='disabled'); self.read_log.pack(fill='both',expand=True,padx=10,pady=10)
        self.read_close=ttk.Button(win,text='Close',command=win.destroy,state='disabled'); self.read_close.pack(pady=5)
        command=[sys.executable,'-u',str(Path(__file__).resolve().with_name('native_read.py')),'--port',matches[0],'--output',str(path)]
        def worker():
            try:
                with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace') as process:
                    for line in process.stdout: self.events.put(('log',line))
                    rc=process.wait()
                self.events.put(('done',(rc,path)))
            except Exception as exc: self.events.put(('error',str(exc)))
        threading.Thread(target=worker,daemon=True).start(); self.root.after(100,self.poll_read)
    def poll_read(self):
        while True:
            try: kind,value=self.events.get_nowait()
            except queue.Empty: break
            if kind=='log':
                self.read_log.configure(state='normal'); self.read_log.insert('end',value); self.read_log.see('end'); self.read_log.configure(state='disabled')
                continue
            self.busy=False; self.update_controls(); self.read_close.state(['!disabled'])
            try:
                if kind=='error': raise RuntimeError(value)
                rc,path=value
                if rc: raise RuntimeError(f'Native reader exited with code {rc}. See the session log.')
                archive=Archive.load(path.read_bytes())
                if not archive.native: raise ValueError('Unexpected raw codeplug format.')
                self.archive=archive; self.path=path; self.band.set(''); self.active_band=''; self.confirm.set(False); self.refresh()
                self.status.set(f'Backup saved: {path} | {archive.count} validated records | Native read-only; model/band not stored in raw block.')
                messagebox.showinfo('Read successful',f'Backup saved:\n{path}\n\nPower-cycle the radio before normal use.',parent=self.read_window)
            except Exception as exc:
                self.status.set('Radio read did not complete. Power-cycle the radio before retrying.')
                messagebox.showerror('Radio read failed',str(exc)+'\nPower-cycle the radio before retrying.',parent=self.read_window)
            return
        if self.busy: self.root.after(100,self.poll_read)
    def start_write(self):
        if self.busy: return
        import native_write
        path=filedialog.askopenfilename(title='Choose original encrypted VHF M1225 RSS archive (not an experimental frequency test)',filetypes=[('All files','*')])
        if not path: return
        try:
            reference=native_write.reference_bytes(path)
            device=native_write.choose_port()
        except Exception as exc:
            messagebox.showerror('Cannot prepare write',str(exc)); return
        window=tk.Toplevel(self.root); window.title('Experimental accessory programmer'); window.geometry('720x620'); window.transient(self.root); window.grab_set()
        ttk.Label(window,text='M1225 accessory-only write',font=('TkDefaultFont',16,'bold')).pack(anchor='w',padx=12,pady=(12,4))
        ttk.Label(window,text=f'Reference: {Path(path).name} | Cable: {device}\nNative writes are hardware-untested. Only the verified VHF layout and matching original configuration are accepted. Keep stable radio power; close the XP VM. Do not transmit.',wraplength=675).pack(anchor='w',padx=12,pady=5)
        settings=ttk.Frame(window); settings.pack(fill='x',padx=12,pady=6)
        cos=tk.StringVar(value='Keep unchanged'); audio=tk.StringVar(value='Keep unchanged')
        cm={'Keep unchanged':'keep','Disabled (Null)':'null','PL/DPL - CSQ Detect (active low)':'pl','CSQ Detect (active low)':'csq'}
        am={'Keep unchanged':'keep','Muted / De-emphasized':'muted','Unmuted / Flat':'flat'}
        ttk.Label(settings,text='Pin 8 function').grid(row=0,column=0,sticky='w',pady=3)
        cbox=ttk.Combobox(settings,textvariable=cos,values=list(cm),state='readonly',width=35); cbox.grid(row=0,column=1,padx=8)
        ttk.Label(settings,text='RX audio output').grid(row=1,column=0,sticky='w',pady=3)
        abox=ttk.Combobox(settings,textvariable=audio,values=list(am),state='readonly',width=35); abox.grid(row=1,column=1,padx=8)
        log=tk.Text(window,wrap='word',state='disabled'); log.pack(fill='both',expand=True,padx=12,pady=6)
        buttons=ttk.Frame(window); buttons.pack(fill='x',padx=12,pady=8)
        events=queue.Queue(); proc_holder={}; self.busy=True; self.update_controls(); running=[False]
        def close_dialog():
            if running[0]: messagebox.showwarning('Operation in progress','Wait for the current session or cancel at the next confirmation prompt.',parent=window); return
            self.busy=False; self.update_controls(); window.destroy()
        window.protocol('WM_DELETE_WINDOW',close_dialog)
        def append(line):
            log.configure(state='normal'); log.insert('end',line); log.see('end'); log.configure(state='disabled')
        def poll():
            while True:
                try: kind,value=events.get_nowait()
                except queue.Empty: break
                if kind=='log':
                    append(value)
                    if value.startswith(native_write.PROMPT):
                        word='WRITE' if 'Type WRITE to continue.' in value else 'VERIFY'
                        ok=messagebox.askokcancel('Physical radio action required',value[len(native_write.PROMPT):].replace(f'Type {word} to continue.','Click OK only when the requested power-cycle is complete.'),parent=window)
                        try:
                            proc_holder['process'].stdin.write((word if ok else 'CANCEL')+'\n'); proc_holder['process'].stdin.flush()
                        except Exception as exc: append(f'Confirmation error: {exc}\n')
                else:
                    running[0]=False; close_btn.state(['!disabled']); append(f'\nProcess finished: {value}\n')
                    if kind=='done' and value==0: messagebox.showinfo('Session complete','See the log for the verified result or preview status. Power-cycle before normal use.',parent=window)
                    else: messagebox.showerror('Operation stopped','Preserve the log and backup. Do not retry blindly. See the log for the exact failure.',parent=window)
                    return
            if running[0]: window.after(100,poll)
        def launch(apply):
            if running[0]: return
            if cm[cos.get()]=='keep' and am[audio.get()]=='keep': messagebox.showwarning('Choose a setting','Select at least one accessory change.',parent=window); return
            if not messagebox.askokcancel('Before connecting','Shut down the XP VM, power-cycle the same backed-up VHF radio, and keep the cable connected. A fresh backup will be saved before programming. Continue?',parent=window): return
            args=[sys.executable,'-u',str(Path(__file__).resolve().with_name('native_write.py')),'--reference',path,'--port',device,'--cos',cm[cos.get()],'--audio',am[audio.get()]]
            if apply: args.append('--apply')
            running[0]=True
            for widget in (preview_btn,write_btn,close_btn,cbox,abox): widget.state(['disabled'])
            def worker():
                try:
                    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',bufsize=1) as process:
                        proc_holder['process']=process
                        for line in process.stdout: events.put(('log',line))
                        events.put(('done',process.wait()))
                except Exception as exc: events.put(('error',str(exc)))
            threading.Thread(target=worker,daemon=True).start(); window.after(100,poll)
        preview_btn=ttk.Button(buttons,text='Read & preview only',command=lambda:launch(False)); preview_btn.pack(side='left',padx=4)
        write_btn=ttk.Button(buttons,text='Read, then write & verify',command=lambda:launch(True)); write_btn.pack(side='left',padx=4)
        close_btn=ttk.Button(buttons,text='Close',command=close_dialog); close_btn.pack(side='right',padx=4)
        def copy_log():
            window.clipboard_clear(); window.clipboard_append(log.get('1.0','end-1c'))
        ttk.Button(buttons,text='Copy log',command=copy_log).pack(side='right',padx=4)

    def ports(self):
        try:
            from serial.tools import list_ports
            ports=list(list_ports.comports()); usb=[p for p in ports if p.vid is not None or 'USB' in (p.hwid or '').upper() or p.device.startswith(('/dev/ttyUSB','/dev/ttyACM'))]; shown=usb if usb else ports; info='\n'.join(f'{p.device} — {p.description} [{p.hwid}]' for p in shown) or 'No serial ports found.'; info+=f'\n\n{len(usb)} USB serial candidate(s); {len(ports)} total ports. '+('Non-USB ports hidden.' if usb else 'No USB IDs found; showing all ports.')
        except ImportError:
            if sys.platform.startswith('linux'):
                paths=sorted(set(glob.glob('/dev/ttyUSB*')+glob.glob('/dev/ttyACM*')+glob.glob('/dev/serial/by-id/*'))); info='\n'.join(paths) or 'No USB serial device nodes found.'
            elif os.name=='nt':
                import winreg
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r'HARDWARE\DEVICEMAP\SERIALCOMM') as key:
                        info='\n'.join(str(winreg.EnumValue(key,i)[1]) for i in range(winreg.QueryInfoKey(key)[1])) or 'No COM ports found.'
                except FileNotFoundError: info='No COM ports found.'
            else: info='Install optional pyserial for detailed port enumeration.'
        messagebox.showinfo('USB / COM detection',info+'\n\nEnumeration only: no ports opened, no commands sent. Optional pyserial provides USB IDs.')
if __name__=='__main__':
    root=tk.Tk(); App(root); root.mainloop()
