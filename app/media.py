"""One camera upstream, bounded shared JPEG frames, opt-in timelapses and streamed AVI export."""
import contextlib
import hashlib
import os
import re
from pathlib import Path
import struct
import threading
import time

from library import identifier
from printer import PrinterError

MAX_JPEG=2*1024*1024


def jpeg_dimensions(data):
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Image JPEG incorrecte.')
    index=2
    while index+4<=len(data):
        if data[index]!=255:raise ValueError('Image JPEG incorrecte.')
        while index<len(data) and data[index]==255:index+=1
        if index>=len(data):break
        marker=data[index];index+=1
        if marker in (0xD8,0xD9) or 0xD0<=marker<=0xD7:continue
        if marker==0xDA:break
        length=int.from_bytes(data[index:index+2],'big')
        if length<2 or index+length>len(data):break
        if marker in (0xC0,0xC1,0xC2):
            if length<8:break
            height,width=struct.unpack('>HH',data[index+3:index+7])
            if not (0<width<=4096 and 0<height<=4096 and width*height<=8_000_000):break
            return width,height
        index+=length
    raise ValueError('Dimensions JPEG non reconnues.')


class CameraHub:
    def __init__(self, factory):
        self.factory=factory
        self.condition=threading.Condition()
        self.stopping=threading.Event()
        self.users=0;self.lease=0;self.frame=None;self.at=None;self.version=0
        self.error=None;self.upstream=None;self.started=False;self.generation=0
        self.last_digest=None;self.changed_at=None

    def start(self):
        with self.condition:
            if not self.started:
                self.started=True
                threading.Thread(target=self.run,name='atelier-camera',daemon=True).start()

    def invalidate(self):
        with self.condition:
            self.generation+=1;self.frame=None;self.at=None
            if self.upstream:
                with contextlib.suppress(OSError):self.upstream.close()
            self.condition.notify_all()

    def close(self):
        self.stopping.set();self.invalidate()

    def health(self):
        with self.condition:
            return {'connected':self.at is not None and time.time()-self.at<5,
                    'frame_age':None if self.at is None else max(0,time.time()-self.at),
                    'viewers':self.users,'error':self.error,
                    'unchanged_seconds':None if self.changed_at is None else time.time()-self.changed_at}

    def frame_after(self, version=-1, timeout=12):
        self.start()
        deadline=time.monotonic()+timeout
        with self.condition:
            self.lease=max(self.lease,time.monotonic()+timeout+2);self.condition.notify_all()
            while not self.stopping.is_set():
                if self.frame is not None and self.version!=version and time.time()-self.at<=3:
                    return self.frame,self.version,self.at
                left=deadline-time.monotonic()
                if left<=0:raise PrinterError(self.error or 'La caméra ne fournit pas d’image récente.')
                self.condition.wait(min(left,1))
        raise PrinterError('Le flux caméra est fermé.')

    @contextlib.contextmanager
    def viewer(self):
        self.start()
        with self.condition:
            if self.users>=4:raise PrinterError('Quatre fenêtres consultent déjà la caméra.')
            self.users+=1;self.condition.notify_all()
        try:yield
        finally:
            with self.condition:self.users-=1;self.condition.notify_all()

    def run(self):
        while not self.stopping.is_set():
            with self.condition:
                if not self.users and self.lease<time.monotonic():
                    self.condition.wait(1);continue
                generation=self.generation
            try:
                upstream,_=self.factory().camera()
                with self.condition:self.upstream=upstream
                buffer=bytearray()
                with upstream:
                    while not self.stopping.is_set():
                        with self.condition:
                            if generation!=self.generation or (not self.users and self.lease<time.monotonic()):break
                        chunk=upstream.read1(65536)
                        if not chunk:raise PrinterError('Le flux caméra a été interrompu.')
                        buffer.extend(chunk)
                        while True:
                            begin=buffer.find(b'\xff\xd8')
                            if begin<0:
                                if len(buffer)>MAX_JPEG:raise PrinterError('Flux caméra incorrect.')
                                break
                            if begin:del buffer[:begin]
                            end=buffer.find(b'\xff\xd9',2)
                            if end<0:
                                if len(buffer)>MAX_JPEG:raise PrinterError('Image caméra trop volumineuse.')
                                break
                            frame=bytes(buffer[:end+2]);del buffer[:end+2]
                            if len(frame)>MAX_JPEG:raise PrinterError('Image caméra trop volumineuse.')
                            try:jpeg_dimensions(frame)
                            except ValueError:continue
                            digest=hashlib.sha256(frame).digest();now=time.time()
                            with self.condition:
                                if digest!=self.last_digest:self.last_digest=digest;self.changed_at=now
                                self.frame,self.at,self.error=frame,now,None;self.version+=1
                                self.condition.notify_all()
            except Exception:
                with self.condition:
                    self.error='Caméra indisponible. Vérifie son activation et la connexion de l’imprimante.'
                    self.condition.notify_all()
                self.stopping.wait(2)
            finally:
                with self.condition:self.upstream=None


