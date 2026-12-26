# hamband-tools

Outils et configurations radio pour la surveillance et l'expérimentation sur les bandes PMR446 et Sub-GHz, organisés selon le matériel disponible.

## Structure du dépôt

- [hackrf/](hackrf/README.md) : moniteur Python (Tkinter) pour HackRF en mode USB (`hackrf_transfer`), réception large bande 16 canaux PMR446, audio NFM et émission WAV NFM demi-duplex.
- [portapack/](portapack/README.md) : listes de fréquences `FREQMAN` prêtes pour **PortaPack Mayhem** (microSD) et notes d'utilisation en autonome ou en mode HackRF USB.
- [cardputer/](cardputer/README.md) : notes d'architecture et préparation pour un scanner RSSI Sub-GHz sur **M5Stack Cardputer + CC1101**.

## Matériel couvert

| Matériel | Rôle dans le projet | Audio NFM | Large bande simultanée |
| --- | --- | --- | --- |
| **HackRF One (USB)** | Moniteur PC 16 canaux + TX WAV NFM | Oui | Oui (2 MS/s) |
| **HackRF + PortaPack (Mayhem)** | Scanner autonome (`FREQMAN` / `Looking Glass`) + mode HackRF USB | Oui | Oui |
| **Cardputer + CC1101** | Scanner RSSI / détection d'activité Sub-GHz portable | Non | Non (balayage) |

## Sécurité RF

- L'entrée RX d'un HackRF supporte au maximum **-5 dBm** : sur banc filaire, utiliser une atténuation adaptée.
- Respecter la réglementation locale sur les fréquences et puissances d'émission autorisées.
