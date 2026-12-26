# Cardputer + CC1101

Espace réservé pour un futur scanner Sub-GHz portable basé sur **M5Stack Cardputer** et un module **TI CC1101** (ex. Cap CC1101 & NFC ou module SPI DIY).

## Capacités et limites du CC1101

- **Bandes couvertes par la puce** : 300-348 MHz, 387-464 MHz (couvre 433 MHz et PMR446 à 446 MHz) et 779-928 MHz.
- **Principe de scan** : balayage séquentiel canal par canal avec lecture du registre `RSSI` (détection d'activité / S-mètre temps réel).
- **Limites par rapport au HackRF** : pas de capture IQ large bande simultanée et pas de démodulation audio NFM (le CC1101 est un transceiver de paquets numériques ASK/OOK, 2-FSK, GFSK, MSK).

## Pistes d'implémentation

- Utiliser un firmware existant comme **Bruce** pour le scan / analyseur Sub-GHz rapide ;
- Ou développer un firmware PlatformIO / Arduino dédié au balayage rapide des 16 canaux PMR446 avec affichage bargraph + dBm sur l'écran du Cardputer.
