# HackRF (mode USB)

Interface graphique Python (`pmr446_multimonitor.py`) pilotant un HackRF via `hackrf_transfer` sur les 16 canaux analogiques PMR446 (446.00625 MHz à 446.19375 MHz, pas de 12,5 kHz).

## Fonctionnalités

- **RX large bande 16 canaux** : capture à 2 MS/s centrée sur 446,1 MHz, mesure de niveau par canal (VU-mètre + dBFS) et squelch réglable.
- **Audio NFM** : écoute en mode *Multi* (sélection automatique du canal le plus fort au-dessus du squelch) ou *Single* (canal fixe).
- **TX WAV NFM (demi-duplex)** : conversion d'un fichier WAV PCM 8/16 bits en fichier IQ NFM (déviation 2,5 kHz, 2 Ms/s) et émission ponctuelle ou en boucle sur le canal sélectionné.

## Prérequis

- Python 3 avec Tkinter (`python3-tk` sous Debian/Ubuntu) ;
- `hackrf_transfer` et `hackrf_info` disponibles dans `PATH` ;
- Un HackRF en mode USB standard (si un PortaPack est monté dessus, activer le mode **HackRF** dans Mayhem).

## Installation et lancement

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r hackrf/requirements.txt
python3 hackrf/pmr446_multimonitor.py
```