class Timelapses:
    def __init__(self, store, hub):
        self.store=store;self.hub=hub;self.root=store.root/'timelapses'
        self.root.mkdir(exist_ok=True)
        self.lock=threading.Lock();self.last_capture=0

    def status(self):
        with self.store.db() as c:
            rows=[dict(row) for row in c.execute('SELECT c.*,j.file FROM captures c LEFT JOIN jobs j ON j.id=c.job_id ORDER BY c.created DESC')]
        return {'items':rows,'bytes':sum(row['bytes'] for row in rows),'limit':int(self.store.settings()['media_limit_mb']*1024*1024)}

    def tick(self, state, settings):
        if not self.lock.acquire(blocking=False):return
        try:
            active=state and state['state'] in ('printing','paused','pausing','heating','resuming','preparing','calibrating','busy') and state['file']
            with self.store.db() as c:
                job=c.execute('SELECT * FROM jobs ORDER BY last_seen DESC LIMIT 1').fetchone()
                recording=c.execute("SELECT * FROM captures WHERE state='recording'").fetchall()
                for row in recording:
                    if not active or not settings['timelapse'] or not job or row['job_id']!=job['id']:
                        c.execute("UPDATE captures SET state='finished',updated=? WHERE job_id=?",(time.time(),row['job_id']))
            if not active or not settings['timelapse'] or not job or job['file']!=state['file']:return
            if time.time()-self.last_capture<settings['capture_interval']:return
            self.last_capture=time.time()
            with self.store.db() as c:
                c.execute('INSERT OR IGNORE INTO captures(job_id,created,updated) VALUES(?,?,?)',(job['id'],time.time(),time.time()))
                capture=c.execute('SELECT * FROM captures WHERE job_id=?',(job['id'],)).fetchone()
                total=c.execute('SELECT COALESCE(SUM(bytes),0) FROM captures').fetchone()[0]
            if capture['state']=='removed':return
            with self.hub.condition:self.hub.lease=max(self.hub.lease,time.monotonic()+settings['capture_interval']+10)
            frame,_,_=self.hub.frame_after(timeout=10)
            if capture['bytes']+len(frame)>settings['capture_limit_mb']*1024*1024 or total+len(frame)>settings['media_limit_mb']*1024*1024 or capture['frames']>=10000:
                with self.store.db() as c:c.execute("UPDATE captures SET state='limit',updated=? WHERE job_id=?",(time.time(),job['id']))
                self.store.alert('timelapse','capture-limit-'+job['id'],'Timelapse : limite de stockage atteinte','Les images déjà enregistrées sont conservées.','warning',job['id']);return
            directory=self.root/identifier(job['id']);directory.mkdir(exist_ok=True)
            target=directory/f"{capture['frames']:06d}.jpg"
            temporary=target.with_suffix('.part')
            with temporary.open('wb') as stream:stream.write(frame)
            os.replace(temporary,target)
            with self.store.db() as c:c.execute("UPDATE captures SET frames=frames+1,bytes=bytes+?,updated=?,state='recording' WHERE job_id=?",(len(frame),time.time(),job['id']))
        except (OSError,PrinterError,ValueError):
            if state and state.get('file'):
                key='capture-camera-'+(job['id'] if job else 'unknown')
                self.store.alert('camera',key,'Timelapse en attente de caméra','La capture reprendra dès qu’une image sera disponible.','warning',job['id'] if job else None)
        finally:self.lock.release()

    def frame(self, jid, index):
        identifier(jid)
        if type(index) is not int or not 0<=index<10000:raise ValueError('Image inconnue.')
        path=self.root/jid/f'{index:06d}.jpg'
        if not path.is_file():raise ValueError('Image inconnue.')
        return path

    def export(self, jid, fps=8):
        identifier(jid)
        with self.store.db() as c:row=c.execute('SELECT * FROM captures WHERE job_id=?',(jid,)).fetchone()
        if not row or not row['frames']:raise ValueError('Aucune image enregistrée.')
        paths=[self.frame(jid,index) for index in range(row['frames'])]
        return avi_stream(paths,fps)

    def delete(self,jid,confirmed=False):
        identifier(jid)
        if confirmed is not True:raise ValueError('Confirme la suppression des images de ce timelapse.')
        with self.lock:
            with self.store.db() as c:row=c.execute('SELECT * FROM captures WHERE job_id=?',(jid,)).fetchone()
            if not row:raise ValueError('Timelapse inconnu.')
            if row['state']=='recording':raise ValueError('Désactive la capture et attends sa fin avant de supprimer les images.')
            directory=self.root/jid
            if directory.exists():
                if directory.is_symlink() or directory.resolve().parent!=self.root.resolve():raise ValueError('Chemin de capture refusé.')
                paths=list(directory.iterdir())
                if any(path.is_symlink() or not path.is_file() or path.resolve().parent!=directory.resolve() or not re.fullmatch(r'\d{6}\.(?:jpg|part)',path.name) for path in paths):raise ValueError('Le dossier contient un élément non reconnu ; aucune suppression effectuée.')
                for path in paths:path.unlink()
                directory.rmdir()
            with self.store.db() as c:c.execute("UPDATE captures SET frames=0,bytes=0,state='removed',updated=? WHERE job_id=?",(time.time(),jid))
        return {'ok':True}


