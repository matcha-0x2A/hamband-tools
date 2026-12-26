# PortaPack (Mayhem)

Listes de fréquences au format `FREQMAN` pour **HackRF + PortaPack** sous firmware **Mayhem**.

## Contenu

- `FREQMAN/PMR446.TXT` : les 16 canaux PMR446 (446.00625 MHz à 446.19375 MHz) en modulation `NFM`.

## Installation sur la carte microSD

1. Copier `portapack/FREQMAN/PMR446.TXT` dans le dossier `/FREQMAN/` à la racine de la carte microSD du PortaPack.
   - Si le PortaPack est branché en USB en mode Mayhem, la commande `sd_over_usb` dans la console série (`/dev/ttyACM0`) permet de monter la carte SD directement sur le PC.
2. Sur le PortaPack :
   - Ouvrir **Scanner** ou **Recon** et charger la liste `PMR446`.
   - Régler le squelch et les gains (LNA / VGA) pour balayer les 16 canaux et écouter la voix en NFM.
   - Pour une vue spectre / waterfall sur toute la plage, utiliser **Looking Glass** autour de 446.0 - 446.2 MHz.

## Basculer vers le moniteur PC

Pour utiliser [hackrf/pmr446_multimonitor.py](../hackrf/pmr446_multimonitor.py) depuis le PC :
- Dans Mayhem, activer le mode **HackRF** (menu principal ou commande `hackrf` via `/dev/ttyACM0`) afin de redonner l'accès USB à `hackrf_transfer`.
