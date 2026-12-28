"""Interactive source reader. Python 3.9+ with Tkinter."""
import codecs
import hashlib
import json
import os
from pathlib import Path
from inventory import create
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


class Pages:
    """Keep only the current page and seek positions for previous pages."""
    def __init__(self,path):
        with path.open('rb') as f:
            sample=f.read(8192)
        enc='utf-8-sig'
        if sample.startswith((codecs.BOM_UTF32_LE,codecs.BOM_UTF32_BE)):
            enc='utf-32'
        elif sample.startswith((codecs.BOM_UTF16_LE,codecs.BOM_UTF16_BE)):
            enc='utf-16'
        elif b'\0' in sample:
            raise ValueError('Binary or unsupported encoding. No preview.')
        self.file=path.open(encoding=enc,errors='replace',newline=None)
        self.starts=[(0,1,False)]
        self.index=0
        self.more=False

    def load(self,index):
        offset,line,continued=self.starts[index]
        self.file.seek(offset)
        self.index=index
        rows=[]
        budget=32768
        while len(rows)<50 and budget:
            part=self.file.readline(budget)
            if not part:
                break
            budget-=len(part)
            label='     +' if continued else f'{line:6}'
            rows.append(label+'  '+part.rstrip('\n').replace('\0','�'))
            continued=not part.endswith('\n')
            if not continued:
                line+=1
        end=self.file.tell()
        self.more=bool(self.file.read(1))
        if self.more and len(self.starts)==index+1:
            self.starts.append((end,line,continued))
        return '\n'.join(rows)


def filter_paths(paths, query):
    query=query.casefold()
    return [p for p in paths if query in p.casefold()]


def screen_end(text,start,fits):
    """Return the first unread offset, preferring complete source lines."""
    if fits(text[start:]):
        return len(text)
    lo,hi=start,len(text)
    while hi-lo>1:
        mid=(lo+hi)//2
        if fits(text[start:mid]):
            lo=mid
        else:
            hi=mid
    if lo==start:
        return start
    if text[lo:lo+1]=='\n':
        return lo+1
    boundary=text.rfind('\n',start,lo)
    return boundary+1 if boundary>=start else lo


def next_break(paths, sizes, start):
    """Pick an inclusive end index, preferring a completed subtree near 1 MB."""
    total=0
    options=[]
    for i in range(start,len(paths)):
        name=paths[i]
        total+=sizes[name]
        if total>1_200_000 and options:
            break
        parent=name.rpartition('/')[0]
        finished=i+1==len(paths) or (parent and not paths[i+1].startswith(parent+'/'))
        preferred=bool(finished and 800_000<=total<=1_200_000)
        options.append((not preferred,abs(total-1_000_000),-i,total))
        if total>=1_200_000:
            break
    _,_,negative_end,size=min(options)
    return -negative_end,size


def apply_contrast(win):
    from tkinter import font as tkfont
    installed = {name.casefold(): name for name in tkfont.families(win)}
    choices = ('Atkinson Hyperlegible Mono', 'JetBrains Mono NL', 'JetBrains Mono',
               'Cascadia Mono', 'Consolas', 'Menlo', 'DejaVu Sans Mono', 'Liberation Mono')
    if sys.platform == 'win32':
        choices = ('Consolas', 'Cascadia Mono', 'Lucida Console', 'Courier New')
    fallback = tkfont.nametofont('TkFixedFont', root=win).actual('family')
    family = next((installed[name.casefold()] for name in choices
                   if name.casefold() in installed), fallback)
    ui = (family, 13, 'bold')
    win.configure(background='black')
    style = ttk.Style(win)
    style.theme_use('clam')
    style.configure('.', background='black', foreground='white', font=ui,
                    fieldbackground='black', bordercolor='#888888',
                    lightcolor='black', darkcolor='black', arrowcolor='white')
    for widget in ('TButton', 'TCombobox', 'TEntry'):
        style.configure(widget, background='black', foreground='white', fieldbackground='black',
                        insertcolor='white', padding=3, font=ui)
        style.map(widget, background=[('pressed', '#383838'), ('active', '#222222'), ('!disabled', 'black')],
                  fieldbackground=[('!disabled', 'black')], foreground=[('!disabled', 'white')],
                  arrowcolor=[('!disabled', 'white')])
    for key, value in [('background', 'black'), ('foreground', 'white'), ('font', ui),
                       ('selectBackground', 'white'), ('selectForeground', 'black')]:
        win.option_add('*TCombobox*Listbox.' + key, value)
    return family


