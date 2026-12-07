# Die E-Mail-Fassung

Ein Schreiben mit `typ: email` im Frontmatter wird keine PDF-Seite, sondern eine `.eml`.
Dieselbe Quelle, dasselbe Profil, dieselbe Signatur wie im Brief — nur ein anderer Träger.
Warum das eine Ausgabe ist und kein Kanal, steht in
[ADR 0034](entscheidungen/0034-email-ist-ausgabe.md).

```bash
falzmarke email nachricht.md --html
```

Geschrieben werden bis zu drei Dateien mit demselben Stamm:

| Datei | Wofür | Wann |
|---|---|---|
| `.eml` | die Nachricht selbst, für das Mailprogramm | immer |
| `.html` | Vorschau zum Ansehen und Kopieren, mit Kopfzeile | mit `--html` |
| `.txt` | der Textteil allein | mit `--txt` |

Die `.html` ist **nicht** der HTML-Teil der Mail: Sie trägt zusätzlich einen Vorschaukopf mit
Empfänger und Betreff. Für Menschen, die eine `.eml` nicht öffnen können, ist sie die Brücke —
Text markieren, ins Mailprogramm einsetzen, fertig.

## Was in der Datei steht

```
multipart/mixed                     ← nur, wenn Anhänge dabei sind
└── multipart/alternative
    ├── text/plain    format=flowed, delsp=yes, quoted-printable
    ├── text/markdown nur mit --mit-quelle
    └── text/html     quoted-printable
└── application/pdf   je Anhang
```

Die Reihenfolge in `multipart/alternative` ist die Rangfolge von schlicht nach reich: Das
Mailprogramm zeigt den letzten Teil, den es darstellen kann. Steht HTML nicht am Ende, sehen
viele Empfänger den Textteil, obwohl beides da ist.

**Der Textteil ist nie base64.** Eine Mail, deren Text als base64 ankommt, ist in jedem
Rohansicht-Fenster unlesbar — und die Rohansicht ist das, was von einer `.eml` als Vorlage übrig
bleibt.

