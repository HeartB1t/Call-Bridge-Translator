# Call Bridge Translator

[English](../../README.md) · [Italiano](README.it.md) · [Español](README.es.md) · **Français** · [Deutsch](README.de.md) · [Português](README.pt.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Traduction en temps réel de vos appels vidéo (Zoom, Teams, Meet, WhatsApp pour Windows). Vous parlez votre
langue, votre interlocuteur entend la sienne. Par défaut, tout fonctionne sur votre propre PC.

## À quoi ça sert

Call Bridge Translator s'adresse à celles et ceux qui doivent travailler dans une langue qui n'est pas la leur : appels de
support, réunions avec des collègues étrangers, appels mixtes où certains parlent votre langue et d'autres non. Il
ne rejoint pas la réunion comme un bot et ne demande rien à l'autre partie : pour l'application d'appel, ce n'est
qu'un microphone.

## Comment ça marche

1. **Écoute.** Call Bridge Translator capte l'audio de l'appel et le transcrit avec Whisper. La traduction s'affiche en
   sous-titre sur une petite barre qui reste au-dessus des autres fenêtres.
2. **Traduction.** Chaque phrase est traduite par un modèle de langage qui tourne sur votre PC (Ollama), une phrase
   à la fois : les premiers mots arrivent sans attendre la fin d'une longue intervention.
3. **Voix.** Maintenez une touche, parlez dans votre langue, relâchez : la traduction est prononcée par une voix
   de synthèse (Piper) dans un microphone virtuel (VB-CABLE) que vous choisissez dans l'application d'appel.

En option : **mode interprète** (vous *entendez* aussi la traduction dans le casque, avec la voix d'origine en
fond), **voix directe** (sans la touche, votre vraie voix passe dans l'appel, pour ceux qui parlent votre langue),
**voix en fond** (votre vraie voix reste basse sous la traduction) et **Muet**. Ce sont des interrupteurs sur la
barre, expliqués par le bouton (i).

## Confidentialité

- **Local par défaut.** La reconnaissance, la traduction et la voix tournent sur votre PC. Rien ne sort tant que
  vous n'activez pas vous-même un service cloud (Claude pour la traduction, ElevenLabs pour la voix) avec votre
  propre clé.
- Avec la traduction Claude activée, adresses IP, noms d'hôte, noms d'utilisateur, e-mails, hachages et chemins sont
  masqués avant l'envoi et rétablis après la traduction.
- **La voix ElevenLabs reçoit le texte en clair**, car elle doit prononcer les vraies valeurs. Ne l'utilisez pas
  pour des appels contenant des données confidentielles.
- Les clés sont stockées dans le Gestionnaire d'informations d'identification de Windows. Les transcriptions sont
  désactivées par défaut. Le journal contient des états et des erreurs, jamais ce qui a été dit.
- Les modèles, voix et installateurs téléchargés sont vérifiés par des empreintes SHA-256 fixées ou des signatures
  numériques.
- **Blocage d'Internet** (facultatif, dans l'assistant d'installation ou dans Réglages › Confidentialité). Si vous
  l'activez, Windows ne laisse plus Call Bridge Translator se connecter à Internet et tout reste sur le PC. La voix et la
  traduction cloud ne fonctionnent plus, ni la recherche de mises à jour. Mieux vaut l'activer après avoir terminé
  l'installation et les premiers essais. Il se désactive au même endroit ; Windows demande l'autorisation
  d'administrateur.

## Langues

Les 100 langues reconnues par Whisper, avec des niveaux annoncés : **complet** (voix locale et contrôle des
nombres et des dates) pour l'italien, l'anglais, le français, l'allemand, l'espagnol et le portugais ; **voix
locale** pour 51 autres ; **sous-titres et traduction** pour les autres. Les réglages indiquent ce qui manque pour
la paire choisie. La qualité de traduction est mesurée pour l'italien,
l'anglais, le français, l'allemand et l'espagnol (au moins 9 phrases justes sur 10, chiffres et dates compris).
Toutes les autres langues, portugais et chinois compris, sont marquées **expérimentales** dans les listes :
vérifiez les phrases, surtout les jours, chiffres et dates.

**Interface en 200 langues.** Menus, boutons et messages existent en 200 langues (Paramètres > Langues). 103 sont des langues que Call Bridge Translator reconnaît aussi pendant les appels (les 100 de Whisper, plus le chinois traditionnel de Taïwan, le portugais européen et le serbe en alphabet latin). Les 97 autres sont **menus seulement** : vous pouvez les utiliser pour l'interface, mais un appel dans cette langue n'est pas reconnu ; dans la liste elles forment un groupe à part, avec une note qui le dit. L'italien est l'original ; toutes les autres langues ont été traduites par IA et aucune n'a encore été relue par un locuteur natif. 41 sont jugées fiables ; les 159 autres portent sous le menu la mention *à relire*, et un texte pas encore traduit s'affiche en anglais. Liste complète (appels oui ou menus seulement, sens d'écriture, police Windows, fiabilité) : [docs/INTERFACE-LANGUAGES.md](../INTERFACE-LANGUAGES.md).

## Configuration requise

- Windows 10 ou 11, 64 bits.
- Une carte graphique NVIDIA est recommandée (environ 1 s par phrase). Sans elle, cela fonctionne sur le
  processeur, plus lentement (environ 2 à 4 s par phrase).
- Un casque (avec des haut-parleurs, la traduction repartirait dans l'appel).
- Espace disque : environ 7 GB sans carte NVIDIA, 9-10 GB avec une carte de 4-8 GB, 12-13 GB avec une carte de 10 GB
  ou plus. L'installateur l'indique avant le téléchargement.
- Une connexion Internet uniquement pendant l'installation : 6-11 GB à télécharger, environ 20-35 minutes à
  50 Mbit/s.

## Installation

Téléchargez `CallBridgeTranslator-Setup-<version>.exe` depuis la page Releases et lancez-le (pas besoin de droits
administrateur, sauf pour le pilote audio). Il installe un Python privé, les bibliothèques, Ollama et le pilote
VB-CABLE, puis ouvre une configuration guidée pas à pas : micro et casque, modèle de traduction, voix, et quoi
choisir dans Zoom, Teams ou Meet. L'installateur n'est pas encore signé numériquement, Windows SmartScreen demande
donc une confirmation.

## Limites

- Windows uniquement.
- La traduction automatique et la reconnaissance vocale font des erreurs : les nombres et les dates sont vérifiés
  (pour les langues de niveau complet) et une phrase douteuse attend votre accord, mais vérifiez toujours ce qui
  compte.
- Le mode interprète nécessite un second câble virtuel (Hi-Fi Cable), à installer vous-même.
- L'usage professionnel de VB-CABLE nécessite une licence de VB-Audio (voir ci-dessous).

## Crédits

- Reconnaissance vocale : [faster-whisper](https://github.com/SYSTRAN/faster-whisper) avec les modèles Whisper d'OpenAI.
- Traduction : [Ollama](https://ollama.com) avec les modèles Qwen ; en option Claude (Anthropic).
- Voix : [Piper](https://github.com/rhasspy/piper) et ses voix ; en option ElevenLabs.
- Microphone virtuel : VB-CABLE de VB-Audio Software ([www.vb-cable.com](https://www.vb-cable.com)), donationware ;
  l'usage professionnel nécessite une licence de VB-Audio.

## En savoir plus

- Guide technique (en italien) : [docs/TECHNICAL-GUIDE.md](../TECHNICAL-GUIDE.md)
- Notes de version (en italien) : [CHANGELOG.md](../../CHANGELOG.md)
- Contenu de l'installateur et emplacement des données (en italien) : [PRIVACY.txt](../../PRIVACY.txt)
- Licence : [GPL-3.0 ou ultérieure](../../LICENSE), logiciel libre. Les voix, modèles et autres composants ont leurs propres licences : [docs/THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) (en anglais).