class Reader:
    def __init__(self, win, folder, paths, skipped, sizes, manifest):
        self.win, self.folder = win,folder
        self.family = family = win.reader_family
        ui = (family, 13, 'bold')
        win.title('Directory Viewer — '+str(folder))
        win.geometry('1100x720')
        win.minsize(640,400)
        self.sizes=sizes
        self.break_at=None
        self.pending=None
        self.full=False
        self.timer=None
        self.playing=False
        self.current=None
        self.pages=None
        self.statefile=Path.home()/'.directory_playback'/(
            hashlib.sha256(os.fsencode(str(folder))).hexdigest()+'.json')
        try:
            state=json.loads(self.statefile.read_text(encoding='utf8'))
            self.positions=state['positions']
            if not isinstance(self.positions,dict):
                raise ValueError()
            last=state['last']
        except (OSError,ValueError,KeyError,TypeError):
            self.positions={}
            last=None
        self.project_paths=paths
        self.saved_file=last
        self.manifest=manifest.resolve()
        self.intro=True
        self.paths=[self.manifest.name]
        self.project_sizes=sizes
        self.sizes={self.manifest.name:0}
        self.heading=tk.StringVar(value='Select a file')
        self.status=tk.StringVar()
        self.query=tk.StringVar()
        self.term=tk.StringVar()
        self.counter=tk.StringVar(value='')
        self.scanner=None
        self.count_job=None
        self.total=None
        bar=ttk.Frame(win,padding=7)
        bar.pack(fill='x')
        ttk.Label(bar,textvariable=self.counter,font=(family,15,'bold'),padding=(3,0,12,0)).pack(side='left')
        ttk.Button(bar,text='Full screen  F11',command=self.fullscreen).pack(side='right')
        ttk.Button(bar,text='Find next',command=self.find).pack(side='right',padx=5)
        self.search=ttk.Entry(bar,textvariable=self.term,font=ui,width=16)
        self.search.pack(side='right')
        self.search.bind('<Return>',self.find)
        ttk.Label(bar,textvariable=self.heading,anchor='w').pack(fill='x',expand=True)
        split=tk.PanedWindow(win,background='black',borderwidth=0,orient='horizontal',sashwidth=5)
        split.pack(fill='both',expand=True)
        left=ttk.Frame(split)
        right=ttk.Frame(split)
        self.split,self.left=split,left
        split.add(left,width=285,minsize=110)
        split.add(right,minsize=200)
        self.count=ttk.Label(left,padding=5)
        self.count.pack(fill='x')
        self.filter=ttk.Entry(left,font=ui,textvariable=self.query)
        self.filter.pack(fill='x',padx=4,pady=4)
        self.filter.bind('<Return>',lambda e:self.open_index(0))
        self.items=tk.Listbox(left,exportselection=False,activestyle='none',borderwidth=0,
                             font=ui,background='black',foreground='white',selectbackground='#333333',selectforeground='white')
        for axis,side,fill in [('x','bottom','x'),('y','right','y')]:
            scroll=ttk.Scrollbar(left,orient='horizontal' if axis=='x' else 'vertical',command=getattr(self.items,axis+'view'))
            scroll.pack(side=side,fill=fill)
            self.items.configure(**{axis+'scrollcommand':scroll.set})
        self.items.pack(fill='both',expand=True)
        self.items.bind('<<ListboxSelect>>',self.choose)
        self.body=tk.Text(right,wrap='char',font=(family,14,'bold'),
                          padx=10,pady=4,highlightthickness=0,background='black',foreground='white',
                          selectbackground='#306887',borderwidth=0,state='disabled')
        self.content=''
        self.offsets=[0]
        self.end_offset=0
        self.resize_job=None
        self.body.bind('<Configure>',self.on_resize)
        self.body.pack(fill='both',expand=True)
        self.body.tag_configure('hit',background='white',foreground='black')
        self.delay=tk.StringVar(value='1')
        self.delay.trace_add('write',self.speed_changed)
        controls=ttk.Frame(win)
        controls.pack(side='bottom',before=split,fill='x')
        self.playbtn=ttk.Button(controls,text='Play',command=self.toggle)
        self.playbtn.pack(side='left',padx=6)
        ttk.Label(controls,text='Seconds per page').pack(side='left')
        ttk.Combobox(controls,font=ui,textvariable=self.delay,values=(0.1,0.2,0.5,1,2,3,5,8,10,15,20,30,60),state='readonly',width=4).pack(side='left',padx=4)
        ttk.Button(controls,text='Restart',command=self.restart).pack(side='left')
        ttk.Label(controls,textvariable=self.status,anchor='e',padding=(6,0)).pack(side='left',fill='x',expand=True)
        self.body.bind('<space>',self.toggle)
        self.body.bind('<Right>',lambda e:self.page(1))
        self.body.bind('<Left>',lambda e:self.page(-1))
        self.filter.bind('<FocusIn>',self.pause)
        self.search.bind('<FocusIn>',self.pause)
        self.query.trace_add('write',self.refresh)
        self.term.trace_add('write',self.reset_find)
        self.refresh()
        for seq,callback in [('<F11>',self.fullscreen),('<Escape>',self.escape),
                             ('<Alt-Up>',lambda e:self.move(-1)),('<Alt-Down>',lambda e:self.move(1)),
                             ('<Control-f>',lambda e:self.search.focus_set()),
                             ('<Control-l>',lambda e:self.filter.focus_set())]:
            win.bind(seq,callback)
        if sys.platform=='darwin':
            win.bind('<Command-f>',lambda e:self.search.focus_set())
        for key,direction in [('Prior',-1),('Next',1)]:
            self.body.bind('<'+key+'>',lambda e,d=direction:self.page(d))
        win.protocol('WM_DELETE_WINDOW',self.close)
        win.update_idletasks()
        if self.paths:
            self.open_index(0,False)
        else:
            self.status.set('No readable regular files found.')
        if skipped:
            messagebox.showwarning('Skipped entries',f'{len(skipped)} links, special files or inaccessible entries skipped.\n'+'\n'.join(skipped[:4]))

    def pause(self,event=None):
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer=None
        self.playing=False
        self.playbtn.configure(text='Play')

    def toggle(self,event=None):
        if self.playing:
            self.pause()
        elif self.visible:
            if self.pending is not None:
                self.open_index(self.pending,False)
            if self.current not in self.visible:
                self.open_index(0)
            if self.current in self.visible:
                if self.break_at is None:
                    self.break_at,self.break_bytes=next_break(self.visible,self.sizes,self.visible.index(self.current))
                self.playing=True
                self.playbtn.configure(text='Pause')
                self.schedule()
        self.body.focus_set()
        return 'break'

    def speed_changed(self,*args):
        if self.playing:
            if self.timer is not None:
                self.win.after_cancel(self.timer)
            self.schedule()

    def schedule(self):
        if self.playing:
            self.timer=self.win.after(round(float(self.delay.get())*1000),self.tick)

    def begin_project(self):
        self.intro=False
        self.paths=self.project_paths
        self.sizes=self.project_sizes
        self.current=None
        self.query.set('')
        i=self.paths.index(self.saved_file) if self.saved_file in self.paths else 0
        self.open_index(i,self.saved_file in self.paths)
        self.schedule()

    def tick(self):
        self.timer=None
        if not self.playing:
            return
        if self.end_offset<len(self.content):
            self.page(1)
        elif self.pages and self.pages.more:
            self.show_page(self.pages.index+1)
        else:
            i=self.visible.index(self.current)+1
            if self.intro and self.project_paths:
                self.begin_project()
                return
            if i>=len(self.visible):
                self.pause()
                self.status.set('End of reading list. Choose Restart to play again.')
                return
            if i-1==self.break_at:
                self.pause()
                self.pending=i
                self.break_at=None
                self.playbtn.configure(text='Continue')
                self.status.set(f'Paused after {self.break_bytes/1_000_000:.2f} MB • Space to continue')
                return
            self.open_index(i,False,automatic=True)
            if self.current!=self.visible[i]:
                self.pause()
                return
            self.body.yview_moveto(0)
        self.schedule()

    def restart(self):
        self.pause()
        if self.visible:
            self.open_index(0,False)
            self.body.yview_moveto(0)
            self.toggle()

    def refresh(self,*args):
        self.pending=None
        self.break_at=None
        self.visible=filter_paths(self.paths,self.query.get())
        self.items.delete(0,'end')
        if self.visible:
            self.items.insert('end',*self.visible)
        self.count.configure(text=f'Filter paths   •   {len(self.visible)} / {len(self.paths)}')
        if self.current in self.visible:
            self.mark(self.visible.index(self.current))

    def mark(self,i):
        self.items.selection_clear(0,'end')
        self.items.selection_set(i)
        self.items.activate(i)
        self.items.see(i)

    def remember(self):
        if self.current is not None and not self.intro:
            self.positions[self.current]={'page': self.pages.index if self.pages else 0}

    def choose(self,event):
        chosen=self.items.curselection()
        if chosen:
            self.open_index(chosen[0])

    def move(self,d):
        if self.current in self.visible:
            self.open_index(self.visible.index(self.current)+d)
        else:
            self.open_index(0)
        return 'break'

    def open_index(self,i,resume=True,automatic=False):
        if not 0<=i<len(self.visible):
            return
        name=self.visible[i]
        self.mark(i)
        if resume and name==self.current:
            self.body.focus_set()
            return
        self.pending=None
        if not automatic or self.break_at is None:
            self.break_at,self.break_bytes=next_break(self.visible,self.sizes,i)
        self.remember()
        if self.pages:
            self.pages.file.close()
        self.pages=None
        self.stop_count()
        self.current=name
        self.heading.set(name)
        path=self.manifest if self.intro else self.folder/name
        try:
            if not path.is_file() or (not self.intro and not path.resolve().is_relative_to(self.folder)):
                raise ValueError('File no longer available.')
            self.pages=Pages(path)
            saved={} if self.intro else self.positions.get(name,{})
            target=saved.get('page',0) if resume and isinstance(saved,dict) else 0
            index=0
            while index<target:
                self.pages.load(index)
                if not self.pages.more:
                    break
                index+=1
            self.show_page(index)
            if self.pages and self.pages.more:
                self.scanner=Pages(path)
                self.count_batch()
        except (OSError,ValueError) as error:
            self.unavailable(error)
        self.body.focus_set()

    def stop_count(self):
        if self.count_job is not None:
            self.win.after_cancel(self.count_job)
            self.count_job=None
        if self.scanner:
            self.scanner.file.close()
            self.scanner=None
        self.total=None
        self.counter.set('')

    def update_counter(self):
        if self.pages:
            self.counter.set(f"Page {self.pages.index+1}/{self.total or '…'}")

    def count_batch(self):
        self.count_job=None
        try:
            for _ in range(16):
                i=len(self.scanner.starts)-1
                self.scanner.load(i)
                if not self.scanner.more:
                    self.scanner.file.close()
                    self.scanner=None
                    self.total=i+1
                    self.update_counter()
                    return
            self.count_job=self.win.after(5,self.count_batch)
        except (OSError,ValueError):
            self.stop_count()
            self.counter.set(f'Page {self.pages.index+1}/?')

    def unavailable(self,error):
        self.stop_count()
        if self.pages:
            self.pages.file.close()
        self.pages=None
        self.status.set('Preview unavailable')
        self.display(str(error))

    def show_page(self,index):
        try:
            content=self.pages.load(index)
        except (OSError,ValueError) as error:
            self.unavailable(error)
            return
        if not self.pages.more:
            self.total=index+1
        self.update_counter()
        self.display(content or '(Empty file)')

    def display(self,content):
        self.content=content
        self.offsets=[0]
        self.fit_screen()
        self.body.focus_set()

    def on_resize(self,event):
        if self.resize_job is not None:
            self.win.after_cancel(self.resize_job)
        self.resize_job=self.win.after(100,self.reflow)

    def reflow(self):
        self.resize_job=None
        if self.content:
            self.fit_screen(self.offsets[-1])

    def put(self,value):
        self.body.configure(state='normal')
        self.body.delete('1.0','end')
        self.body.insert('1.0',value)
        self.body.configure(state='disabled')
        self.body.yview_moveto(0)
        self.body.xview_moveto(0)

    def fits(self,value):
        self.put(value)
        # Ask Tk for the actual bottom of the final wrapped display line.
        info=self.body.dlineinfo('end-1c')
        if not info:
            return False
        # Some Tk builds report only the visible part of a clipped row.
        line_height=int(self.body.tk.call('font','metrics',self.body.cget('font'),
                                          '-displayof',self.body._w,'-linespace'))
        bottom=info[1]+max(info[3],line_height)
        return bottom+12<=self.body.winfo_height()

    def fit_font(self):
        family=self.family
        # Measure real wrapped rows, leaving at least 12 pixels below the text.
        limit = min(self.body.winfo_height()-12, int(self.body.winfo_height()*.98))
        def measure(size, gap):
            self.body.configure(font=(family,size,'bold'),spacing3=gap)
            if not self.fits(self.content):
                return False
            info=self.body.dlineinfo('end-1c')
            return info is not None and info[1]+info[3]<=limit

        low,high,best=11,26,None
        while low<=high:
            size=(low+high)//2
            if measure(size,0):
                best=size
                low=size+1
            else:
                high=size-1
        if best is None:
            # Preserve a single screen if only the preferred margin was too large.
            self.body.configure(font=(family,11,'bold'),spacing3=0)
            if not self.fits(self.content):
                self.body.configure(font=(family,14,'bold'),spacing3=0)
            return
        # Use small gaps when the next font size would cause extra wrapping.
        gap=0
        for candidate in range(1,5):
            if not measure(best,candidate):
                break
            gap=candidate
        self.body.configure(font=(family,best,'bold'),spacing3=gap)

    def fit_screen(self,anchor=None):
        self.end_offset=0
        if self.body.winfo_width()<40 or self.body.winfo_height()<40:
            return
        if anchor is not None:
            self.offsets=[0]
        if len(self.offsets)==1:
            self.fit_font()
        while True:
            start=self.offsets[-1]
            end=screen_end(self.content,start,self.fits)
            self.end_offset=end
            if end<=start:
                self.put('')
                return
            if anchor is None or end>anchor or end==len(self.content):
                break
            self.offsets.append(end)
        self.put(self.content[start:end].removesuffix('\n'))
        self.reset_find()
        if self.pages:
            if len(self.offsets)==1 and end==len(self.content):
                self.status.set('Read only    •    Find searches this page')
            else:
                self.status.set(f'Screen {len(self.offsets)}    •    Find searches this screen')

    def reset_find(self,*args):
        self.cursor='1.0'
        self.body.tag_remove('hit','1.0','end')

    def find(self,event=None):
        term=self.term.get()
        if not term:
            return
        for start in (self.cursor,'1.0'):
            pos=self.body.search(term,start,stopindex='end',nocase=True)
            if pos:
                self.reset_find()
                self.cursor=self.body.index(f'{pos}+{len(term)}c')
                self.body.tag_add('hit',pos,self.cursor)
                self.body.see(pos)
                self.status.set('Match on line '+pos.split('.')[0])
                return
        self.status.set('No match in this file.')

    def page(self,d):
        if d>0:
            if self.end_offset<len(self.content):
                if self.end_offset>self.offsets[-1]:
                    self.offsets.append(self.end_offset)
                self.fit_screen()
            elif self.pages and self.pages.more:
                self.show_page(self.pages.index+1)
        elif len(self.offsets)>1:
            self.offsets.pop()
            self.fit_screen()
        elif self.pages and self.pages.index:
            self.show_page(self.pages.index-1)
            self.fit_screen(len(self.content)-1)
        return 'break'

    def fullscreen(self,event=None):
        self.full=not self.full
        self.win.attributes('-fullscreen',self.full)
        if self.full:
            self.split.forget(self.left)
        else:
            self.split.add(self.left,before=self.body.master,width=285,minsize=110)
        self.body.focus_set()

    def escape(self,event):
        if self.full:
            self.fullscreen()
        else:
            self.body.focus_set()

    def close(self):
        self.stop_count()
        self.pause()
        self.remember()
        if self.pages:
            self.pages.file.close()
        if self.intro:
            self.win.destroy()
            return
        try:
            self.statefile.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.statefile.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(last=self.current,positions=self.positions)),encoding='utf8')
            tmp.replace(self.statefile)
        except OSError as e:
            messagebox.showwarning('Could not save position',str(e))
        self.win.destroy()