**`format=flowed` nach [RFC 3676](https://www.rfc-editor.org/rfc/rfc3676)**: Weiche Umbrüche tragen ein Leerzeichen am Zeilenende und
dürfen vom Empfängerprogramm neu umbrochen werden; Tabellen und Listenpunkte tragen ihre
Bedeutung in der Form und bleiben fest. Zeilen, die mit einem Leerzeichen beginnen, werden
gestopft (space-stuffing) und beim Lesen wieder entstopft. Geprüft wird das gegen die Umkehrung:
falten, entfalten, muss gleich sein.

## Was fehlt — und warum

| Nicht in der Datei | Grund |
|---|---|
| `Message-ID` | gehört dem Versender. Wer sie beim Erzeugen setzt, vergibt eine Kennung für eine Nachricht, die vielleicht nie abgeschickt wird. |
| ein Versandweg | falzmarke versendet nichts. Es gibt keinen Versandbefehl und keine Option, die sendet. |

`Bcc` steht dagegen in der Datei, wenn `bcc:` im Frontmatter gesetzt ist — aber **nicht** in der
`.html`-Vorschau: Die ist zum Herauskopieren gedacht, und eine sichtbare Zeile „Blindkopie“ wäre
das Gegenteil dessen, wofür das Feld da ist. `verify --email` misst beides: dass die Kopfzeile
auswertbar ist und dass keine ihrer Adressen im Text- oder HTML-Teil auftaucht. Ob ein
Mailprogramm die Zeile beim Weiterleiten übernimmt, entscheidet das Programm; der Befehl nennt
die Adresse beim Erzeugen eigens, damit man dort nachsieht.

`Date` stand bis #236 ebenfalls in dieser Tabelle, mit der Begründung, das Datum entstehe beim
Versand. Die trug nur unter der Annahme, das Mailprogramm übernehme die Datei als Entwurf und
setze den Zeitpunkt selbst — und die ist nach dem Protokoll unten falsch. Beim Weiterleiten baut
das Programm den zitierten Kopf aus den Feldern der Quelle; ein fehlendes `Date` erscheint dort
als `Datum: (null), (null)` und geht mit raus. Dazu führt
[RFC 5322](https://www.rfc-editor.org/rfc/rfc5322), Abschnitt 3.6, `orig-date` als Pflichtfeld. **Jede Nachricht trägt es jetzt.** Ist `SOURCE_DATE_EPOCH` gesetzt, gilt dieser
Wert — das ist der Weg zu einem reproduzierbaren Vergleich; sonst der Zeitpunkt der Erzeugung.

## Was ein Mailprogramm daraus macht

Eine `.eml` ist eine **Nachricht**, kein Entwurf. Gemessen am 27.08.2026 in Apple Mail 16.0,
Thunderbird 154.0 und Outlook für Mac 16.112.1: Alle drei öffnen die Datei in einem
**Lesefenster** — mit Antworten und Weiterleiten, ohne Senden-Knopf. Auch die dafür gedachte
Kopfzeile `X-Unsent: 1` ändert daran nichts; ausgerechnet Outlook, aus dessen Umfeld sie stammt,
befolgt sie in dieser Fassung nicht.

Wer aus der Datei eine ausgehende Mail machen will, hat zwei Wege:

- **Weiterleiten** — funktioniert in allen drei Programmen und übernimmt Text, HTML und Anlage.
- **Aus der `.html`-Vorschau kopieren** — dafür ist sie da, samt Vorschaukopf mit Empfänger und
  Betreff.

Das vollständige Protokoll mit Matrix und Gegenprobe:
[`docs/mailprogramme-2026-08-27.md`](mailprogramme-2026-08-27.md).

### Aus der Vorschau ins Mailprogramm: der Link

Die `.html`-Vorschau trägt unter An und Betreff einen Link **„Im Mailprogramm öffnen“**, seit
#108. Er ist für die Programme gedacht, die keine `.eml` öffnen: Gmail und Outlook im Browser,
die `--oeffnen` nicht erreicht. Ein Klick legt dort eine neue Nachricht an, mit Empfänger,
Kopie, Betreff und Text vorbelegt.

Was der Link nicht trägt, und warum:

| Nicht im Link | Grund |
|---|---|
| Anhänge | Ein `mailto:` kann keine tragen. |
| Formatierung | nur Klartext, wie im Textteil der Mail |
| die Signatur | Das Mailprogramm setzt seine eigene darunter; sie käme sonst doppelt an. |
| die Blindkopie | Die Vorschau ist zum Herauskopieren da, und ein Link nähme sie mit. Der Befehl nennt sie beim Erzeugen. |

**Die Länge ist begrenzt.** Keine Norm nennt eine Zahl, aber Firefox unter Windows kürzt einen
`mailto:`-Link bei rund 2 KB mit Absicht (Mozilla-Bug 253311), und für das klassische Outlook
gibt es eine Messung bei 2046 Zeichen. Über 2000 Zeichen nach der Kodierung baut die Vorschau
deshalb keinen Link, sondern sagt, dass die Nachricht zu lang ist — ein halb übernommener Text
wäre schlimmer als keiner. Die neun Beispiele liegen zwischen 516 und 1752 Zeichen.

In Gmail im Browser ist der Link gemessen (28.09.2026, Beispiel `email-antwort`, 676 Zeichen):
Empfänger, Betreff mit „—“ und „ö“ sowie alle Absätze kamen unverändert an, die Signatur nicht
doppelt. Outlook im Browser und das klassische Outlook für Windows stehen noch aus (#371).

### Den Entwurf bekommen: `--oeffnen`

```bash
falzmarke email nachricht.md --oeffnen
```

```
OK  geschrieben: nachricht.eml
OK  verify: 26/26 Prüfungen bestanden
OK  Entwurf angelegt: Thunderbird
HINWEIS  Thunderbird hat den Auftrag angenommen; nachgezählt ist nichts.
         Empfänger, Anhänge und Absender im Fenster prüfen.
```

Legt auf macOS einen **Entwurf** im Mailprogramm an — Absender, Empfänger, Kopie,
**Blindkopie**, Betreff, den HTML-Rumpf und alle Anhänge. Mit Senden-Knopf; gedrückt wird er von
einem Menschen (#263).

**Eine Antwort setzt das Fähnchen an der Ursprungsmail** (#549,
[ADR 0063](entscheidungen/0063-faehnchen-beim-antwortentwurf.md)). Trägt die Nachricht
`antwort_auf:`, setzt `--oeffnen` nach dem Entwurf `\Flagged` an genau der Mail im Eingang des
Absenderkontos, deren `Message-ID` dort steht, auch wenn ungewiss ist, ob der Entwurf liegt, oder
statt eines Entwurfs die Datei aufgeht. `aufraeumen` lässt die Mail dann liegen, auch wenn die
Antwort gesendet ist. Wer mit der Antwort abschließt, schreibt `erledigt: ja` ins Frontmatter: Dann
wird nichts gesetzt, und die Mail wird abgelegt, sobald eine Antwort mit `In-Reply-To` hinaus ist.
Der Entwurf im Postfach trägt den Bezug. Ob ein Verfassen-Fenster ihn übernimmt, ist nur für
Outlook für Mac gemessen (dort nicht, 11.09.2026); ohne Bezug legt `aufraeumen` die Mail nie ab.
Ein Fähnchen, das ein früherer Entwurf ohne `erledigt` schon gesetzt hat, bleibt stehen, bis du es
entfernst.

| Zeile | heißt |
|---|---|
| `OK  Fähnchen gesetzt an „…“` | gesetzt und am Server nachgelesen |
| `OK  Fähnchen stand schon an „…“` | war schon da, unverändert |
| `HINWEIS  erledigt: ja — kein Fähnchen gesetzt` | gewollt, nichts geändert; ein früher gesetztes bleibt |
| `HINWEIS  Fähnchen nicht gesetzt: <Grund>` | nicht im Eingang, mehrdeutig, Postfach nicht erreichbar … — von Hand setzen, wenn die Mail bleiben soll |

Nur dieses eine Flag, nur hinzufügen, an einer Mail. Entfernt wird es nie. Liegt die Ursprungsmail
nicht im Eingang oder tragen mehrere dieselbe `Message-ID`, wird nichts geändert. Ein Fehler beim
Setzen hält den Entwurf nicht an und ändert den Exit-Code nicht. Eine Antwort, die direkt in
Thunderbird geschrieben wird, bekommt kein Fähnchen; dort bleibt es Handarbeit.

**Welches Programm.** Seit dem 13.10.2026 ist es **Thunderbird**, wenn es installiert ist
([ADR 0049](entscheidungen/0049-entwurf-in-thunderbird.md)). Der Entwurf entsteht über dessen
Befehlszeile (`-compose`), und `from=` wählt dort die Identität — der Absender stimmt. Outlook
für Mac kommt nur noch auf Wahl:

```bash
falzmarke email nachricht.md --programm outlook
```

`--programm` schließt `--oeffnen` ein. Der Grund für die Wahl statt einer Reihenfolge: Outlook
ist oft installiert, aber ohne Lizenz, und das neue Outlook zeigt der Programmsteuerung kein
Konto — „fehlt“ träfe nie zu, und jede Reihenfolge landete dort. Fehlt Thunderbird, wird die
`.eml` übergeben, nicht Outlook gestartet.

**Was Thunderbird nicht zurückmeldet.** Keine Kennung, keine Zählung: Exit 0 heißt
„angenommen“, nicht „Fenster offen“. Geprüft wird deshalb vor dem Aufruf, dass die
`-compose`-Zeile alles trägt — gelesen so, wie Thunderbird sie liest —, und danach sagt der
Befehl, dass nichts nachgezählt ist. Drei Grenzen gehören dazu: Ein einfaches Anführungszeichen
in Betreff, Rumpf oder Dateinamen wird zum Apostroph ’ (ob Thunderbird `'` im Wert übersteht,
ist nicht gemessen); ein **Komma im Dateinamen** eines Anhangs ist ein Fehler mit Rückfall auf
die Datei (Thunderbird trennt die Anhänge am Komma); und die Anhänge bleiben in einem Ordner
`falzmarke-entwurf-…` im Temporärverzeichnis liegen, den der Befehl nennt — Thunderbird liest
sie erst beim Senden oder Speichern. Läuft Thunderbird nicht, wird es mit dem Auftrag gestartet;
das ist nicht gemessen, der Befehl meldet den Entwurf als ungewiss und schiebt keine Datei nach.

Das **Logo der Signatur** fährt als `data:`-URI im Rumpf mit — `-compose` kennt die
`cid:`-Teile der `.eml` nicht, und ohne die Umwandlung stand im Entwurf ein kaputtes Bild
(gemessen 13.10.2026). Damit zählt das Logo zur Länge des Befehls: Über 900 000 Byte wird nicht
aufgerufen (ARG_MAX auf macOS ist 1 MB), der Befehl nennt die Länge und übergibt die Datei. Die
rot gepunkteten Linien um die Tabellen im Entwurf sind die Anzeige des Editors für rahmenlose
Tabellen, nicht Teil der Mail (erwartet, ungemessen). Übergeben wird nur der Inhalt von
`<body>`, auf einer Zeile: Thunderbird macht aus jedem Zeilenumbruch im Rumpf einen
Zeilenumbruch im Entwurf — ein Tag über zwei Zeilen zerfiel zu sichtbarem Text, die Hülle der
Datei zu zehn Leerzeilen (gemessen 13.10.2026).

**Die Signatur steht nur einmal im Entwurf** (ADR 0050). Thunderbird setzt die Signatur der
Identität selbst unter den Rumpf. Trägt die Identität mit der Absenderadresse eine — eine
angehängte Signaturdatei, die sich lesen lässt, oder einen Signaturtext —, lässt der Befehl die
Signatur aus dem Profil aus dem Rumpf weg und sagt in einer Zeile, welche Identität und welche
Datei sie liefert. Nachgesehen wird in `prefs.js` und `user.js` des Standardprofils unter
`~/Library/Thunderbird` (`user.js` gewinnt, wie in Thunderbird); gelesen, nie geschrieben. Lässt
sich die Identität nicht bestimmen, bleibt die Signatur im Rumpf, und der Hinweis von früher
steht da, mit dem Grund. Die `.eml` und die `.html` tragen die Signatur immer.

Alles Folgende zum Nachzählen, zum Konto und zur Warnzeile `ABSENDER PRÜFEN: …` gilt für den
**Outlook-Weg** (`--programm outlook`). Der Thunderbird-Weg kennt eine Zeile mit demselben
Anfang, `ABSENDER PRÜFEN  Entwurf offen in Thunderbird …` (zwei Leerzeichen statt Doppelpunkt,
#482). Sie steht anstelle von `OK  Entwurf offen`, ist **nicht** die letzte Zeile — danach können
`NICHT GEPRÜFT`- und `HINWEIS`-Zeilen folgen — und steht in der Tabelle im Abschnitt „Der
Entwurf im Postfach geht auf: die Entwurfsbrücke“.

**Warum nicht einfach die Datei?** Weil eine `.eml` kein Entwurf ist. Der Befund oben gilt
unverändert: In Apple Mail, Thunderbird und Outlook für Mac erscheint sie als Lesefenster, und
`X-Unsent: 1` ändert daran nachweislich nichts. Wer die Nachricht abschicken will, braucht
deshalb mehr als eine Dateiübergabe.

**Was es zusagt:** Die Nachricht steht als ausgehende Nachricht im Programm, und ihre Anzahl an
Empfängern, Kopien, Blindkopien und Anhängen ist am fertigen Objekt **nachgezählt** — ein Anhang
oder eine Blindkopie, die das Programm stillschweigend fallen ließe, fällt auf.

**Der Absender.** Das Skript legt den Entwurf auf das Konto, dessen Adresse in `email.absender`
steht (#305). Ohne das nahm Outlook sein Standardkonto, und wer mehrere Konten hat, verschickte vom
falschen Postfach. Welches Konto der Entwurf tatsächlich trägt, liest das Skript am fertigen
Objekt zurück; weicht es ab oder bietet Outlook keins an, entsteht der Entwurf trotzdem, und die
**letzte Zeile** der Ausgabe lautet `ABSENDER PRÜFEN: …`.

Belegt ist das nur für das **klassische Outlook** (gemessen am 13.09.2026, Outlook für Mac
16.112.4, am Fenster bestätigt). Im **neuen Outlook** sieht die Programmsteuerung kein einziges
Konto: Der Entwurf liegt dort immer auf dem Standardkonto, und die Warnzeile erscheint bei jeder
Mail, deren Profil eine andere Adresse nennt. `sender` statt `account` hilft dort nicht — der
Wert wird angenommen und zurückgelesen, das Fenster zeigt trotzdem ein anderes Konto.

Die Blindkopie kam erst mit #272 dazu. Bis dahin las der Entwurfsweg nur `To` und `Cc`: Sie stand
in der `.eml`, `verify --email` hatte sie gemessen — und im Entwurfsfenster fehlte sie. Eine
Zeile, die nie da war, vermisst niemand.

**Was es nicht zusagt:**

- **Windows und Linux.** Dort bleibt es bei der Dateiübergabe. Ein Weg über COM ist ungemessen,
  und was ungemessen ist, wird nicht behauptet (#108).
- **Apple Mail.** Der `content` einer ausgehenden Nachricht nimmt dort keinen HTML-Rumpf an.
  Statt eine Nachricht ohne ihre Auszeichnung anzulegen, wird die Datei übergeben.
- **Was das Programm selbst hineinschreibt.** Outlook setzt die **Signatur des Kontos** in den
  Entwurf. Trägt das Profil eine eigene, steht sie zweimal darin — der Befehl sagt das beim
  Anlegen. Messen kann er es nicht: Es geschieht nach seinem letzten Handgriff. Für Thunderbird
  sieht er seit ADR 0050 in den Einstellungen der Identität nach (siehe oben).

Vier Eigenschaften, die dazugehören:

- **Nur auf Verlangen.** Ohne das Flag passiert nichts — sonst risse eine Serie von dreißig
  Nachrichten dreißig Fenster auf.
- **Erst nach der Prüfung.** Was `verify --email` nicht besteht, wird in kein Fenster gelegt.
- **Der Rückfall ist der alte Weg.** Kein Thunderbird, keine Automations-Berechtigung für
  Outlook (macOS fragt beim ersten Mal), fremde Plattform: Dann wird die `.eml` übergeben wie
  vorher.
- **Ein Fehlschlag ist kein Fehler des Befehls.** Er meldet sich auf der Fehlerausgabe, nennt den
  Pfad und lässt den Exit-Code bei 0. Ausnahme `--kein-fenster` (#441): Dort gibt es nur den
  Postfach-Entwurf. Liegt keiner, heißt es `KEIN ENTWURF  <Grund>` mit Exit 3, und weder
  `-compose` noch die Datei gehen auf. Eine Schleife soll sehen, dass nichts liegt.
  Darunter steht eine Zeile, die mit `URSACHE  vorübergehend` oder `URSACHE  dauerhaft` beginnt
  (#505). Maßgeblich ist das erste Wort nach `URSACHE`, der Rest der Zeile ist Erläuterung.
  Vorübergehend sind ein Proxy, der nicht antwortet, eine abgerissene Leitung, ein Netz, das
  gerade nicht trägt, ein Zeitlimit und ein Mailprogramm, das nicht antwortet: Der nächste Lauf
  kann gelingen. Alles andere ist dauerhaft (abgeschaltet, `CI`, kein Mailprogramm, Anmeldung
  abgelehnt, kein Entwürfe-Ordner, ein unbekannter Hostname in `FALZMARKE_GESENDET_IMAP`, ein Port
  außerhalb von 1 bis 65535, eine fehlende Berechtigung) und bleibt, bis jemand die Ursache behebt.
  Was sich nicht sicher zuordnen lässt, gilt als dauerhaft. Zwei Grenzfälle sind so entschieden
  (#540): Ein vertippter Port, auf dem niemand lauscht, meldet sich als vorübergehend, weil er von
  außen aussieht wie ein Proxy, der gerade nicht läuft. Ein unbekannter Hostname bleibt dauerhaft,
  auch wenn macOS dieselbe Meldung womöglich ohne Netz gibt (ungemessen). Das betrifft jeden
  Hostnamen, auch einen im eigenen Netz; eine IP wie die Vorgabe `127.0.0.1` wird nicht aufgelöst.
  Wer in einer Schleife aufruft, liest diese Zeile statt des Wortlauts im Grund; die Zeile
  `KEIN ENTWURF` selbst bleibt unverändert.
  `--kein-fenster` schließt `--oeffnen` ein, wie `--programm` (#538): Ohne `--oeffnen` endete der
  Schalter bis dahin mit Exit 0, ohne Entwurf und ohne Hinweis. Damit sieht `--kein-fenster`
  allein auch vorher im Gesendet-Ordner nach, wie `--oeffnen`
  ([ADR 0051](entscheidungen/0051-gesendet-sperre-und-postfach-entwurf.md)): Ging dieselbe
  Nachricht in den letzten 24 Stunden schon hinaus, heißt es `SCHON GESENDET` oder
  `GEÄNDERTE FASSUNG`, es entsteht kein Entwurf, und der Befehl endet mit **Exit 4**, nicht 3.
  Wer sie wirklich noch einmal will, ruft mit `--trotz-gesendet` erneut auf.
  `--kein-fenster` geht nicht mit `--programm outlook` (Exit 1): Outlook legt einen Entwurf nur
  mit Fenster an. Bleibt das Ablegen ungewiss (`HINWEIS … das Ablegen blieb ungewiss`), endet der
  Befehl auch mit `--kein-fenster` mit Exit 0, aber ohne `OK  Entwurf liegt in`. Ein erneuter
  Aufruf ist dann nicht nötig, ein Blick in „Entwürfe“ schon. Wer nur den Exit-Code liest, hält den
  Lauf für erledigt; der Abholer in siluri-angebote prüft deshalb auf die `OK`-Zeile, legt die
  Datei ohne sie nach `_fehler/` und versucht es nie von selbst neu (siluri-angebote#206).

Auf einem Rechner ohne Bildschirm wird gar nicht erst gestartet. Ob einer da ist, entscheidet
`oeffnen.kein_bildschirm` in dieser Reihenfolge: `FALZMARKE_OEFFNEN=immer` überstimmt alles
Weitere, `FALZMARKE_OEFFNEN=nie` heißt „ohne Bildschirm“, danach ein gesetztes `CI` (außer `0`
und `false`), zuletzt **nur unter Linux und FreeBSD** eine Sitzung ohne `DISPLAY` und ohne
`WAYLAND_DISPLAY`. Unter macOS und Windows zählt `DISPLAY` nicht; auf dem Mac fehlt es im
Normalfall, und ein Bildschirm ist trotzdem da. `FALZMARKE_ENTWURF=nie` schaltet **nur den
Entwurf** ab und lässt die Dateiübergabe stehen; `FALZMARKE_OEFFNEN=nie` schaltet beides ab.
Mit `--kein-fenster` gibt es keine Dateiübergabe. Zwei Lagen enden dort mit
`KEIN ENTWURF  <Grund>` und Exit 3, und sie sind nicht dieselbe:

- **Ohne Bildschirm** (`FALZMARKE_OEFFNEN=nie`, gesetztes `CI`, unter Linux oder FreeBSD weder
  `DISPLAY` noch `WAYLAND_DISPLAY`): Es kann nichts aufgehen, also fragt der Befehl auch den
  Gesendet-Ordner nicht. Exit 3, selbst wenn die Nachricht schon hinausging. Ein Mac ohne
  `DISPLAY` gehört nicht dazu: Dort wird der Gesendet-Ordner gefragt, und eine schon gesendete
  Nachricht endet mit Exit 4.
- **Entwurf abgeschaltet** (`FALZMARKE_ENTWURF=nie`): Das ist kein Rechner ohne Bildschirm, nur
  der Entwurf fällt weg. Der Gesendet-Ordner wird vorher trotzdem gefragt. Ging die Nachricht
  schon hinaus, endet der Befehl mit Exit 4, sonst mit `KEIN ENTWURF  FALZMARKE_ENTWURF=nie ist
  gesetzt` und Exit 3.

**Kein Versand.** Es gibt im Paket keinen Weg, eine Nachricht abzuschicken — auch nicht im
Steuerskript. ADR 0034 gilt unverändert, und ein Test misst es am ganzen Paket.

Die Begründung, wo die Grenze verläuft und warum sie sich am 08.09.2026 um ein Glied verschoben
hat, steht in [ADR 0038](entscheidungen/0038-oeffnen-ist-kein-versand.md).

### Der Entwurf im Postfach geht auf: die Entwurfsbrücke

Liegt der Entwurf im Ordner „Entwürfe“ (ADR 0051), öffnet ihn das Thunderbird-Add-on unter
`thunderbird/entwurfsbruecke/` so, wie „Entwurf bearbeiten“ es tut. Nach dem Senden räumt
Thunderbird den Entwurf in der Regel selbst weg, zugesagt ist das nicht
([ADR 0062](entscheidungen/0062-ueberholte-entwuerfe-wegraeumen.md)); ein Fenster aus `-compose`
ließe ihn immer liegen.

```
OK  Entwurf liegt in „Entwürfe“ von ich@example.de: Nachtrag
OK  Entwurf offen in Thunderbird: Nachtrag
OK  Empfänger im Fenster wie in der Nachricht: An 1, Cc 0, Bcc 1
```

| Zeile | Was zu tun ist |
|---|---|
| `OK  Entwurf offen in Thunderbird` | nichts, das Fenster steht |
| `OK  Empfänger im Fenster wie in der Nachricht` | nichts, An, Cc und Bcc im Fenster sind die der Nachricht |
| `EMPFÄNGER PRÜFEN  Entwurf offen in Thunderbird …` statt `OK` | das Fenster zeigt andere Empfänger als die Nachricht, der Befund steht dabei: vor dem Senden richten, oder das Fenster schließen und den Entwurf unter „Entwürfe“ neu öffnen |
| `NICHT GEPRÜFT  Empfänger im Fenster: <Grund>` | das Add-on konnte sie nicht lesen (Fassung vor 0.3.8, oder das Fenster lud noch): An, Cc und Bcc selbst mit dem Entwurf vergleichen |
| `OK  Absender im Fenster: <Adresse>` | nichts. Steht ein Zusatz dabei, schickt das Fenster von einer anderen Identität desselben Kontos (Alias) |
| `ABSENDER PRÜFEN  Entwurf offen in Thunderbird …` statt `OK` | das Fenster schickt von einer Identität, die laut `prefs.js` nicht zum Konto der Nachricht gehört, oder die Nachricht stammt von einer Adresse, die in keinem Konto steht, während das Fenster von einer Identität eines Kontos schickt: im Fenster unter „Von“ richten. `entwurf-oeffnen` endet mit Exit 3. Nicht die letzte Zeile, und nicht dieselbe wie `ABSENDER PRÜFEN: …` auf dem Outlook-Weg |
| `NICHT GEPRÜFT  Absender im Fenster: <Grund>` | das Fenster nennt eine andere Adresse, und das Thunderbird-Profil kennt keine der beiden: „Von“ selbst ansehen |
| `NICHT GEPRÜFT …` oder `OK …` neben einem `PRÜFEN` | die eine Prüfung fand eine Abweichung, und die Zeile der anderen sagt, ob sie verglich und bestand. Beide Zeilen gelten |
| `HINWEIS  Es geht kein Fenster auf` + `Entwurfsbrücke: <Grund>` | den Entwurf unter „Entwürfe“ öffnen |
| `HINWEIS  Fenster ungewiss` | in Thunderbird nachsehen, **nicht** noch einmal öffnen |
| `KEIN ENTWURF  <Grund>` (Exit 3, nur mit `--kein-fenster`) | es liegt kein Entwurf, weder Fenster noch Datei sind aufgegangen: Grund beheben (meist der IMAP-Proxy) und erneut aufrufen |
| `URSACHE  vorübergehend …` / `URSACHE  dauerhaft …` (unter `KEIN ENTWURF`) | das erste Wort nach `URSACHE` zählt, der Rest erläutert. Vorübergehend: später erneut aufrufen; dauerhaft: erst die Ursache beheben, ein neuer Aufruf ändert nichts |

Einen Entwurf, der schon liegt, öffnet `falzmarke entwurf-oeffnen --absender <adresse>
--betreff <teil>` (oder `--uid`); ohne beides listet der Befehl die Entwürfe und nennt die
Fassung des Add-ons. Geöffnet wird nur, wenn das Thunderbird-Profil für die Adresse genau einen
Entwürfe-Ordner im eigenen Konto nennt, sonst steht `NICHT GEÖFFNET` da. Installieren und Updates:
[docs/entwurfsbruecke.md](entwurfsbruecke.md). Warum ein Add-on und
was es nicht kann: [ADR 0054](entscheidungen/0054-entwurfsbruecke-in-thunderbird.md).

### Was aus dem Entwurf wurde: `status`

`email --oeffnen` trägt jeden Entwurf, den es ins Postfach legt, ins Entwurfsbuch ein
(`~/.local/state/falzmarke/entwuerfe.jsonl`; `FALZMARKE_ENTWURFSBUCH=<pfad>` legt es woanders hin,
`=nie` schaltet es ab). `falzmarke status` gleicht Buch, Postfach und das Tagebuch der
Entwurfsbrücke ab. `status` liest nur; das Wegräumen macht `aufraeumen --entwuerfe`:

```
OK  ich@example.de: 1 in „Entwürfe“, 2 im Entwurfsbuch, 37 Mails der letzten 14 Tage in „Gesendet“ angesehen, 5 Tagebucheinträge
WARTET       25.10. 10:12  „Nachtrag“ → kunde@example.org · liegt in „Entwürfe“ (UID 812)
GESENDET     24.10. 16:40  „Angebot“ → kunde@example.org · 24.10. 16:52, Text geändert · BELEGT
             Tagebuch: geöffnet 24.10. 16:41 · gesendet 24.10. 16:52
```

| Zeile | heißt |
|---|---|
| `WARTET` / `OFFEN` | liegt in „Entwürfe“; `OFFEN`: gerade in einem Fenster |
| `SCHON RAUS` | liegt noch, derselbe Text ging aber schon hinaus: **nicht** senden. Sticht `OFFEN` — steht ein Fenster offen, sagt das dieselbe Zeile |
| `GESENDET` | ging hinaus, „Text unverändert“ oder „Text geändert“ (`--diff` zeigt was) |
| `ERSETZT` | ein neuerer Entwurf mit demselben Betreff liegt an seiner Stelle |
| `GELÖSCHT` | liegt im Papierkorb — dorthin legt ihn auch ein anderes Mailprogramm nach dem Senden; ging derselbe Betreff mit anderem Text hinaus, nennt die Zeile das |
| `VERSCHWUNDEN` | nirgends; die Zeile nennt, wo gesucht wurde |
| `HINWEIS  … — nur einen senden` | zwei gleiche Entwürfe liegen |
| `HINWEIS  … Zeilen im Entwurfsbuch sind unlesbar` | das Buch ist beschädigt; über diese Entwürfe sagt `status` nichts |
| `HINWEIS  … das Ablegen blieb ungewiss` | ob der Entwurf im Postfach liegt, ist offen — nachsehen, **nicht** neu anlegen |
| `NICHT GEPRÜFT` (Exit 3) | Postfach nicht erreichbar, über die Entwürfe ist nichts gesagt — die beiden `HINWEIS`-Zeilen darüber stehen trotzdem, sie kommen aus dem Buch |

Eine Buchzeile kommt ganz oder nicht an, und der Mailtext wird über 32 KiB gekappt; dann sagt die
Zeile „Text im Buch gekappt — verglichen ist nur sein Anfang“ statt „Text geändert“. Was sich
nicht lesen lässt, wird gezählt und genannt, statt die Zahl im Kopf kleiner zu machen
([ADR 0055](entscheidungen/0055-entwurfsbuch-status-und-sperre.md), Punkt 1).

`BELEGT` steht, wo Postfach und Tagebuch beide „gesendet“ sagen — auch hinter `SCHON RAUS`, wo
es die Warnung „nicht noch einmal senden“ um eine zweite Quelle verstärkt. Hinter `GELÖSCHT`
steht es nicht: Dass derselbe Betreff mit anderem Text hinausging, belegt für diesen Entwurf
nichts. Entwürfe, die nicht über falzmarke entstanden, zeigt `status` nur, solange sie in
„Entwürfe“ liegen.

Eine Mail in „Gesendet“ zählt nur, wenn ihr Absender eine Identität des Thunderbird-Profils ist,
gleich welches Kontos. Eingegangene Post, die eine Regel oder eine Hand dorthin legt, macht keinen
Entwurf zu `SCHON RAUS` und keinen verschwundenen zu `GESENDET`. Die `OK`-Zeile sagt dann
„37 Mails … angesehen (2 mit fremdem Absender übergangen)“, unter `--json` steht die Zahl in
`fremde`. Lassen sich die Identitäten nicht lesen, zählt jede Mail wie bisher, und ein
`HINWEIS  Identitäten des Profils nicht gelesen (…)` nennt, wie viele einen anderen Absender
tragen. Dieselbe Regel gilt für die Sperre bei `email --oeffnen` und in der Entwurfsbrücke
([ADR 0051](entscheidungen/0051-gesendet-sperre-und-postfach-entwurf.md), Nachtrag 04.11.2026).
Nennt `From` mehrere Adressen, genügt eine eigene. Der Absender des Entwurfs zählt immer, auch
wenn das Profil ihn nicht führt. Wer über Webmail oder das Telefon von einem Alias sendet, den
Thunderbird nicht als Identität kennt, legt ihn dort als Identität an. Sonst gilt diese Mail in
„Gesendet“ als fremd und sperrt nicht.

Welchem Konto ein offenes Fenster gehört, sagt das Add-on: Es meldet ab 0.3.0 die Absenderadresse
des Fensters. Geraten wird sie **nicht** mehr aus der Adresse der Nachricht — deren Autoritätsteil
trägt den IMAP-Anmeldenamen, und der muss die E-Mail-Adresse nicht enthalten. Heißt der Login
`m0123456`, konnte `OFFEN` dort vorher überhaupt nicht entstehen. Meldet ein älteres Add-on keine
Adresse, hängt die Zuordnung an der UID allein; die Adresse entscheidet dann nur noch, wenn zwei
Fenster dieselbe UID nennen ([ADR 0060](entscheidungen/0060-anker-der-zuordnung.md), Nachtrag
29.10.2026).

Meldet das Fenster eine andere Adresse, entscheiden die Identitäten des Kontos in `prefs.js`
(#466). Eine davon ist ein Alias: Das Fenster gilt als sicher zugeordnet, und die Zeile sagt
„unter „…“, einer Identität desselben Kontos“. Eine Adresse außerhalb des Kontos gehört zu einem
anderen Konto, und der Entwurf heißt `WARTET`. Sagt das Profil nichts über das Konto, zählt das
Fenster nur über die UID, und ein `HINWEIS  Identitäten des Kontos nicht gelesen (…)` nennt den
Grund. Unter `--json` trägt das Fenster eines Alias das Feld `"alias_des_kontos": true` (in
`entwuerfe[].fenster`, neben dem, was das Add-on meldet), und `fenster_nur_uid` ist dort `false`.
Das letzte Wort vor dem Verschieben hat `aufraeumen --entwuerfe`: Unmittelbar vor dem Zug hält
**jedes** offene Fenster mit dieser UID den Entwurf, ohne Blick auf die Identität. Ein Alias, den
`prefs.js` noch nicht kennt, verliert seinen Entwurf so nicht (ADR 0060, Nachtrag 04.11.2026).

Gelesen wird das Thunderbird-Profil, in dem der Socket der Brücke liegt — bei gesetztem
`FALZMARKE_BRUECKE_SOCKET` also ein anderes als das Standardprofil. Das gilt für das Tagebuch,
für die Identitäten des Kontos und für die Absenderprüfung im Fenster. Liegt dort kein Tagebuch,
nennt der Hinweis das Profil beim Namen: `kein Tagebuch im Thunderbird-Profil „…“`. Vorher stand
dort nur „kein Tagebuch“, und das klang nach einem zu alten Add-on statt nach dem falschen Profil.

Ab 0.2.0 hält die Entwurfsbrücke außerdem das Senden an, wenn derselbe Text in den letzten 14
Tagen schon an einen dieser Empfänger ging. Bei einem Entwurf oder einer neuen Mail gilt das auch
für denselben Betreff mit anderem Text in den letzten 24 Stunden. Thunderbird fragt dann, „Nicht
senden“ ist vorgewählt. Kann das Add-on nicht prüfen, geht die Mail hinaus, und das Tagebuch hält
es fest ([ADR 0055](entscheidungen/0055-entwurfsbuch-status-und-sperre.md)). Ab 0.3.9 übergeht es
dabei Mails, deren Absender keine Identität dieses Thunderbird ist (#434).

**Wo die Sperre aufhört.** „Derselbe Text“ setzt genug Text voraus. Ein Textkern — alles bis zur
Grußformel — zählt erst ab **20 Zeichen Textkern**, und ein eigener Text, der bloß der Anfang der
gesendeten Mail ist, erst ab **80 Zeichen Anfang**. Darunter vergleicht die Regel nichts, und das
ist Absicht: Eine leere Nachricht gliche jeder anderen leeren, und „Hallo Paula, danke!“ steht am
Anfang vieler verschiedener Mails. Die Folge ist eine Lücke. Eine kurze Mail — „Anbei die
Rechnung, viele Grüße“ — fällt unter beide Schwellen und wird damit nur von der Betreff-Regel
erfasst: 24 Stunden, und nur bei einem Entwurf oder einer neuen Mail. Wer sich auf die Sperre
verlässt, sollte wissen, dass sie zwei kurze Mails nicht auseinanderhält.

### Was beantwortet ist, kommt aus dem Eingang: `aufraeumen`

`status` sagt, was aus einem **Entwurf** wurde. Die Gegenrichtung fehlte: Was wird aus der
**eingegangenen** Nachricht, nachdem sie beantwortet ist? Sie bleibt liegen, und der Eingang
trägt Bearbeitetes und Unbearbeitetes nebeneinander.

```bash
falzmarke aufraeumen --absender ich@example.de             # nur zeigen
falzmarke aufraeumen --absender ich@example.de --machen    # verschieben
```

```
OK  ich@example.de: 2 von 14 Antworten seit 28.09.2026 haben ihre Nachricht noch im Eingang → „Archiv“
    UID 1183  12.10.2026 09:14  „Angebot S1“ — beantwortet mit „AW: Angebot S1“
    UID 1207  19.10.2026 16:02  „Rückfrage Termin“ — beantwortet mit „AW: Rückfrage Termin“
    12 Antworten ohne Nachricht im Eingang (längst weggeräumt)
    nichts bewegt — mit --machen verschieben
```

**Erledigt heißt: eine gesendete Antwort nennt die Nachricht in `In-Reply-To`.** Nicht das
Tagebuch der Entwurfsbrücke — es benennt bei einer Antwort die Quelle nicht. Daraus folgt
zweierlei: Auch eine von Hand in Thunderbird geschriebene Antwort räumt auf, und die beantwortete
Nachricht darf beliebig alt sein. `--seit` begrenzt nur, wie weit die **gesendeten Antworten**
zurück angesehen werden (Vorgabe 30 Tage).

Mit erledigt sind auch die älteren Mails derselben Kette, die die Antwort in `References` nennt.
Dort steht seit der Nachlese von #602 die Kette aus `antwort_auf`, in `In-Reply-To` nur die
beantwortete Mail. `References` zählt nur bei einer Antwort, also neben `In-Reply-To`; eine ältere
Mail der Kette mit Fähnchen bleibt liegen ([ADR 0061](entscheidungen/0061-ablage-je-konto.md),
Nachtrag vom 07.12.2026).

| Zeile | heißt |
|---|---|
| `OK  … → „Archiv“` | so viele Nachrichten sind beantwortet und liegen noch im Eingang; nichts bewegt |
| `OK  … — 2 nach „Archiv“ verschoben` | mit `--machen`: so viele sind gewandert |
| `… Antworten ohne Nachricht im Eingang` | längst weggeräumt, von Hand oder von einem früheren Lauf |
| `HINWEIS …` (stderr) | der Befund ist eingeschränkt, etwa weil der Gesendet-Ordner gekappt wurde |
| `NICHT GEPRÜFT` (Exit 3) | kein Ziel, kein Gesendet-Ordner oder Postfach nicht erreichbar — der Grund steht dabei |
| `… — liegt, Fähnchen` | beantwortet, aber mit Fähnchen: bleibt im Eingang |
| `… — liegt, Fähnchen unbekannt …` | der Server nannte keine Flags: bleibt im Eingang |

**Das Fähnchen hält eine Mail im Eingang.** Eine Mail mit `\Flagged` wartet auf etwas, auch wenn
sie beantwortet ist. Sie bleibt liegen, und die Ausgabe nennt sie mit „liegt, Fähnchen“. Nennt der
Server keine Flags, bleibt sie ebenfalls. `--trotz-faehnchen` legt sie für diesen einen Lauf
trotzdem ab, und sie trägt das Fähnchen dann auch im Archiv. Eine mit falzmarke entworfene Antwort setzt das Fähnchen selbst, außer sie trägt
`erledigt: ja` (#549, siehe `--oeffnen`).

**Erledigt ohne Antwort: `--uid`.** Eine Abschlussmail, die keine Antwort braucht, legt man über
ihre UID aus der Liste ab:

```bash
falzmarke aufraeumen --absender ich@example.de --uid 1183 1207                               # nur zeigen
falzmarke aufraeumen --absender ich@example.de --uid 1183 1207 --machen --uidvalidity 4711   # verschieben
```

```
OK  ich@example.de: 2 benannte Nachrichten im Eingang, 2 zum Ablegen → „Archiv“
    UID 1183  12.10.2026 09:14  amt@example.org  „Eingereichte Fassung“
    UID 1207  19.10.2026 16:02  kunde@example.org  „Danke, passt so“
    nichts bewegt — mit --machen --uidvalidity 4711 verschieben
```

**`--machen` braucht `--uidvalidity`.** Eine UID gilt nur zusammen mit der UIDVALIDITY des
Eingangs ([RFC 3501](https://www.rfc-editor.org/rfc/rfc3501), Abschnitt 2.3.1.1). Vergibt der Server den Eingang zwischen Anzeige und `--machen` neu, meint
dieselbe Zahl eine andere Mail. Die Anzeige nennt den Wert deshalb im Folgebefehl, unter `--json`
steht er im Feld `uidvalidity`. Fehlt er, endet `--uid … --machen` mit Exit 1, und kein Postfach
wird geöffnet. Weicht der Wert beim Lauf ab, wandert keine Mail, `NICHT GEPRÜFT` nennt beide Werte
(Exit 3), und es heißt: ohne `--machen` neu anzeigen lassen. Nennt der Server gar keine
UIDVALIDITY, kann `--uid` nicht verschieben. Am SELECT vor dem Zug wird der Wert noch einmal
verglichen, auch ohne `--uid`; las der Plan keinen, geht kein Zug hinaus, und die Anzeige sagt
es vorher. Dieselbe Pflicht gilt für jeden, der `ablage.raeume_auf` mit UIDs direkt aufruft.

Es gelten dasselbe Ziel und dieselben Sperren. `--seit` gibt es dabei nicht; zusammen mit
`--uid` endet es mit Exit 1, statt still übergangen zu werden. **Fehlt eine der genannten UIDs im
Eingang, wandert keine**, und `NICHT GEPRÜFT` nennt sie (Exit 3). Dasselbe gilt, wenn eine
genannte Mail liegen bliebe, etwa wegen eines Fähnchens oder unbekannter Flags: Dann wandert
keine, und der Grund nennt `--trotz-faehnchen`. Wer eine UID nennt, hat das Fähnchen vermutlich
übersehen. `--uid` gilt für genau ein `--absender`, denn dieselbe UID ist in einem anderen
Postfach eine andere Mail.

**Fähnchen abnehmen: `--faehnchen-weg`** (#566). Wird ein Antwortentwurf verworfen, bleibt das
Fähnchen an der Ursprungsmail stehen, das `email --oeffnen` gesetzt hat. Von selbst nimmt
falzmarke es nie ab, denn ob die Sache erledigt ist, weiß nur der Mensch (ADR 0063). Wer es
weiß, nennt die Mail:

```bash
falzmarke aufraeumen --absender ADRESSE --uid 101                       # zeigt, was wegkäme
falzmarke aufraeumen --absender ADRESSE --uid 101 --faehnchen-weg --machen --uidvalidity V
```

Vor dem `UID MOVE` geht `UID STORE <uids> -FLAGS (\Flagged)` an genau die genannten Mails, die ein
Fähnchen tragen oder deren Flags unbekannt sind. Danach wird nachgelesen. Steht das Fähnchen noch,
nennt der Server keine Flags oder kennt er kein `MOVE`, wandert keine Mail. Bricht erst das
Verschieben ab, sagt der Grund, dass die Mail ohne Fähnchen im Eingang liegt. Ein Fähnchen an einer
Mail, die nicht genannt ist, bleibt. Ohne `--uid` gibt es den Schalter nicht (Exit 1).

**Jahresordner: `ablage: Archiv/{jahr}`.** `{jahr}` wird je Mail zum Jahr ihrer Ankunft im
Postfach (INTERNALDATE, Ortszeit). Thunderbirds Taste A mit `archive_granularity 1` nimmt dagegen
`msgHdr.date`. falzmarke bleibt bei der Ankunft, weil der Absender sie nicht fälschen kann und
der Server sie zu jeder Nachricht führt. Eine Mail vom 31.12. um 23:50, die erst am 01.01.
ankommt, liegt deshalb im neuen Jahr. Fehlt einer der Jahresordner, wandert keine Mail des
Laufs, und `NICHT GEPRÜFT` nennt den fehlenden Ordner.

**Ohne Zutun: `--alle`.** Ein Befehl, den niemand aufruft, räumt nichts auf. `--alle` läuft über
jede Absenderadresse, für die ein Profil `email.ablage` nennt, und braucht weder `--absender` noch
eine Liste im Zeitplan: Die Konten stehen an einer Stelle, in den Profilen.

```bash
falzmarke aufraeumen --alle                      # nur zeigen
falzmarke aufraeumen --alle --machen --json      # verschieben, Bericht je Konto als JSON
```

- Je Konto gelten dieselben Regeln wie mit `--absender`: nur über `In-Reply-To` und die Kette in
  `References`, das Fähnchen hält die Mail im Eingang, kein Ordner wird angelegt, ein fehlender
  Jahresordner hält den Lauf **dieses** Kontos an. Nennen zwei Profile für eine Adresse verschiedene `ablage`, ist das für diese Adresse
  ein Grund, kein Rückfall auf `\Archive`.
- Eine Adresse **ohne** `email.ablage` wird übersprungen (`ÜBERSPRUNGEN …`, unter `--json` in der
  Liste `uebersprungen`). Das ist kein `NICHT GEPRÜFT`: So bekommt ein Konto, dessen Eingang ein
  anderes System abholt, absichtlich keine Ablage und bleibt unberührt.
- Ein Konto mit `NICHT GEPRÜFT` hält die übrigen nicht an. **Exit 3, sobald irgendein Konto nicht
  geprüft wurde.** Findet der Lauf gar kein Konto mit `ablage`, ist das ebenfalls Exit 3: Ein
  Zeitplan, der nichts prüft, soll nicht grün aussehen.
- Die mitgelieferten Beispielprofile (`example.yaml` und Geschwister) zählen nicht: Ihre Adressen
  sind keine Konten. Ein eigenes Profil gleichen Namens weiter vorn im Suchweg zählt.
- Ein Profil, das sich nicht lesen lässt (kein UTF-8, kein gültiges YAML, eine Liste als oberste
  Ebene, auch ein Datum, das es nicht gibt), steht als `UNLESBAR <datei>: <grund>` auf stderr und
  ergibt **Exit 3**. **Solange wird nichts verschoben**, auch unter `--absender`: Die Datei kann
  für ein Konto die einzige oder eine andere `ablage` nennen. Jedes Konto trägt dann einen Grund,
  der die Datei nennt (ADR 0061, Nachtrag #551).
- `--json` ist hier ein Objekt: `konten` (der Bericht je Konto, wie bei `--absender`),
  `uebersprungen`, `unlesbar` (Dateiname und Grund) und `nicht_geprueft` (Zahl der Konten mit
  Grund).
- Ohne `--machen` bewegt auch `--alle` nichts. `--seit`, `--machen`, `--profiles` und `--json`
  gelten wie sonst; `--absender`, `--uid`, `--uidvalidity`, `--trotz-faehnchen`, `--faehnchen-weg`
  und `--entwuerfe` gehören nicht dazu (Exit 1).

Der Zeitplan liegt beim Betreiber, nicht im Repo. Ein Beispiel für launchd auf macOS, täglich um
7:30 Uhr (Pfade und Benutzer anpassen; `/PFAD/ZU/` steht für die eigene Installation):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>de.example.falzmarke-aufraeumen</string>
  <key>ProgramArguments</key>
  <array>
    <string>/PFAD/ZU/falzmarke</string>
    <string>aufraeumen</string>
    <string>--alle</string>
    <string>--machen</string>
    <string>--json</string>
  </array>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>7</integer>
    <key>Minute</key><integer>30</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>/PFAD/ZU/aufraeumen.log</string>
  <key>StandardErrorPath</key>
  <string>/PFAD/ZU/aufraeumen.err.log</string>
</dict>
</plist>
```

Die Datei kommt nach `~/Library/LaunchAgents/`, geladen wird sie mit
`launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.example.falzmarke-aufraeumen.plist`.
Der IMAP-Proxy muss dann zur Laufzeit erreichbar sein; ist er es nicht, steht je Konto
`NICHT GEPRÜFT` im Protokoll, und der Lauf endet mit Exit 3. **Der gespeicherte Bericht
ersetzt das Zeigen:** Jeder Zug lässt sich von Hand zurückholen, weil die Mail nur verschoben wird
(ADR 0061, Nachtrag #541). Wer ein `NICHT GEPRÜFT` aus dem Zeitplan zu sehen bekommt, ist offen
(dort als Frage benannt).

**Eine Antwort darf mehrere Nachrichten erledigen.** `In-Reply-To` und `References` tragen nach
RFC 5322 eine Liste, und ein langer Wert liegt über mehrere Zeilen gefaltet in der Nachricht.
Gesucht wird deshalb je Kennung einzeln, aus beiden Kopfzeilen; eine Antwort zählt erst als
„längst weggeräumt“, wenn **keine** ihrer Kennungen im Eingang liegt. Ein Umbruch in einem IMAP-Argument wird abgelehnt und nicht
entschärft — in IMAP beginnt dort ein zweiter Befehl.

**Liest der Lauf nicht alles, sagt er es.** Liegen im Fenster mehr gesendete Mails als
`postfach.GRENZE` (500), sieht `aufraeumen` nur die jüngsten an. Das steht dann als `HINWEIS` in
**beiden** Darstellungen — im Text und unter `--json` —, denn was davor liegt, wird nicht
aufgeräumt und erscheint auch nicht als erledigt.

**Zwei Profile mit derselben Adresse und verschiedenem `ablage:` sind ein Grund, kein Hinweis.**
Dann steht `NICHT GEPRÜFT`, der Lauf öffnet kein Postfach, und nichts wandert: Welcher Ordner
gilt, muss im Profil stehen.

**Das Ziel wird nie geraten und nie angelegt.** Es steht als `ablage:` im Abschnitt `email:` des
Profils ([profiles.md](profiles.md)). Fehlt die Zeile, gilt der Sonderordner `\Archive`; gibt es
auch den nicht, wandert nichts, und das wird gesagt. Ausgeschlossen sind der Gesendet-Ordner,
die Entwürfe, der Papierkorb, der Spam-Ordner und der Eingang selbst — geprüft am Kennzeichen des
Servers, nicht am Namen. **„Gesendete Elemente“ ist für falzmarke Datenquelle, keine Ablage:**
`status` und die Sendesperre lesen daraus, ob eine Mail schon hinausging
([ADR 0051](entscheidungen/0051-gesendet-sperre-und-postfach-entwurf.md)).

Ein zweiter Lauf verschiebt nichts mehr, weil die Nachricht dann nicht mehr im Eingang liegt —
ein Protokoll der Züge gibt es deshalb nicht. Der einzige ändernde Befehl ist `UID MOVE`; nennt
der Server ihn nicht, wird nichts verschoben, statt ihn aus `COPY`, `STORE` und `EXPUNGE`
nachzubauen. Das Add-on Entwurfsbrücke ist daran nicht beteiligt und braucht keine neue
Berechtigung ([ADR 0061](entscheidungen/0061-ablage-je-konto.md)).

### Was überholt ist, verschwindet aus „Entwürfe“

Niemand soll einen Entwurf von Hand löschen. `email --oeffnen` räumt deshalb für den eigenen
Absender mit auf und nennt die UIDs (nicht mit `--kein-fenster`, das ist für Schleifen da):

```
OK  aus „Entwürfe“ von ich@example.de weggeräumt: UID 812, 815 → „Papierkorb“
```

Dasselbe von Hand, ohne `--machen` nur zeigend:

```
falzmarke aufraeumen --absender ich@example.de --entwuerfe
falzmarke aufraeumen --absender ich@example.de --entwuerfe --machen
```

```
OK  ich@example.de: 1 von 3 in „Entwürfe“ sind überholt
    UID 812  02.11.2026 09:58  „Angebot“ — eine neuere Fassung ging hinaus
    BLEIBT UID 815  „Nachtrag“ — wartet: keine neuere Fassung gesendet
    BLEIBT UID 820  „Rückfrage“ — trägt keine Fassung, also nicht von falzmarke angelegt
    nichts bewegt — mit --machen verschieben
```

Weg darf nur, was belegt ist:

| Regel | Beleg |
|---|---|
| dieselbe Fassung ging hinaus | `status` sagt BELEGT, das Tagebuch nennt die Fassung, die Mail liegt in „Gesendet“ |
| eine neuere Fassung ging hinaus | gleicher Betreff, genau dieselben Empfänger, gesendet nach dem Entwurf, andere Fassung im Tagebuch |

Immer liegen bleibt, was gerade im Fenster offen ist, was keine Fassung trägt, was das Entwurfsbuch
nicht unter UID und Fassung kennt, was in Thunderbird gespeichert wurde oder vom Buch abweicht, und
alles, solange Buch, Tagebuch oder Fensterliste nicht vollständig zu lesen sind. Der Grund steht
dabei. Ist das Postfach nicht zu erreichen, heißt es `NICHT GEPRÜFT` mit Exit 3 und nie „nichts zu
tun“.

Gelöscht wird nichts hart: Der einzige ändernde Befehl ist `UID MOVE` in den Ordner mit `\Trash`.
Vor jedem Zug werden Fensterliste und Kopf neu gelesen, danach wird nachgesehen, ob die Nachricht
weg ist. `FALZMARKE_AUFRAEUMEN=nie` schaltet das Mitaufräumen in `email --oeffnen` ab.

**Ändert sich nur der Text, ersetzt der neue Entwurf den alten.** Gleicher Empfänger, gleicher
Betreff, andere Fassung: Der neue wird angelegt und nachgezählt, der alte geht in den Papierkorb,
und nur der neue geht auf (`OK  ersetzt: UID 812 → „Papierkorb“`). Das gilt, wenn alle passenden
alten von falzmarke stammen, unverändert und zu sind. Sonst bleibt es bei `ENTWURF LIEGT SCHON`, und
`--ersetzen` legt den neuen trotzdem an und lässt stehen, was nicht weg darf
([ADR 0062](entscheidungen/0062-ueberholte-entwuerfe-wegraeumen.md)).

### Eine fertige Signatur mitbringen

Wer seine Signatur schon hat — gestaltet, in den Mailprogrammen im Einsatz —, muss sie nicht ein
zweites Mal beschreiben:

`email.signatur_html` im Profil zeigt auf eine HTML-Datei **neben dem Profil**, `email.signatur_text`
auf ihre Textfassung. Ist das Feld gesetzt, **ersetzt** diese Signatur die aus dem Profil gebaute.
Sie tritt nicht daneben — zwei Signaturen unter einer Nachricht sind der Fehler, den dieser Weg
abstellt. Aus demselben Grund bleibt `email.logo` dabei unbeachtet: Das Logo steckt schon in der
mitgebrachten Fassung.

Übernommen wird der **Rumpf**, nicht das Dokument. Erzeugte Signaturdateien sind meist
vollständige HTML-Seiten; `<head>` und `<style>` fallen weg, der Stil wandert getrennt heraus und
steht **hinter** dem eigenen Dunkelblock im Kopf der Nachricht. Ein zweiter `<style>` mitten im
Rumpf wäre in mehreren Programmen wirkungslos — Gmail entfernt ihn — und in der eigenen Prüfung
ein Verstoß.

**Die Farben erbt die Mail, auch in der Signatur.** Übernommen werden Aufbau und Inhalt, die
Farben nicht. Schriftfarben und Gründe der Signatur fallen beim Einsetzen weg, Linien unter 3:1
auf hellem oder dunklem Grund werden `#7e7e7e`. Die Dunkelregeln für Schrift entfallen mit. Ein
Knopf mit eigener Fläche wird zum Link. Die Datei im Profilordner bleibt unverändert, und `cw-core`
erzeugt aus derselben Vorlage weiter Signaturen für Outlook. Der Grund ist derselbe wie beim Rumpf:
Der Thunderbird-Entwurf bekommt kein `<style>`, und die Signaturfarben aus `cw-core` standen dort
dunkel auf dunkel
([ADR 0034, Nachtrag „die Signatur erbt ihre Farben“](entscheidungen/0034-email-ist-ausgabe.md)).

**Geprüft wird trotzdem.** Die Regeln oben gelten für eine fremde Signatur wie für eigenen Satz:
kein Skript, kein externes Stylesheet, kein Zählpixel, keine Layouttabelle ohne
`role="presentation"`, kein Verweis nach außen im Stil. Was durchfällt, wird **abgelehnt** — mit
Fundstelle und dem Namen der Datei, nicht stillschweigend eingesetzt. Der Kanal gibt nicht nach,
damit die Quelle nachbessert. Die Begründung steht im Nachtrag zu
[ADR 0034](entscheidungen/0034-email-ist-ausgabe.md).

Eine Sache lehnt der Kanal nicht ab, sondern meldet sie erst in `verify --email`: ein Anker, der
selbst der Kasten sein will — `display:inline-block` zusammen mit `padding` oder `margin` im
`style` eines `<a>`. Outlook für Mac hat am 14.09.2026 einen so gebauten Knopf über die Zeile davor
gelegt und in zwei Rahmen zerlegt, während der Tabellenknopf derselben Signatur seine Form hielt.
Die Warnung nennt Linktext und Ziel und sagt, was an die Stelle gehört: ein `<table><td>`-Gerüst mit
dem Anker nur als Träger von Farbe und Schrift. Die Signatur ändert falzmarke nicht — sie kommt aus
`cw-core`, und wer sie ändert, ändert sie dort.

Ohne `signatur_text` bleibt der Textteil die Signatur aus den Profilblöcken. Das ist Absicht: Ein
Textteil, der etwas anderes sagt als der HTML-Teil, fällt bei `verify --email` als fehlender
Gleichlaut auf.

Ein Beispiel liegt unter `examples/email/email-signatur.md`, die Signatur dazu in
`examples/email/profiles/signatur/`.

## Grenzen

- **Betreff:** ab 78 Zeichen eine **Warnung**, kein Fehler. Die Zahl stammt aus
  [RFC 5322](https://www.rfc-editor.org/rfc/rfc5322), Abschnitt 2.1.1 — dort steht aber etwas anderes, als hier bis v0.8.1 behauptet wurde: Begrenzt
  ist die **Zeilenlänge** einer Kopfzeile („SHOULD be no more than 78 characters“), und ein
  längerer Betreff wird gefaltet, nicht abgelehnt. Was oberhalb wirklich passiert, ist eine
  Anzeigefrage: Übersichten schneiden ab, und wo genau, ist von Programm zu Programm verschieden.
  Damit ist es Erfahrung und keine Vorschrift — Ebene **Praxis** nach
  [ADR 0035](entscheidungen/0035-vier-ebenen-fuer-email-regeln.md), und Praxis ist nie ein Fehler.
- **Zeilenlänge:** RFC 5322, Abschnitt 2.1.1 erlaubt keine Zeile über 998 Zeichen.
- **Der Umschlag ist eine Tabelle**, keine `div` (Issue #104). Das klassische Outlook rechnet mit
  der Word-Engine und versteht von den beiden Breitenangaben nur das Attribut; beide sagen
  deshalb dasselbe — `width="100%"` und `width: 100%`. Er steht **linksbündig** und **deckelt
  nichts**: Bis Issue #264 trug er `align="center"` bei 600 px, und das hatte zwei sichtbare
  Folgen — die Nachricht saß mittig im Fenster, während die Signatur, die das Mailprogramm
  darunter anfügt, am linken Rand begann, und Datentabellen wurden in die 600 px gequetscht, bis
  sie mitten im Wort brachen (gemessen am 08.09.2026 in Outlook für Mac). Rechtsbündige Zellen
  brechen zusätzlich nicht zwischen Zahl und
  Einheit — das ist eine Anweisung an die Darstellung und **keine** Ersetzung im Text: Das
  geschützte Leerzeichen vor „EUR“ steht auf einer Einzelquelle und darf nach der Quellenlage
  nicht automatisch gesetzt werden. Jede Layouttabelle trägt
  `role="presentation"`: Ohne die Marke liest ein Screenreader sie als Datensatz vor, und die
  Prüfung lehnt sie ab. Umgekehrt gilt dasselbe — eine Tabelle ohne `<th>` **und** ohne die Marke
  ist ein Befund, egal welche der beiden Absichten dahinterstand.
- **Der Rumpf erbt seine Farben.** Kein Block setzt eine Schriftfarbe, und weder Körper noch
  Umschlag setzen einen Grund. Im dunklen Thunderbird steht die Mail hell auf dunkel, beim hellen
  Empfänger dunkel auf hell, jeweils in den Farben des Programms. Nebentext ist nur kleiner, nicht
  grauer: Keine Farbe erreicht 4,5:1 auf Weiß und auf `#1e1e1e` zugleich. Linien sind `#7e7e7e`,
  das trägt auf beiden Gründen über 3:1. Bis zum 15.10.2026 trug jeder Block `#1a1a1a`, und wo der
  Dunkelblock nicht ankam — im Thunderbird-Entwurf, der nur den Inhalt von `<body>` bekommt —, stand
  dunkle Schrift auf dunklem Grund
  ([ADR 0034, Nachtrag vom 15.10.2026](entscheidungen/0034-email-ist-ausgabe.md)).
- **Keine Breitengrenze** (Issue #289). Weder der Umschlag noch ein Absatz noch eine Liste
  deckelt die Breite; der Fließtext nimmt, was das Lesefenster hergibt. Bis dahin trugen Absätze
  und Listen `max-width: 640px`. Die Überlegung dahinter stimmt — 640 px bei 16 px sind rund
  75 Zeichen, ein maximiertes Fenster gibt das Doppelte, und lange Zeilen lesen sich schlechter —,
  nur hatte die Zahl **keine Quelle**: nicht in der DIN 5008, nicht im Regelkatalog, kein Eintrag
  in `quellen.yaml`. Eine Setzung auf Ebene *Praxis* nach
  [ADR 0035](entscheidungen/0035-vier-ebenen-fuer-email-regeln.md) — und Praxis ist nie ein
  Fehler, wirkte hier aber als einer, weil `Bericht` keine Warnstufe kennt. Die Prüfung steht
  jetzt in der Gegenrichtung („Fließtext ohne Breitendeckel“) und hält fest, dass der Deckel nicht
  stillschweigend zurückkommt. Sie misst nur die **eigenen** Absätze (`class="fm-t"`): Eine
  mitgebrachte Signatur darf ihre eigene Breite behalten. Wer den Deckel wiederhaben will, braucht
  zuerst eine Quelle und dann einen Weg, ihn als Warnung zu melden.
- **Fehler oder Warnung — und wer das entscheidet** (Issue #292). `verify --email` prüft 25
  Eigenschaften der fertigen Datei, und jede nennt ihren Regelnamen. Welche Wirkung sie haben
  darf, rechnet `regeln.deckel()` aus `herkunft` (Belegstärke) und `ebene` (Gegenstand) — es gilt
  die schärfere der beiden Grenzen. Eine Regel auf der Ebene `praxis` kann damit **warnen**: Sie
  steht im Bericht, erscheint im Schlusssatz und lässt den Exit-Code bei 0.

  Bis #292 war das nicht möglich. Es gab nur „Fehler“ oder „gar nicht prüfen“, weil
  `geometrie.Bericht` keine dritte Stufe kannte — und daran ist die Lesebreite gestorben, eine
  Setzung ohne Quelle, die als harter Befund wirkte (#289). Die Wirkung hat sich für keine
  Prüfung geändert; der Gewinn ist, dass sie jetzt begründet ist. Die Briefmaße bleiben
  unberührt: Dort trägt jede Prüfung die Vorgabe `fehler`, denn ein Maß warnt nicht.
- **Tabellen ab fünf Spalten** werden gemeldet, mit dem Vorschlag, sie als PDF-Anlage
  beizulegen. Die Zahl ist eine Setzung, keine Messung — deshalb eine Warnung.
- **Anhänge:** in drei Stufen, jede mit ihrer Fundstelle (Issue #183). Gemessen wird die
  **Nachricht**, nicht die Datei: MIME kodiert base64, vier Byte je drei — eine 20-MB-Datei
  geht als 26,7-MB-Nachricht hinaus. Microsoft nennt denselben Aufschlag selbst.

  | über | wer sie dann nicht mehr annimmt |
  |---|---|
  | 10 MB | ein lokaler Exchange-Server im Standard |
  | 25 MB | auch ein persönliches Gmail-Konto |
  | 35 MB | auch ein Microsoft-365-Postfach im Standard |

  Warnung, nie Fehler: Welche Grenze gilt, hängt am Postfach des Empfängers, und das kennt der
  Absender nicht — Ebene **Praxis**. Die binäre 10-MB-Prüfung in `verify --email` bleibt
  vorerst daneben stehen; sie misst die entschlüsselte Größe und damit die falsche Zahl.
- **Bilder** dürfen nur aus der Nachricht selbst kommen, und zwar als eigener Teil mit `cid:`.
  `data:` stand hier bis Issue #104 daneben; es lädt zwar nichts nach, aber Gmail zeigt solche
  Bilder in der Weiterleitungsansicht nicht an und Outlook hängt sie als namenlosen Anhang an.
  Jedes Bild trägt Breite und Höhe als Attribut — ohne sie reserviert kein Client Platz. Kein externes
  Stylesheet, kein Zählpixel, keine Tabelle als Layout.
- Jede Anlage soll im Text vorkommen. Gemeldet wird nur, dass der Dateiname nirgends auftaucht;
  falzmarke schreibt dafür **keinen** Satz in den Text.

## Nachgemessen wird die Datei, nicht die Absicht

`falzmarke email` ruft `verify --email` selbst auf, und der Prüfer öffnet die geschriebene
`.eml` neu, statt den Erzeuger zu befragen. Das ist der Punkt: Ein Prüfer, der gegen den eigenen
Bauplan antritt, bestätigt nur, dass beide dasselbe meinen. Deshalb misst er auch Dateien, die
von woanders kommen:

```bash
falzmarke verify --email fremde-nachricht.eml --verbose
```

Ohne den optionalen `text/markdown`-Teil lässt sich nicht feststellen, ob Text- und HTML-Teil
denselben Brief wiedergeben. Dann **sagt** der Bericht das, statt die Prüfung stillschweigend zu
überspringen.

## Beispiele

Neun Stück unter [`examples/email/`](../examples/email/): ein Angebot, eine Mahnung mit Anlage,
eine Antwort mit `antwort_auf`, eine Abrechnung mit Tabelle, eine Nachricht mit Links, eine mit
Logo in der Signatur, eine mit mitgebrachter Signatur, eine mit Listen und eine Stellungnahme
mit Zwischenüberschriften, Zitat und wortgetreuem Auszug. Sie laufen in der CI mit; ihre `.eml` liegt byteweise als Golden in
`tests/golden/email/` und fällt auf, wenn sich an der Ausgabe etwas ändert, das niemand angesagt
hat.

Das Logo-Beispiel bringt sein Profil neben sich mit (`examples/email/profiles/`), weil keines
der ausgelieferten eines führt. Ohne dieses Beispiel belegte kein Golden, wie die Signatur mit
Bild aussieht — und der JS-Port des Signatur-Baukastens auf falzmarke.com prüft byte-genau
gegen diese Goldens.

Das Listen-Beispiel (Issue #291) gibt es aus demselben Grund, und es schließt eine Lücke, die
lange offenstand: Bis dahin enthielt **kein** Mail-Beispiel eine Liste, und damit belegte kein
Golden, wie `<ul>`, `<ol>` und die eingerückte Unterliste aussehen — auch nicht, dass
Listenpunkte im Klartextteil **feste Zeilen** bleiben (`format=flowed`; ihre Einrückung ist Teil
der Bedeutung). Aufgefallen ist es in #289, wo die Breitenprüfung erst nachträglich auf Listen
ausgeweitet werden musste. Das Beispiel trägt alle vier Formen, die der Dialekt kennt:
ungeordnet, nummeriert, nummeriert mit `start != 1` und eine verschachtelte Unterliste.

Die Stellungnahme (Issue #109) trägt `dialekt: "1.1"` und damit alles, was diese Fassung über
Listen und Tabellen hinaus kennt: Überschriften auf zwei Ebenen, ein Zitat mit einem Zitat darin,
einen Auszug im Satz und einen abgesetzten. Im HTML-Teil stehen Überschriften als fette Absätze
(ab Ebene 3 zusätzlich kursiv, wie im Brief), das Zitat mit einer Linie am linken Rand und der
Auszug in Festbreite, der nach dem Lesefenster umbricht statt waagerecht zu scrollen. Im
Klartextteil ist die Überschrift unterstrichen, das Zitat trägt `>` als Zitattiefe nach RFC 3676,
und der Auszug steht eingerückt in festen Zeilen — gefaltet wird er nie.

Die Zahl oben hält `tests/test_email_beispiele.py` fest. Sie stand von August bis September
2026 auf „Vier“, während längst fünf Dateien dort lagen; eine Zahl in Prosa altert still.

Erneuert werden die Goldens mit `python3 scripts/golden_email.py`. Der Diff im Pull Request ist
dann der Befund.

### Die Signatur als Daten

Neben den `.eml`-Goldens liegt `tests/golden/email/signatur-faelle.json` (Issue #221) — kein
gesetztes Ergebnis, sondern **Eingabe und Erwartung**: je Fall das vollständige Absenderprofil,
der Kopf des Schreibens und die Blöcke, die `eml.signatur_bloecke()` daraus macht.

Der Grund ist derselbe wie beim Logo-Beispiel, nur eine Stufe tiefer. Alle `.eml`-Goldens laufen
auf **einem** Profil; belegt ist damit genau der Weg, den dieses Profil durch `signatur_bloecke()`
nimmt. Die Fixture fügt die übrigen hinzu: `pflichtangaben` als Liste und ganz fehlend, ein
eigenes `email.telefon`, das über `infoblock_defaults` gewinnt, alle drei Quellen für den Namen,
dieselbe Zeile in zwei Blöcken — und ein karges Profil, das weniger Blöcke ergibt statt leerer.

**Jeder Fall muss sich von jedem anderen unterscheiden**, und das prüft
`tests/test_signatur_fixture.py`. Beim Bauen schlug genau das zu: Zwei Fälle für zwei
verschiedene Rückgriffstufen ergaben identische Blöcke, weil sie denselben Ersatznamen trugen —
ein Port, der nur eine der Stufen kennt, hätte beide bestanden. Ein Fall ohne Trennschärfe ist
kein Beleg, er sieht nur wie einer aus.

Die Fälle stehen in `tests/signatur_faelle.py`, das JSON entsteht im **selben Lauf** wie die
Goldens (`python3 scripts/golden_email.py`). Eine Fixture, die man eigens erneuern müsste, wäre
beim nächsten Eingriff veraltet — und eine veraltete Fixture ist schlimmer als keine, weil ein
fremder Umsetzer sie für die Wahrheit nimmt.

Die Anlage `examples/email/anlagen/rechnung-2026-0815.pdf` ist **eingefroren**, nicht bei jedem
Lauf erzeugt: Ein zweiter Renderlauf derselben Quelle liefert andere Bytes, und das Golden der
Mahnungs-Mail enthält die Anlage. Wer die Anlage neu rendert, sieht das Golden auffliegen — so
ist es gemeint.

## Verwandt

- [Befehle](cli.md) — alle Unterbefehle und Exit-Codes
- [Datenvertrag: das Frontmatter](../skill/references/frontmatter.md) — die Felder von `typ: email`
- [Absenderprofile](profiles.md) — der Abschnitt `email:` im Profil
- [ADR 0034](entscheidungen/0034-email-ist-ausgabe.md) — E-Mail ist Ausgabe, nicht Kanal
- [Was falzmarke behauptet — und was nicht](recht.md) — auch zu den Pflichtangaben in E-Mails
