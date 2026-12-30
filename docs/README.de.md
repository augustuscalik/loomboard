# Loomboard

**Ein selbst gehostetes Projektboard für kleine Hardware-Teams: Chat, Aufgaben, Teile, Entscheidungen und ein gemeinsamer Schaltplan-Editor an einem Ort, mit Claude mittendrin.**

[English](../README.md) · [Türkçe](README.tr.md) · Deutsch · [Español](README.es.md) · [Français](README.fr.md)

![Chat, Claude und der gemeinsame Schaltplan](images/hero.png)

Gemacht für Projekte, in denen aus jedem Gespräch ein Teil zum Bestellen, eine Aufgabe oder ein Kabel wird: Fahrzeugelektronik, Motorumbauten, Eigenbau-Maschinen, kleine Produktteams. Zwei Personen können gleichzeitig am selben Schaltplan zeichnen, eine Chatnachricht wird mit einem Klick zur Entscheidung oder Aufgabe, und Claude antwortet auf Wunsch, trägt Dinge ins Board ein und zeichnet Schaltpläne.

> **Ein Claude-API-Schlüssel ist erforderlich.** Loomboard baut auf der Claude API von Anthropic auf und spricht mit keinem anderen Dienst. Ohne gültigen Schlüssel zeigt die App einen Sperrbildschirm.

## Funktionen

| | |
|---|---|
| **Chat** | Live-Nachrichten, Fotos, Antworten, Reaktionen, angepinnte Nachrichten, anklickbare Links, Nachricht in Entscheidung, Aufgabe oder Notiz umwandeln |
| **Claude** | „Claude soll antworten“ oder `@claude`: gestreamte Antworten, Einträge ins Board, Schaltpläne zeichnen, Fotos lesen, optionale Websuche, monatliche Ausgabenlimits pro Person und insgesamt |
| **Aufgaben** | Board mit vier Spalten, Drag-and-drop, Priorität, Fälligkeit, Checklisten, Zuständige, Benachrichtigung bei Zuweisung und am Fälligkeitstag |
| **Teile** | Status (zu kaufen, bestellt, vorhanden, eingebaut), Lieferant, Teilenummer, Stückpreis, Gesamtkosten, Datenblatt-Link, Import aus Excel / CSV / KiCad-BOM, CSV-Export |
| **Entscheidungen und Notizen** | Entscheidungen mit Begründung, Verknüpfungen zwischen Einträgen, Notizen an jedem Eintrag |
| **Schaltpläne** | Gemeinsame Verdrahtungspläne: über 40 Symbole, Boxen und Stecker mit Pins, automatisch verlegte farbige Leitungen, Querschnitt und Länge, Versionen, gemeinsame Symbolbibliothek, PNG / SVG / PDF |
| **Kabelbaum-Ausgaben** | Leitungsliste (von/nach), Schnittliste, Steckerbelegung, Prüfung auf freie Pins, Stückliste aus dem Plan |
| **Außerdem** | Suche über alle Projekte (Strg+K), Teilprojekte, Verlauf (wer hat was getan), auf dem Smartphone installierbar (PWA), Push-Benachrichtigungen, helles und dunkles Design |
| **Sprachen** | English, Türkçe, Deutsch, Español, Français: jede Person wählt ihre eigene; Claude antwortet in dieser Sprache |

<table>
<tr>
<td width="50%"><img src="images/wire-list.png" alt=""><br><sub>Leitungsliste, Schnittliste und Prüfungen aus dem Plan</sub></td>
<td width="50%"><img src="images/tasks.png" alt=""><br><sub>Aufgaben: Priorität, Checklisten, Drag-and-drop</sub></td>
</tr>
<tr>
<td><img src="images/parts.png" alt=""><br><sub>Teile: Status, Preis, Summe</sub></td>
<td><img src="images/search.png" alt=""><br><sub>Strg+K: Nachrichten, Aufgaben, Teile, Pläne</sub></td>
</tr>
</table>

## Schnellstart