if __name__=='__main__':
    window=tk.Tk()
    window.withdraw()
    window.reader_family = apply_contrast(window)
    target=sys.argv[1] if len(sys.argv)>1 else filedialog.askdirectory(title='Choose a directory to read',mustexist=True)
    if target:
        window.deiconify()
        folder=Path(target).resolve()
        window.title('Directory Playback — Inventory')
        notice=ttk.Label(window,text='Preparing inventory…',padding=24)
        notice.pack()
        window.protocol('WM_DELETE_WINDOW',lambda:sys.exit(0))
        window.update()
        def progress(i,n):
            notice.configure(text=f'Creating inventory before playback…   {i:,} / {n:,}')
            window.update()
        try:
            manifest,paths,skipped=create(folder,progress)
        except (OSError,ValueError) as exc:
            messagebox.showerror('Playback stopped',f'Could not finish inventory: {exc}')
            window.destroy()
            sys.exit(1)
        print(f'Inventory saved: {manifest}',flush=True)
        notice.destroy()
        data=json.loads(manifest.read_text(encoding='utf8'))
        entries=data['files']
        paths=[name for name in paths if entries[name]['playable']]
        sizes={name:entries[name]['bytes'] for name in paths}
        reader=Reader(window,folder,paths,skipped,sizes,manifest)
        reader.fullscreen()
        reader.status.set('Inventory JSON • Click Play to start. Hidden text files may contain credentials.')
        window.mainloop()
