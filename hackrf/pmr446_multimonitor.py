#!/usr/bin/env python3
"""PMR446 HackRF : RX large bande 16 canaux, audio NFM et TX WAV NFM."""
from __future__ import annotations
import argparse, os, queue, shutil, subprocess, tempfile, threading, wave
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
import numpy as np
try:
    import sounddevice as sd
except ModuleNotFoundError:
    sd = None
from scipy.signal import butter, resample_poly, sosfilt

CHANNELS = tuple((n, int(round((446.00625 + (n - 1) * .0125) * 1e6))) for n in range(1, 17))
CENTER_HZ, HACKRF_RATE, AUDIO_RATE, FFT_SIZE = 446_100_000, 2_000_000, 25_000, 8192

def wav_to_iq(wav_path, iq_path):
    """Convertit un WAV PCM 8/16-bit en IQ NFM 2 Ms/s, déviation 2,5 kHz."""
    with wave.open(wav_path, "rb") as wav:
        raw = wav.readframes(wav.getnframes())
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
    if width == 1:
        audio = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif width == 2:
        audio = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    else:
        raise ValueError("seuls les WAV PCM 8/16 bits sont acceptés")
    audio = resample_poly(audio.reshape(-1, channels).mean(1), HACKRF_RATE, rate)
    audio /= max(float(np.max(np.abs(audio))), 1e-6)
    phase = np.cumsum(audio * 2 * np.pi * 2500 / HACKRF_RATE)
    iq = np.empty(audio.size * 2, np.int8)
    iq[0::2] = (np.cos(phase) * 110).astype(np.int8)
    iq[1::2] = (np.sin(phase) * 110).astype(np.int8)
    Path(iq_path).write_bytes(iq.tobytes())

