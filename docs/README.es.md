# Loomboard

**Un tablero de proyectos autoalojado para equipos pequeños de hardware: chat, tareas, piezas, decisiones y un editor compartido de esquemas de cableado en un solo lugar, con Claude trabajando dentro.**

[English](../README.md) · [Türkçe](README.tr.md) · [Deutsch](README.de.md) · Español · [Français](README.fr.md)

![Chat, Claude y el esquema compartido](images/hero.png)

Pensado para proyectos en los que cada conversación acaba en una pieza que comprar, una tarea que hacer o un cable que tender: electrónica del automóvil, swaps de motor, máquinas caseras, equipos pequeños de producto. Dos personas pueden dibujar el mismo esquema a la vez, un mensaje del chat se convierte en decisión o tarea con un clic, y Claude responde cuando se le pide, guarda cosas en el tablero y dibuja esquemas.

> **Se necesita una clave de la API de Claude.** Loomboard está construido sobre la API de Claude de Anthropic y no habla con ningún otro servicio. Sin una clave válida la aplicación muestra una pantalla de bloqueo.

## Funciones

| | |
|---|---|
| **Chat** | Mensajería en vivo, fotos, respuestas, reacciones, mensajes fijados, enlaces clicables, convertir un mensaje en decisión, tarea o nota |
| **Claude** | «Que responda Claude» o `@claude`: respuestas en streaming, guarda registros en el tablero, dibuja esquemas, lee fotos, búsqueda web opcional, límites de gasto mensuales por persona y en total |
| **Tareas** | Tablero de cuatro columnas, arrastrar y soltar, prioridad, fecha límite, listas de comprobación, responsable, avisos al asignar y el día de vencimiento |
| **Piezas** | Estado (por comprar, pedida, en stock, montada), proveedor, referencia, precio unitario, coste total, enlace a la hoja de datos, importación desde Excel / CSV / BOM de KiCad, exportación CSV |
| **Decisiones y notas** | Decisiones con sus motivos, vínculos entre registros, notas en cualquier registro |
| **Esquemas** | Esquemas de cableado compartidos: más de 40 símbolos, cajas y conectores con pines, cables de colores con trazado automático, sección y longitud, versiones, biblioteca de símbolos compartida, PNG / SVG / PDF |
| **Salidas del mazo** | Lista de cables (de/a), lista de corte, pinout de conectores, comprobación de pines libres, lista de piezas a partir del esquema |
| **Además** | Búsqueda en todos los proyectos (Ctrl+K), subproyectos, historial de quién hizo qué, instalable en el móvil (PWA), notificaciones push, tema claro y oscuro |
| **Idiomas** | English, Türkçe, Deutsch, Español, Français: cada persona elige el suyo; Claude responde en ese idioma |

<table>
<tr>
<td width="50%"><img src="images/wire-list.png" alt=""><br><sub>Lista de cables, lista de corte y comprobaciones a partir del esquema</sub></td>
<td width="50%"><img src="images/tasks.png" alt=""><br><sub>Tareas: prioridad, listas de comprobación, arrastrar y soltar</sub></td>
</tr>
<tr>
<td><img src="images/parts.png" alt=""><br><sub>Piezas: estado, precio, total</sub></td>
<td><img src="images/search.png" alt=""><br><sub>Ctrl+K: mensajes, tareas, piezas, esquemas</sub></td>
</tr>
</table>

## Inicio rápido