Benötigt werden Docker mit Compose, eine Domain, ein Google-OAuth-Client und ein [Claude-API-Schlüssel](https://console.anthropic.com).

```sh
cp .env.example .env && chmod 600 .env     # ausfüllen: Domain, Datenbankpasswort, Google, Claude
docker compose up -d --build
docker compose exec app python -m app.admin add-user YOU@EXAMPLE.COM "Your Name" --admin
```

Optional: das Beispielprojekt (Karosserieelektronik eines Mercedes W124 von 1986) zum Umsehen laden:

```sh
docker compose exec -T app python -m app.admin import - --owner YOU@EXAMPLE.COM < examples/w124.json
```

- **Anmeldung** nur über Google (OpenID Connect) und nur für E-Mail-Adressen auf der Zulassungsliste, die der Admin in der App pflegt. In Google Cloud > APIs & Services > Credentials einen OAuth-Client (Web application) mit der Weiterleitungs-URI `https://DEINE_DOMAIN/auth/google/callback` anlegen.
- **Zertifikat:** `TLS_MODE=local` erzeugt ein selbstsigniertes Zertifikat (Browserwarnung). Für ein echtes `TLS_MODE=cloudflare` und ein `CLOUDFLARE_API_TOKEN` setzen, das nur DNS in deiner Zone bearbeiten darf (Let's Encrypt über DNS-01, keine offenen Ports nötig).
- **Claude:** `ANTHROPIC_API_KEY` ist Pflicht. `CLAUDE_MODEL` wählt das Modell; `CLAUDE_USER_USD` und `CLAUDE_TOTAL_USD` sind die Monatslimits in USD pro Person und insgesamt.
- Nach Änderungen an `.env` `docker compose up -d` ausführen (`restart` liest sie nicht neu ein).

### Ins Internet stellen

Empfohlen ist ein Cloudflare Tunnel: Am Router oder an der Firewall werden keine Ports geöffnet.

1. Cloudflare Zero Trust > Networks > Tunnels: Tunnel anlegen und einen Public Hostname mit dem Dienst `http://app:8000` hinzufügen.
2. `TUNNEL_TOKEN=...` und `COMPOSE_PROFILES=tunnel` in `.env` eintragen, dann `docker compose up -d`.

### Smartphones und Benachrichtigungen

Android / Chrome: Menü > „Zum Startbildschirm hinzufügen“. iPhone / iPad: Safari > Teilen > „Zum Home-Bildschirm“. Benachrichtigungen werden pro Gerät mit der Glocke unten links eingeschaltet.

## Backups

Der Dienst `backup` sichert die Datenbank jede Nacht um 03:00 nach `BACKUP_DIR`, spielt die Sicherung testweise zurück und vergleicht die Zeilenzahlen; Fotos werden daneben archiviert. Sicherungen, die älter als `BACKUP_DAYS` Tage sind, werden gelöscht. Die Backups liegen auf derselben Platte wie der Server; kopiere den Ordner regelmäßig woandershin. Die Befehle zum Zurückspielen stehen im [englischen README](../README.md#backups).

## Sicherheit

- Keine Passwörter: Anmeldung nur über Google (OpenID Connect mit `state`, `nonce`, PKCE, `email_verified`) plus Zulassungsliste.
- Das Sitzungscookie ist `__Host-`, HttpOnly, Secure, SameSite=Lax; der Server speichert nur dessen Hash.
- Jeder Projekt-Endpunkt prüft die Mitgliedschaft; Nichtmitglieder erfahren nicht einmal, dass ein Projekt existiert.
- Strenge CSP; Text von Nutzern oder vom Modell wird nie als HTML ausgegeben; Origin-Prüfung bei jedem Schreibzugriff und beim WebSocket.
- Ratenbegrenzung pro Adresse, Begrenzung der Anfragegröße, HSTS.
- Claude wird nur vom Server mit dem Schlüssel des Servers aufgerufen; der Schlüssel erreicht den Browser nie.

Sicherheitslücke gefunden? Bitte zuerst privat an den Repository-Inhaber wenden, bevor ein öffentliches Issue entsteht.

## Entwicklung

```sh
./test.sh              # Unit-Tests plus ein Browsertest mit zwei Nutzern; berührt keine Live-Daten
OUT=dir ./test.sh      # schreibt zusätzlich Screenshots in den Ordner
```

Die Tests rufen nie die echte Claude API auf. Der Aufbau des Codes ist im [englischen README](../README.md#development) beschrieben. Das Projekt begann auf Türkisch: URL-Pfade, Element-IDs und einige gespeicherte Codes sind noch türkisch, alles andere ist englisch.

### Eine Sprache hinzufügen

`web/locales/tr.json` und `server/app/locales/tr.json` auf deinen Sprachcode kopieren, die Werte übersetzen und den Code in `LANGS` in `web/js/i18n.js` und `server/app/i18n.py` eintragen.

Die Übersetzungen außer Englisch und Türkisch stammen nicht von Muttersprachlern. Wenn etwas in deiner Sprache falsch klingt, ist eine Korrektur der Wörterbuchdatei sehr willkommen.

## Lizenz

[GNU Affero General Public License v3.0](../LICENSE). Wer eine veränderte Version für andere betreibt, muss ihnen deren Quellcode anbieten.

Copyright © 2026 Serhat Tunga Çalık