class PMR446Monitor(tk.Tk):
    """Classe unique; états IDLE, RX, PREPARING, READY et TX."""
    def __init__(self):
        super().__init__(); self.title("PMR446 — HackRF 16 canaux"); self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self.close)
        # Variables Tk créées une seule fois.
        self.mode_var=tk.StringVar(value="multi"); self.selected_var=tk.IntVar(value=1)
        self.threshold_var=tk.IntVar(value=-52); self.loop_var=tk.BooleanVar(value=False); self.gain_var=tk.IntVar(value=0); self.amp_var=tk.BooleanVar(value=True)
        self.status_var=tk.StringVar(value="Prêt."); self.wav_var=tk.StringVar(value="WAV : aucun fichier chargé")
        self.frequency_var=tk.StringVar(); self.prep_var=tk.StringVar(value="Préparation IQ : aucun fichier"); self.tx_var=tk.StringVar(value="État TX : inactif")
        self.state="IDLE"; self.closing=False; self.lock=threading.Lock(); self.config={"mode":"multi","selected":1,"threshold":-52,"loop":False}
        self.events=queue.Queue(maxsize=32); self.rx_stop_event=threading.Event(); self.rx_released=threading.Event(); self.rx_released.set(); self.tx_stop_event=threading.Event()
        self.rx_process=None; self.tx_process=None; self.resume_rx_after_tx=False; self.audio_stream=None; self.audio_queue=queue.Queue(maxsize=24); self.audio_lock=threading.Lock(); self.wav_path=None; self.iq_path=None; self.iq_ready=False
        self.meters={}; self.db_labels={}; self.row_labels={}; self._ui(); self._settings(); self.after(75,self._poll)

    def _ui(self):
        base=ttk.Frame(self,padding=12); base.grid()
        ttk.Label(base,text="PMR446 — RX large bande et TX NFM WAV",font=("TkDefaultFont",14,"bold")).grid(row=0,column=0,columnspan=5,sticky="w")
        table=ttk.LabelFrame(base,text="Canaux surveillés",padding=7); table.grid(row=1,column=0,columnspan=5,pady=8,sticky="ew")
        for col,name in enumerate(("Écouter","Canal / fréquence","VU","dBFS")): ttk.Label(table,text=name).grid(row=0,column=col,padx=(0,10),sticky="w")
        for row,(channel,freq) in enumerate(CHANNELS,1):
            ttk.Radiobutton(table,variable=self.selected_var,value=channel,command=self._settings).grid(row=row,column=0)
            label=ttk.Label(table,text=f"{channel:02d}  {freq/1e6:.5f} MHz",width=23); label.grid(row=row,column=1,sticky="w"); self.row_labels[channel]=label
            meter=ttk.Progressbar(table,maximum=100,length=180); meter.grid(row=row,column=2,padx=(0,10),pady=1); self.meters[channel]=meter
            label=ttk.Label(table,text="−∞",width=8); label.grid(row=row,column=3,sticky="e"); self.db_labels[channel]=label
        rx=ttk.LabelFrame(base,text="Réception",padding=7); rx.grid(row=2,column=0,columnspan=5,sticky="ew")
        self.rx_start=ttk.Button(rx,text="Démarrer surveillance",command=self.start_rx); self.rx_start.grid(row=0,column=0)
        self.rx_stop=ttk.Button(rx,text="Arrêter RX",command=self.stop_rx,state="disabled"); self.rx_stop.grid(row=0,column=1,padx=6)
        ttk.Radiobutton(rx,text="Multi (sélection automatique)",variable=self.mode_var,value="multi",command=self._settings).grid(row=0,column=2,padx=(12,3))
        ttk.Radiobutton(rx,text="Single (canal fixe)",variable=self.mode_var,value="single",command=self._settings).grid(row=0,column=3)
        ttk.Label(rx,text="Squelch dBFS").grid(row=1,column=0,sticky="e",pady=(5,0))
        spin=ttk.Spinbox(rx,from_=-90,to=-10,textvariable=self.threshold_var,width=6,command=self._settings); spin.grid(row=1,column=1,sticky="w",pady=(5,0)); spin.bind("<FocusOut>",lambda _e:self._settings())
        tx=ttk.LabelFrame(base,text="WAV / émission NFM (demi-duplex)",padding=7); tx.grid(row=3,column=0,columnspan=5,pady=(8,0),sticky="ew")
        self.load_button=ttk.Button(tx,text="Charger WAV",command=self.load_wav,state="normal"); self.load_button.grid(row=0,column=0)
        self.prepare_button=ttk.Button(tx,text="Préparer IQ",command=self.prepare_iq,state="disabled"); self.prepare_button.grid(row=0,column=1,padx=6)
        self.tx_button=ttk.Button(tx,text="Émettre une fois",command=self.start_tx,state="disabled"); self.tx_button.grid(row=0,column=2,padx=6)
        ttk.Checkbutton(tx,text="Boucle TX",variable=self.loop_var,command=self._settings).grid(row=0,column=3,padx=6)
        self.tx_stop=ttk.Button(tx,text="Arrêter émission",command=self.stop_tx,state="disabled"); self.tx_stop.grid(row=0,column=4,padx=6)
        ttk.Label(tx,text="Gain TX (0–47)").grid(row=1,column=0,sticky="e",pady=(5,0)); ttk.Spinbox(tx,from_=0,to=47,textvariable=self.gain_var,width=5).grid(row=1,column=1,sticky="w",pady=(5,0)); ttk.Checkbutton(tx,text="Amplificateur TX",variable=self.amp_var).grid(row=1,column=2,sticky="w",pady=(5,0))
        for row,var in enumerate((self.wav_var,self.frequency_var,self.prep_var,self.tx_var),2): ttk.Label(tx,textvariable=var).grid(row=row,column=0,columnspan=5,sticky="w")
        ttk.Label(base,textvariable=self.status_var,wraplength=760).grid(row=4,column=0,columnspan=5,sticky="w",pady=(9,0))

    def _settings(self):
        try: threshold=int(self.threshold_var.get())
        except tk.TclError: threshold=-52
        with self.lock: self.config.update(mode=self.mode_var.get(),selected=self.selected_var.get(),threshold=threshold,loop=self.loop_var.get())
        ch=self.selected_var.get(); self.frequency_var.set(f"Canal TX : {ch:02d} — {dict(CHANNELS)[ch]/1e6:.5f} MHz")
    def _snapshot(self):
        with self.lock: return self.config.copy()
    def _post(self,kind,data):
        try:self.events.put_nowait((kind,data))
        except queue.Full:pass
    def _poll(self):
        try:
            while True:
                kind,data=self.events.get_nowait()
                if kind=="levels":self._levels(*data)
                elif kind=="status":self.status_var.set(data)
                elif kind=="rx_end":self._rx_end(data)
                elif kind=="prepared":self._prepared(*data)
                elif kind=="tx_end":self._tx_end(data)
        except queue.Empty:pass
        if not self.closing:self.after(75,self._poll)
    def _levels(self,levels,winner):
        threshold=int(self.threshold_var.get())
        for (channel,_),db in zip(CHANNELS,levels):
            color="green" if db>=threshold else "black"; self.db_labels[channel].configure(text=f"{db:.1f}",foreground=color); self.row_labels[channel].configure(foreground=color); self.meters[channel]["value"]=max(0,min(100,(db+90)*1.25))
        if self.mode_var.get()=="multi" and winner is not None:self.selected_var.set(winner);self._settings()
    def _hackrf(self):
        if shutil.which("hackrf_transfer"):return True
        self.status_var.set("hackrf_transfer est introuvable dans PATH : opération impossible.");return False
    @staticmethod
    def _terminate(process):
        if not process or process.poll() is not None:return
        try:process.terminate();process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            try:process.kill();process.wait(timeout=1)
            except Exception:pass
        except Exception:pass
    def _audio_callback(self, outdata, frames, _time, _status):
        # Exécuté par PortAudio, jamais par Tk : le silence est la valeur sûre.
        outdata.fill(0)
        written = 0
        while written < frames:
            try: block = self.audio_queue.get_nowait()
            except queue.Empty: break
            take = min(frames - written, len(block))
            outdata[written:written + take, 0] = block[:take]
            written += take
            if take < len(block):
                try: self.audio_queue.put_nowait(block[take:])
                except queue.Full: pass
                break

    def _queue_audio(self, samples):
        try: self.audio_queue.put_nowait(samples.astype(np.float32, copy=False))
        except queue.Full:
            try: self.audio_queue.get_nowait()
            except queue.Empty: pass
            try: self.audio_queue.put_nowait(samples.astype(np.float32, copy=False))
            except queue.Full: pass

    def _close_audio(self):
        with self.audio_lock:
            stream, self.audio_stream = self.audio_stream, None
        if stream:
            try: stream.abort(); stream.close()
            except Exception: pass
        while True:
            try: self.audio_queue.get_nowait()
            except queue.Empty: break

    def start_rx(self):
        if self.state in ("RX","TX","PREPARING") or not self._hackrf():return
        self.rx_stop_event.clear(); self.rx_released.clear()
        try:
            if sd is None: raise RuntimeError("dépendance sounddevice absente")
            self.audio_stream=sd.OutputStream(samplerate=AUDIO_RATE,channels=1,dtype="float32",blocksize=1024,latency="high",callback=self._audio_callback);self.audio_stream.start()
        except Exception as error:self.audio_stream=None;self.status_var.set(f"Carte son indisponible ({error}) : VU sans audio.")
        try:self.rx_process=subprocess.Popen(["hackrf_transfer","-f",str(CENTER_HZ),"-s",str(HACKRF_RATE),"-l","16","-g","16","-r","/dev/stdout"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
        except OSError as error:self._close_audio();self.rx_released.set();self.status_var.set(f"Impossible de démarrer HackRF RX : {error}");return
        self.state="RX";self.rx_start.configure(state="disabled");self.rx_stop.configure(state="normal");self.load_button.configure(state="normal");self.prepare_button.configure(state="normal" if self.wav_path else "disabled");self.status_var.set("Réception large bande active — audio NFM sélectionné.")
        threading.Thread(target=self._rx_worker,daemon=True).start()
    @staticmethod
    def _read(stream,count):
        parts=[]
        while count:
            data=stream.read(count)
            if not data:return None
            parts.append(data);count-=len(data)
        return b"".join(parts)
    def _rx_worker(self):
        process=self.rx_process;reason="Réception arrêtée."
        if not process or not process.stdout:return
        sos=butter(4,[300,3500],btype="bandpass",fs=AUDIO_RATE,output="sos");zi=np.zeros((sos.shape[0],2));window=np.hanning(FFT_SIZE).astype(np.float32);bins=np.fft.fftfreq(FFT_SIZE,1/HACKRF_RATE);positions=[np.argmin(abs(bins-(freq-CENTER_HZ))) for _,freq in CHANNELS];offset=0;block=40000
        try:
            while not self.rx_stop_event.is_set():
                raw=self._read(process.stdout,block*2)
                if raw is None:reason="Le flux HackRF RX s’est arrêté.";break
                values=np.frombuffer(raw,np.int8).astype(np.float32).reshape(-1,2);iq=(values[:,0]+1j*values[:,1])/128;spectrum=abs(np.fft.fft(iq[-FFT_SIZE:]*window))/(FFT_SIZE/2);levels=[float(20*np.log10(max(spectrum[p-1:p+2].max(),1e-8))) for p in positions]
                cfg=self._snapshot();winner=CHANNELS[int(np.argmax(levels))][0] if max(levels)>=cfg["threshold"] else None;self._post("levels",(levels,winner));listen=winner if cfg["mode"]=="multi" else (cfg["selected"] if levels[cfg["selected"]-1]>=cfg["threshold"] else None)
                if listen is None:output=np.zeros(block//80,np.float32)
                else:
                    freq=dict(CHANNELS)[listen];mixed=iq*np.exp(-2j*np.pi*(freq-CENTER_HZ)*(offset+np.arange(block))/HACKRF_RATE);narrow=resample_poly(mixed,1,10);fm=np.angle(narrow[1:]*np.conj(narrow[:-1]));audio=resample_poly(fm,1,8);audio,zi=sosfilt(sos,audio,zi=zi);output=np.clip((audio-np.mean(audio))*8,-1,1).astype(np.float32)
                if self.audio_stream: self._queue_audio(output)
                offset+=block
        except Exception as error:reason=f"Erreur RX : {error}"
        finally:
            self._terminate(process)
            self._close_audio()
            self.rx_released.set()  # TX attend ce signal avant d'ouvrir le HackRF.
            self._post("rx_end",reason)
    def stop_rx(self):
        if self.state=="RX":self.rx_stop_event.set();self._terminate(self.rx_process)
    def _rx_end(self,reason):
        self.rx_process=None
        if self.state=="RX":self.state="READY" if self.iq_ready else "IDLE"
        self.rx_start.configure(state="normal");self.rx_stop.configure(state="disabled");self.load_button.configure(state="normal");self.prepare_button.configure(state="normal" if self.wav_path else "disabled");self.tx_button.configure(state="normal" if self.iq_ready else "disabled");self.status_var.set(reason)

    def load_wav(self):
        if self.state in ("TX","PREPARING"):return
        desktop=Path.home() / "Desktop"; path=filedialog.askopenfilename(title="Charger un fichier WAV",initialdir=str(desktop if desktop.is_dir() else Path.home()),filetypes=[("WAV","*.wav")])
        if not path:return
        try:
            with wave.open(path,"rb") as wav:frames,rate,channels,width=wav.getnframes(),wav.getframerate(),wav.getnchannels(),wav.getsampwidth()
            if width not in (1,2):raise ValueError("seuls les WAV PCM 8/16 bits sont acceptés")
        except Exception as error:self.status_var.set(f"WAV invalide : {error}");return
        self._delete_iq();self.wav_path=path;self.wav_var.set(f"WAV : {Path(path).name} — {frames/rate:.2f} s, {rate} Hz, {channels} canal(aux)");self.prep_var.set("Préparation IQ : à faire");self.prepare_button.configure(state="normal");self.tx_button.configure(state="disabled");self.status_var.set("WAV chargé. Cliquez « Préparer IQ ».")
    def prepare_iq(self):
        if not self.wav_path or self.state in ("TX","PREPARING"):return
        self.state="PREPARING";self.load_button.configure(state="disabled");self.prepare_button.configure(state="disabled");self.prep_var.set("Préparation IQ : conversion NFM en cours…");threading.Thread(target=self._prepare_worker,args=(self.wav_path,),daemon=True).start()
    def _prepare_worker(self,path):
        temporary=None
        try:
            with wave.open(path,"rb") as wav:raw=wav.readframes(wav.getnframes());rate,channels,width=wav.getframerate(),wav.getnchannels(),wav.getsampwidth()
            if width==1:audio=(np.frombuffer(raw,np.uint8).astype(np.float32)-128)/128
            else:audio=np.frombuffer(raw,"<i2").astype(np.float32)/32768
            audio=resample_poly(audio.reshape(-1,channels).mean(1),HACKRF_RATE,rate);audio/=max(float(np.max(abs(audio))),1e-6);phase=np.cumsum(audio*2*np.pi*2500/HACKRF_RATE);iq=np.empty(audio.size*2,np.int8);iq[0::2]=(np.cos(phase)*110).astype(np.int8);iq[1::2]=(np.sin(phase)*110).astype(np.int8)
            fd,temporary=tempfile.mkstemp(prefix="pmr446_",suffix=".iq")
            with os.fdopen(fd,"wb") as handle:handle.write(iq.tobytes())
            self._post("prepared",(temporary,None))
        except Exception as error:
            if temporary:self._unlink(temporary)
            self._post("prepared",(None,str(error)))
    def _prepared(self,path,error):
        self.load_button.configure(state="normal")
        if error:self.state="IDLE";self.prep_var.set("Préparation IQ : échec");self.prepare_button.configure(state="normal");self.status_var.set(f"Erreur préparation IQ : {error}");return
        self._delete_iq();self.iq_path=path;self.iq_ready=True;self.state="READY";self.prep_var.set("Préparation IQ : prêt");self.prepare_button.configure(state="normal");self.tx_button.configure(state="normal");self.status_var.set("IQ NFM prêt (déviation 2,5 kHz, 2 Ms/s).")
    def start_tx(self):
        if self.state == "RX" or not self.rx_released.is_set():
            self.resume_rx_after_tx = True
            if self.state == "RX":
                self.status_var.set("Arrêt RX confirmé avant ouverture TX…")
                self.stop_rx()
            if not self.closing: self.after(50, self.start_tx)
            return
        if self.state not in ("READY","IDLE") or not self.iq_ready or not self.iq_path or not self._hackrf():return
        channel = self.selected_var.get(); gain = int(self.gain_var.get()); frequency = dict(CHANNELS)[channel]
        self.tx_stop_event.clear();self.state="TX";self.tx_var.set(f"État TX : émission en cours — canal {channel:02d}, {frequency / 1e6:.5f} MHz");self.status_var.set(f"TX actif : canal {channel:02d} — {frequency / 1e6:.5f} MHz, gain {gain} dB.");self.tx_button.configure(state="disabled");self.tx_stop.configure(state="normal");self.load_button.configure(state="disabled");self.prepare_button.configure(state="disabled");threading.Thread(target=self._tx_worker,args=(self.iq_path,channel,gain,bool(self.amp_var.get())),daemon=True).start()
    def _read_tx_log(self, process):
        if not process.stderr: return
        for line in process.stderr:
            line = line.strip()
            if line: self._post("status", f"HackRF TX : {line}")

    def _tx_worker(self,path,channel,gain,amplifier):
        message="Émission terminée."
        try:
            while not self.tx_stop_event.is_set():
                process=subprocess.Popen(["hackrf_transfer","-t",path,"-f",str(dict(CHANNELS)[channel]),"-s",str(HACKRF_RATE),"-b","1750000","-a","1" if amplifier else "0","-x",str(gain)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE, text=True);self.tx_process=process
                threading.Thread(target=self._read_tx_log,args=(process,),daemon=True).start()
                while process.poll() is None and not self.tx_stop_event.wait(.1):pass
                if self.tx_stop_event.is_set():self._terminate(process);message="Émission arrêtée par l’utilisateur.";break
                if process.returncode: message=f"Erreur HackRF TX : code {process.returncode}"; break
                if not self._snapshot()["loop"]:break
        except Exception as error:message=f"Erreur émission : {error}"
        finally:self._terminate(self.tx_process);self.tx_process=None;self._post("tx_end",message)
    def stop_tx(self):
        if self.state=="TX":self.tx_stop_event.set();self._terminate(self.tx_process)
    def _tx_end(self,message):
        self.state="READY" if self.iq_ready else "IDLE";self.tx_var.set("État TX : inactif");self.tx_stop.configure(state="disabled");self.tx_button.configure(state="normal" if self.iq_ready else "disabled");self.load_button.configure(state="normal");self.prepare_button.configure(state="normal" if self.wav_path else "disabled");self.status_var.set(message)
        if self.resume_rx_after_tx and not self.closing:
            self.resume_rx_after_tx=False
            self.after(0,self.start_rx)
    @staticmethod
    def _unlink(path):
        try:os.unlink(path)
        except OSError:pass
    def _delete_iq(self):
        if self.iq_path:self._unlink(self.iq_path)
        self.iq_path=None;self.iq_ready=False
    def close(self):
        self.closing=True; self.resume_rx_after_tx=False
        try:self.stop_rx();self.stop_tx();self._terminate(self.rx_process);self._terminate(self.tx_process);self._close_audio();self._delete_iq()
        finally:self.destroy()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PMR446 HackRF")
    parser.add_argument("--prepare-iq", nargs=2, metavar=("WAV", "IQ"), help="convertir WAV PCM en IQ NFM 2 Ms/s")
    args = parser.parse_args()
    if args.prepare_iq:
        wav_to_iq(*args.prepare_iq)
        print(f"IQ NFM créé : {args.prepare_iq[1]}")
    else:
        PMR446Monitor().mainloop()