Necesitas Docker con Compose, un dominio, un cliente OAuth de Google y una [clave de la API de Claude](https://console.anthropic.com).

```sh
cp .env.example .env && chmod 600 .env     # rellena: dominio, contraseña de la base de datos, Google, Claude
docker compose up -d --build
docker compose exec app python -m app.admin add-user YOU@EXAMPLE.COM "Your Name" --admin
```

Opcional: carga el proyecto de ejemplo (electrónica de carrocería de un Mercedes W124 de 1986) para echar un vistazo:

```sh
docker compose exec -T app python -m app.admin import - --owner YOU@EXAMPLE.COM < examples/w124.json
```

- **El acceso** es solo con Google (OpenID Connect) y solo para los correos de la lista de permitidos, que el administrador gestiona dentro de la aplicación. En Google Cloud > APIs & Services > Credentials crea un cliente OAuth (Web application) con la URI de redirección `https://TU_DOMINIO/auth/google/callback`.
- **Certificado:** `TLS_MODE=local` genera un certificado autofirmado (aviso del navegador). Para uno real usa `TLS_MODE=cloudflare` y un `CLOUDFLARE_API_TOKEN` limitado a editar el DNS de tu zona (Let's Encrypt por DNS-01, sin abrir puertos).
- **Claude:** `ANTHROPIC_API_KEY` es obligatoria. `CLAUDE_MODEL` elige el modelo; `CLAUDE_USER_USD` y `CLAUDE_TOTAL_USD` son los límites mensuales en USD por persona y en total.
- Tras cambiar `.env` ejecuta `docker compose up -d` (`restart` no lo vuelve a leer).

### Publicarlo en internet

La forma recomendada es un Cloudflare Tunnel: no se abre ningún puerto en el router ni en el cortafuegos.

1. Cloudflare Zero Trust > Networks > Tunnels: crea un túnel y añade un public hostname con el servicio `http://app:8000`.
2. Añade `TUNNEL_TOKEN=...` y `COMPOSE_PROFILES=tunnel` a `.env` y ejecuta `docker compose up -d`.

### Móviles y notificaciones

Android / Chrome: menú > «Añadir a pantalla de inicio». iPhone / iPad: Safari > Compartir > «Añadir a pantalla de inicio». Las notificaciones se activan por dispositivo con el botón de la campana, abajo a la izquierda.

## Copias de seguridad

El servicio `backup` vuelca la base de datos en `BACKUP_DIR` cada noche a las 03:00, restaura el volcado en una base temporal y compara el número de filas; las fotos se archivan al lado. Las copias con más de `BACKUP_DAYS` días se eliminan. Las copias están en el mismo disco que el servidor; copia la carpeta a otro sitio con regularidad. Los comandos de restauración están en el [README en inglés](../README.md#backups).

## Seguridad

- Sin contraseñas: acceso solo con Google (OpenID Connect con `state`, `nonce`, PKCE, `email_verified`) más una lista de permitidos.
- La cookie de sesión es `__Host-`, HttpOnly, Secure, SameSite=Lax; el servidor solo guarda su hash.
- Cada endpoint de proyecto comprueba la pertenencia; quien no es miembro ni siquiera puede saber que el proyecto existe.
- CSP estricta; el texto de usuarios o del modelo nunca se muestra como HTML; comprobación de Origin en cada escritura y en el WebSocket.
- Límites de peticiones por dirección, límite de tamaño de petición, HSTS.
- Claude solo se llama desde el servidor con la clave del servidor; la clave nunca llega al navegador.

¿Has encontrado una vulnerabilidad? Escribe en privado al propietario del repositorio antes de abrir una incidencia pública.

## Desarrollo

```sh
./test.sh              # pruebas unitarias y una prueba de navegador con dos usuarios; nunca toca datos reales
OUT=dir ./test.sh      # además guarda capturas de pantalla en la carpeta
```

Las pruebas nunca llaman a la API real de Claude. La estructura del código se describe en el [README en inglés](../README.md#development). El proyecto empezó en turco: las rutas de URL, los ids de elementos y algunos códigos guardados siguen en turco; todo lo demás está en inglés.

### Añadir un idioma

Copia `web/locales/tr.json` y `server/app/locales/tr.json` con el código de tu idioma, traduce los valores y añade el código a `LANGS` en `web/js/i18n.js` y `server/app/i18n.py`.

Las traducciones, salvo el inglés y el turco, no las han escrito hablantes nativos. Si algo suena mal en tu idioma, una corrección del archivo de diccionario es muy bienvenida.

## Licencia

[GNU Affero General Public License v3.0](../LICENSE). Si ofreces una versión modificada a otras personas, debes ofrecerles su código fuente.

Copyright © 2026 Serhat Tunga Çalık