def riff_chunk(kind,data):
    return kind+struct.pack('<I',len(data))+data+(b'\0' if len(data)%2 else b'')


def avi_stream(paths, fps=8):
    """Return length and iterable. Frames stay on disk; no re-encoding or memory-sized video."""
    if not paths or not 1<=fps<=30:raise ValueError('Timelapse incorrect.')
    first=paths[0].read_bytes();width,height=jpeg_dimensions(first)
    sizes=[path.stat().st_size for path in paths]
    if len(paths)>10000 or any(size>MAX_JPEG for size in sizes):raise ValueError('Timelapse trop volumineux.')
    maximum=max(sizes);count=len(paths)
    avih=struct.pack('<14I',1_000_000//fps,maximum*fps,0,0x10,count,0,1,maximum,width,height,0,0,0,0)
    strh=struct.pack('<4s4sIHHIIIIIIIIhhhh',b'vids',b'MJPG',0,0,0,0,1,fps,0,count,maximum,0xFFFFFFFF,0,0,0,width,height)
    strf=struct.pack('<IiiHH4sIiiII',40,width,height,1,24,b'MJPG',maximum,0,0,0,0)
    hdrl=riff_chunk(b'LIST',b'hdrl'+riff_chunk(b'avih',avih)+riff_chunk(b'LIST',b'strl'+riff_chunk(b'strh',strh)+riff_chunk(b'strf',strf)))
    movi_size=4+sum(8+size+(size%2) for size in sizes)
    offset=4;index=bytearray()
    for size in sizes:
        index.extend(struct.pack('<4sIII',b'00dc',0x10,offset,size));offset+=8+size+(size%2)
    index_chunk=riff_chunk(b'idx1',bytes(index))
    riff_size=4+len(hdrl)+8+movi_size+len(index_chunk)
    header=b'RIFF'+struct.pack('<I',riff_size)+b'AVI '+hdrl+b'LIST'+struct.pack('<I',movi_size)+b'movi'
    def chunks():
        yield header
        for path,size in zip(paths,sizes):
            yield b'00dc'+struct.pack('<I',size)
            with path.open('rb') as stream:
                while block:=stream.read(65536):yield block
            if size%2:yield b'\0'
        yield index_chunk
    return riff_size+8,chunks()
