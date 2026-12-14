# Call Bridge Translator

[English](../../README.md) · [Italiano](README.it.md) · **Español** · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Traducción en tiempo real de tus videollamadas (Zoom, Teams, Meet, WhatsApp para Windows). Tú hablas en tu
idioma y al otro lado escuchan el suyo. Por defecto, todo funciona en tu propio PC.

## Para qué sirve

Call Bridge Translator es para quien tiene que trabajar en un idioma que no es el suyo: llamadas de soporte, reuniones con
compañeros de otros países, llamadas mixtas en las que unos hablan tu idioma y otros no. No entra en la reunión
como un bot y no requiere nada del otro lado: para la aplicación de la llamada es solo un micrófono.

## Cómo funciona

1. **Escucha.** Call Bridge Translator captura el audio de la llamada y lo transcribe con Whisper. La traducción aparece como
   subtítulo en una pequeña barra que se queda por encima de las demás ventanas.
2. **Traducción.** Cada frase la traduce un modelo de lenguaje que funciona en tu PC (Ollama), una frase cada vez,
   así las primeras palabras llegan sin esperar al final de una intervención larga.
3. **Voz.** Mantienes pulsada una tecla, hablas en tu idioma y la sueltas: la traducción la dice una voz sintética
   (Piper) a través de un micrófono virtual (VB-CABLE) que eliges en la aplicación de la llamada.

Opcionales: **modo intérprete** (también *oyes* la traducción en los auriculares, con la voz original baja
debajo), **voz directa** (sin la tecla tu voz real va a la llamada, para quien habla tu idioma), **voz de fondo**
(tu voz real queda baja bajo la traducción) y **Silencio** (Mute). Todos son interruptores en la barra,
explicados por el botón (i).

## Privacidad

- **Local por defecto.** El reconocimiento, la traducción y la voz funcionan en tu PC. No sale nada salvo que tú
  actives un servicio en la nube (Claude para la traducción, ElevenLabs para la voz) con tu propia clave.
- Con la traducción de Claude activa, direcciones IP, nombres de host, usuarios, correos, hashes y rutas se
  enmascaran antes del envío y se restauran después de la traducción.
- **La voz de ElevenLabs recibe el texto sin enmascarar**, porque tiene que decir los valores reales. No la uses en
  llamadas con datos confidenciales.
- Las claves se guardan en el Administrador de credenciales de Windows. Las transcripciones están desactivadas por
  defecto. El registro contiene estados y errores, nunca lo que se ha dicho.
- Los modelos, voces e instaladores descargados se verifican con huellas SHA-256 fijadas o firmas digitales.
- **Bloqueo de Internet** (opcional, en la configuración guiada o en Configuración › Privacidad). Si lo activas,
  Windows ya no deja que Call Bridge Translator se conecte a Internet y todo se queda en el PC. Dejan de funcionar la voz y la
  traducción en la nube y la comprobación de actualizaciones. Conviene activarlo después de terminar la instalación
  y las primeras pruebas. Se desactiva desde el mismo sitio; Windows pide permiso de administrador.

## Idiomas

Los 100 idiomas que reconoce Whisper, con niveles declarados: **completo** (voz local y control de números y
fechas) para italiano, inglés, francés, alemán, español y portugués; **voz local** para otros 51; **subtítulos y
traducción** para el resto. La configuración indica qué falta para el par elegido. La calidad de la traducción
está medida para italiano, inglés, francés, alemán y español (al menos 9 frases correctas de 10, con cifras y
fechas). Los demás idiomas, portugués y chino incluidos, aparecen como **experimentales** en las listas: revisa
las frases, sobre todo días, cifras y fechas.

**Interfaz en 200 idiomas.** Menús, botones y mensajes existen en 200 idiomas (Ajustes > Idiomas). 103 son idiomas que Call Bridge Translator también reconoce en las llamadas (los 100 de Whisper, más chino tradicional de Taiwán, portugués europeo y serbio en alfabeto latino). Los otros 97 son **solo menús**: puedes usarlos para la interfaz, pero una llamada en ese idioma no se reconoce; en la lista están en un grupo aparte, con una nota que lo indica. El italiano es el original; todos los demás idiomas se tradujeron con IA y ninguno ha sido revisado todavía por un hablante nativo. 41 se consideran fiables; los otros 159 llevan bajo el menú la nota *por revisar*, y un texto aún no traducido aparece en inglés. Lista completa (llamadas sí o solo menús, dirección de escritura, fuente de Windows y fiabilidad): [docs/INTERFACE-LANGUAGES.md](../INTERFACE-LANGUAGES.md).

## Requisitos

- Windows 10 u 11 de 64 bits.
- Se recomienda una tarjeta gráfica NVIDIA (alrededor de 1 s por frase). Sin ella funciona en el procesador, más
  lento (unos 2-4 s por frase).
- Auriculares (con altavoces la traducción volvería a entrar en la llamada).
- Espacio en disco: unos 7 GB sin tarjeta NVIDIA, 9-10 GB con una tarjeta de 4-8 GB, 12-13 GB con una tarjeta de 10 GB
  o más. El instalador lo indica antes de descargar.
- Conexión a Internet solo durante la instalación: se descargan 6-11 GB, unos 20-35 minutos a 50 Mbit/s.

## Instalación

Descarga `CallBridgeTranslator-Setup-<versión>.exe` de la página Releases y ejecútalo (no necesita permisos de
administrador, salvo para el controlador de audio). Instala un Python privado, las bibliotecas, Ollama y el
controlador VB-CABLE, y luego abre una configuración guiada paso a paso: micrófono y auriculares, modelo de
traducción, voces y qué elegir en Zoom, Teams o Meet. El instalador todavía no tiene firma digital, por lo que
Windows SmartScreen pide confirmación.

## Limitaciones

- Solo Windows.
- La traducción automática y el reconocimiento de voz se equivocan: los números y las fechas se comprueban (en los
  idiomas de nivel completo) y una frase dudosa espera tu confirmación, pero revisa siempre lo importante.
- El modo intérprete necesita un segundo cable virtual (Hi-Fi Cable), que instalas tú.
- El uso profesional de VB-CABLE requiere una licencia de VB-Audio (ver abajo).

## Créditos

- Reconocimiento de voz: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) con los modelos Whisper de OpenAI.
- Traducción: [Ollama](https://ollama.com) con modelos Qwen; opcionalmente Claude (Anthropic).
- Voces: [Piper](https://github.com/rhasspy/piper) y sus voces; opcionalmente ElevenLabs.
- Micrófono virtual: VB-CABLE de VB-Audio Software ([www.vb-cable.com](https://www.vb-cable.com)), donationware;
  el uso profesional requiere una licencia de VB-Audio.

## Más información

- Guía técnica (en italiano): [docs/TECHNICAL-GUIDE.md](../TECHNICAL-GUIDE.md)
- Notas de versión (en italiano): [CHANGELOG.md](../../CHANGELOG.md)
- Qué contiene el instalador y dónde guarda los datos (en italiano): [PRIVACY.txt](../../PRIVACY.txt)
- Licencia: [GPL-3.0 o posterior](../../LICENSE), software libre. Voces, modelos y otros componentes tienen sus propias licencias: [docs/THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) (en inglés).
