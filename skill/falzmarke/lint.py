#!/usr/bin/env python3
"""Prüfung vor dem Render — ohne Typst, in Millisekunden.

Warum eine eigene Stufe: Ein Fehler in der Eingabe ist etwas anderes als ein
Fehler im Ergebnis. Bis v0.1.2 meldete der Betreff mit Schlusspunkt „das PDF
hält die Maße aus DIN 5008 nicht ein“ — falsche Fehlerklasse, falscher
Exit-Code, und ein Render, der umsonst lief.

Befunde haben zwei Schweregrade. **Fehler** halten den Render an; **Warnungen**
nennen etwas, das gesetzt wird, aber vermutlich nicht gemeint war (zwei
Leerzeichen als Zeilenumbruch etwa — unsichtbar in jeder Vorschau).
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path
from email.utils import parseaddr
from urllib.parse import urlparse

from falzmarke import regeln

FEHLER = "Fehler"
WARNUNG = "Warnung"

# Größen der Zonen, gegen die geprüft wird. Quelle: references/din5008.md
ANSCHRIFT_MAX_ZEILEN = 6
VERMERKE_MAX_ZEILEN = 3
# Zeichen, die bei 10 pt in die Wertespalte des Informationsblocks passen.
#
# Bis #244 stand hier 32, gerechnet aus „43 mm Spaltenbreite, rund 1,24 mm je
# Zeichen“. Beide Zahlen waren zu gross, und der Fehler multiplizierte sich:
#
# * Die Wertespalte ist zwar 43 mm breit — sie beginnt aber bei 125 mm (Leitwort)
#   plus 30 mm Spalte plus 2 mm Steg, also bei x = 157 mm, und laeuft bis 200 mm.
#   Der Satzspiegel endet bei 190 mm. **Nutzbar sind 33 mm, nicht 43.** Am PDF
#   gemessen: Leitwoerter stehen exakt auf 125,00, Werte exakt auf 157,00.
# * 1,24 mm je Zeichen gilt fuer schmale Zeichen. Ueber realistische Namen
#   gemessen (Libertinus Serif, 10 pt) sind es 1,43 bis 1,64 mm.
#
# 33 mm / 1,55 mm ergibt 21. Gegengemessen mit gerenderten Briefen: Bis
# einschliesslich 21 Zeichen haelt jeder geprufte Name den Rand ein, ab 22
# reisst ihn schon „Dr. Anna Meyer-Schmidt“ (193,15 statt 190,0).
#
# Eine Zeichenzahl bleibt eine Naeherung — eine Kette aus 26 „i“ passt, 20 „M“
# passen nicht. Sie ist der fruehe Abbruch, damit eine Serie nicht erst nach 200
# Briefen auffaellt; das letzte Wort hat der Pruefer am fertigen PDF, und der
# misst die Breite statt sie zu schaetzen.
INFOBLOCK_WERT_MAX = 21
BETREFF_MAX_ZEICHEN = 150      # zwei Zeilen bei 165 mm Satzbreite, 11 pt

# Leitwörter des Informationsblocks in der Reihenfolge der Norm.
# Steht hier und nicht in cli.py, weil cli lint importiert und nicht umgekehrt:
# So gibt es EINE Liste statt einer Kopie, die still veraltet.
#
# Die Reihenfolge ist die der Norm und gilt für jede Sprache. Wie das Leitwort
# heisst, steht in sprachen.LEITWOERTER — die deutsche Fassung hier ist die
# Vorgabe. tests/test_sprachen.py hält beide Mengen zusammen.
INFOBLOCK_REIHENFOLGE = [
    ("ihr_zeichen", "Ihr Zeichen"),
    ("ihre_nachricht_vom", "Ihre Nachricht vom"),
    ("unser_zeichen", "Unser Zeichen"),
    ("unsere_nachricht_vom", "Unsere Nachricht vom"),
    ("ansprechpartner", "Name"),
    ("telefon", "Telefon"),
    ("fax", "Fax"),
    ("email", "E-Mail"),
]

PFLICHTFELDER = ("profil", "empfaenger", "datum", "betreff")
EMAIL_PFLICHTFELDER = ("profil", "an", "betreff")

#: Was eine Begleitmail von ihrem Brief erben kann und deshalb nicht selbst
#: sagen muss (Issue #78). Die Liste steht doppelt — hier für den Datenvertrag,
#: in `cli.ERBT_VOM_BRIEF` für das Erben selbst; ein Test hält beide zusammen.
#: Zusammenzulegen hiesse, dass `lint` das ganze CLI-Modul lädt.
ERBBARE_FELDER = ("betreff", "profil")

# Der vollständige Datenvertrag: was im Frontmatter einer Briefdatei stehen darf.
# Dokumentiert in references/frontmatter.md; ein Test hält beide zusammen.
FRONTMATTER_FELDER = frozenset({
    "profil", "typ", "form", "norm", "dialekt", "sprache", "empfaenger", "vermerke",
    "datum", "betreff", "betreff_kurz", "infoblock", "anrede", "gruss",
    "unterzeichner", "signatur", "anlagen", "anlagen_dateien", "verteiler",
    "eingebettet",
})

#: Die Beziehungswerte, die PDF/A-3 fuer eine eingebettete Datei kennt.
#:
#: Vier, nicht mehr — Typst setzt dieselbe Liste durch und bricht bei allem
#: anderen ab (gemessen am 29.08.2026). Sie hier zu wiederholen ist trotzdem
#: kein Doppel: `lint` soll den Fehler VOR dem Rendern nennen, mit Feld und
#: Zeile, statt ihn als Compilerfehler durchzureichen.
EINBETTUNG_BEZIEHUNGEN = ("data", "source", "alternative", "supplement")

#: Was ein Eintrag unter `eingebettet:` tragen darf.
EINBETTUNG_FELDER = frozenset({"datei", "typ", "beschreibung", "beziehung"})

#: Und was er tragen MUSS. Alle drei verlangt PDF/A-3b, nicht falzmarke:
#: Typst bricht ohne `mime-type` und ohne `description` ab. Die Datei versteht
#: sich von selbst.
EINBETTUNG_PFLICHT = ("datei", "typ", "beschreibung")

# Dasselbe für `typ: email`. Bewusst eine eigene Liste statt einer gemeinsamen
# mit Ausnahmen: Die beiden Erzeugnisse teilen sich zwar Felder, aber wer die
# Listen zusammenlegt, muss an jeder Prüfung wieder unterscheiden — und vergisst
# es an einer.
EMAIL_FRONTMATTER_FELDER = frozenset({
    "profil", "typ", "dialekt", "sprache", "an", "cc", "bcc", "betreff", "anrede", "gruss",
    "unterzeichner", "anlagen_dateien", "antwort_auf", "brief",
    # Schließt die Antwort ab? Ohne `ja` setzt `email --oeffnen` das Fähnchen an
    # der Ursprungsmail (#549, ADR 0063).
    "erledigt",
    # `datum` ist hier bekannt, damit es die eigene Warnung auslöst statt als
    # unbekanntes Feld zu gelten. Der Wert wird nicht übernommen: Die Kopfzeile
    # `Date` entsteht seit #236 beim Setzen der Nachricht und beschreibt diese,
    # nicht den Brief, aus dem das Feld stammt.
    "datum",
})

# Dasselbe für `typ: rechnung` (#115). Die Felder leiten sich aus § 14 Absatz 4
# UStG ab — die zehn Pflichtangaben einer Rechnung, erhoben in #113 und belegt in
# `docs/recht.md`. Kein Feld ist erfunden: Jedes trägt eine dieser Angaben oder
# eine, die das Profil EN 16931 (COMFORT) nach ADR 0039 verlangt.
#
# Was NICHT hier steht, ist Absicht: Bankverbindung, Steuernummer und USt-IdNr.
# stehen im Profil, nicht im einzelnen Schreiben — wie die Absenderangaben. Die
# Leitweg-ID dagegen steht hier: Sie gehört zum Empfänger, nicht zum Absender (#117).
RECHNUNG_FRONTMATTER_FELDER = frozenset({
    # geteilt mit dem Brief: Eine Rechnung IST ein Schreiben (#115)
    "profil", "typ", "form", "norm", "dialekt", "sprache", "empfaenger",
    "datum", "betreff", "betreff_kurz", "infoblock", "anrede", "gruss",
    "unterzeichner", "signatur", "anlagen", "anlagen_dateien", "verteiler",
    "vermerke", "eingebettet",
    # eigen: die Felder der Rechnung
    "rechnungsnummer",      # § 14 Abs. 4 Nr. 4 — fortlaufende Nummer
    "leistungsdatum",       # § 14 Abs. 4 Nr. 6 — Zeitpunkt der Leistung
    "leistungszeitraum",    # derselbe Zweck, als Zeitraum
    "zahlungsziel",         # kein Pflichtfeld des UStG, aber Praxis
    "positionen",           # § 14 Abs. 4 Nr. 5, 7, 8
    "summen",               # § 14 Abs. 4 Nr. 7, 8 — GEGEBEN, nicht gerechnet
    "gutschrift",           # § 14 Abs. 4 Nr. 10
    "aufbewahrungshinweis", # § 14 Abs. 4 Nr. 9
    # Der Empfänger noch einmal, aber in Feldern (#116). `empfaenger:` sind ein
    # bis sechs FREIE Zeilen — für das Anschriftfeld genügt das, für die XML
    # nicht: Ob Zeile 2 die Straße ist oder eine zweite Namenszeile, lässt sich
    # nicht sicher ablesen. Geraten hieße, den Empfänger falsch zu adressieren,
    # ohne dass es auffällt.
    "empfaenger_anschrift",
    # XRechnung (#117): die Ausprägung und die Käuferreferenz (BT-10) — als
    # Leitweg-ID an öffentliche Auftraggeber oder als freie Referenz
    "erechnung",
    "leitweg_id",
    "kaeuferreferenz",
})

#: Was `empfaenger_anschrift:` trägt — dieselben Felder, die die XML verlangt,
#: dazu die elektronische Adresse (BT-49), die XRechnung verlangt (#117).
EMPFAENGER_ANSCHRIFT_FELDER = frozenset({"name", "strasse", "plz", "ort", "land", "adresse"})
EMPFAENGER_ANSCHRIFT_PFLICHT = frozenset({"name", "strasse", "plz", "ort", "land"})

#: Was eine Rechnung mindestens braucht, um eine zu sein.
#:
#: Knapper als § 14 Absatz 4: Name und Anschrift des Ausstellers, Steuernummer und
#: USt-IdNr. stehen im Profil und werden dort geprüft. Hier steht, was im
#: einzelnen Schreiben fehlen KANN und nicht darf.
RECHNUNG_PFLICHTFELDER = ("profil", "empfaenger", "datum", "rechnungsnummer", "positionen")

#: Was ein Eintrag unter `positionen:` tragen darf.
POSITION_FELDER = frozenset({
    "bezeichnung", "menge", "einheit", "einzelpreis", "steuersatz", "betrag",
})

#: Und was er tragen MUSS. „Menge und die Art (handelsübliche Bezeichnung)“ nach
#: § 14 Absatz 4 Nummer 5 und der Betrag, weil falzmarke ihn nicht bildet
#: (ADR 0039). Der Steuersatz nach Nummer 8 steht NICHT hier: Beim
#: Kleinunternehmer entfällt er, und ob der Absender einer ist, steht im Profil,
#: das diese Prüfung nicht sieht. `pruefe_steuerangaben` verlangt ihn (ADR 0041).
POSITION_PFLICHT = ("bezeichnung", "menge", "betrag")

#: Was unter `summen:` stehen darf. Alle drei sind GEGEBEN: falzmarke rechnet
#: nicht (ADR 0039), es prüft nur, ob sie zueinander passen.
#: `steuer_gesamt` kam mit dem Review von #116 dazu: Bei mehreren Steuersätzen bildet
#: falzmarke den Gesamtbetrag nicht aus den Einzelbeträgen (ADR 0039).
SUMMEN_FELDER = frozenset({"netto", "steuer", "brutto", "steuer_gesamt"})

#: Und was ein Steuereintrag unter `summen.steuer` trägt.
#:
#: `basis` kam mit #116 dazu: Das Profil EN 16931 verlangt je Steuersatz die
#: Bemessungsgrundlage (`BasisAmount`). Sie aus den Positionen zu summieren wäre
#: Rechnen, und falzmarke rechnet nicht (ADR 0039) — also steht sie in der
#: Quelle oder die XML entsteht nicht. Für `lint` bleibt sie freiwillig: Wer nur
#: einen Brief setzt, braucht sie nicht, und ein Pflichtfeld hätte jede
#: bestehende Rechnung rot gemacht.
STEUER_FELDER = frozenset({"satz", "betrag", "basis"})

#: Wie weit Netto plus Steuer vom Brutto abweichen darf, in Euro.
#:
#: Nicht null: Ein Steuerbetrag wird je Satz gerundet, und die Summe der
#: gerundeten Teile trifft das gerundete Ganze nicht immer auf den Cent. Ein
#: Cent je Steuersatz ist die Spanne, die dabei entsteht — mehr ist ein
#: Rechenfehler in der Quelle, nicht eine Rundung.
SUMMEN_TOLERANZ_CENT = 1

# Dasselbe für `typ: urkunde` (ADR 0048): ein Schriftstück ohne Anschriftfeld —
# Vereinbarung, Erklärung, Nachweis. Eine eigene Liste und keine Briefliste mit
# Ausnahmen, aus demselben Grund wie bei der E-Mail: Der Brief verlangt seine
# Anschrift unbedingt, und ein Feld, das sie abschaltet, machte aus jeder
# Briefprüfung eine bedingte.
URKUNDE_FRONTMATTER_FELDER = frozenset({
    "profil", "typ", "dialekt", "sprache", "titel", "parteien", "ort_datum",
    "unterschriften", "anlagen", "seiten_max", "blocksatz", "paraphen",
})

#: Was eine Urkunde mindestens braucht. Kein Datum, kein Empfänger: Ob und wo
#: ein Datum steht, entscheidet `ort_datum:`, und an wen sich das Papier
#: richtet, steht — wenn überhaupt — unter `parteien:`.
URKUNDE_PFLICHTFELDER = ("profil", "titel")

#: Was ein Eintrag unter `parteien:` und unter `unterschriften:` tragen darf.
#: `zusatz` und `rolle` heißen bewusst verschieden: Der Zusatz einer Partei
#: wird wörtlich gesetzt, mit Klammern und Anführungszeichen, wie er dasteht;
#: die Rolle unter einer Unterschrift ist ein bloßes Wort.
PARTEI_FELDER = frozenset({"name", "anschrift", "zusatz"})
UNTERSCHRIFT_FELDER = frozenset({"name", "rolle"})

#: Zwei Parteien stehen nebeneinander, zwei Unterschriften ebenso. Eine dritte
#: bräuchte einen anderen Satz — und den gibt es nicht (ADR 0048).
URKUNDE_MAX_PARTEIEN = 2
URKUNDE_MAX_UNTERSCHRIFTEN = 2
PARTEI_MAX_ANSCHRIFTZEILEN = 4
TITEL_MAX_ZEICHEN = 200

TYPEN = ("brief", "email", "rechnung", "urkunde")

#: Wörter, unter denen jemand den Typ `urkunde` sucht. Sie sind keine Typen —
#: aber wer eines davon schreibt, soll erfahren, wie der Typ heißt, statt eine
#: Liste zu lesen, in der sein Wort nicht vorkommt.
GEMEINT_URKUNDE = frozenset({
    "vertrag", "vereinbarung", "erklaerung", "erklärung", "nachweis",
    "vollmacht", "schriftstueck", "schriftstück", "dokument", "bestaetigung",
    "bestätigung", "protokoll",
})

#: Ein Feld des einen Erzeugnisses, das im anderen nichts bedeutet — mit dem
#: Namen, der stattdessen gemeint ist. Ein Brief an eine Mailadresse und eine
#: Mail an eine Postanschrift sind beides Dokumente, die niemanden erreichen.
STATTDESSEN = {"brief": {"an": "empfaenger", "cc": "verteiler", "antwort_auf": None,
                         # Ein Blindverteiler steht auf keinem Briefbogen: Wer
                         # eine Kopie bekommt, ohne dass es im Verteiler steht,
                         # ist auf Papier schlicht nicht vorgesehen.
                         "bcc": None},
               "email": {"empfaenger": "an", "verteiler": "cc", "vermerke": None,
                         "form": None, "betreff_kurz": None, "infoblock": None,
                         "signatur": None, "anlagen": None, "norm": None},
               # Eine Rechnung ist ein Schreiben auf Papier oder als PDF — die
               # Mailfelder bedeuten dort dasselbe wie im Brief: nichts (#115).
               "rechnung": {"an": "empfaenger", "cc": "verteiler", "antwort_auf": None,
                            "bcc": None},
               # Eine Urkunde hat kein Anschriftfeld und keinen Betreff, sie wird
               # nicht gegrüßt und nicht gefaltet. Fast jedes Brieffeld bedeutet
               # hier nichts; die mit Entsprechung nennen sie (ADR 0048).
               "urkunde": {"betreff": "titel", "empfaenger": "parteien",
                           "unterzeichner": "unterschriften", "datum": "ort_datum",
                           "betreff_kurz": None, "anrede": None, "gruss": None,
                           "signatur": None, "form": None, "norm": None,
                           "vermerke": None, "infoblock": None, "verteiler": None,
                           "anlagen_dateien": None, "eingebettet": None,
                           "an": None, "cc": None, "bcc": None, "antwort_auf": None,
                           "brief": None}}

#: Betreffgrenze der Mail. RFC 5322 begrenzt die Kopfzeile auf 78 Zeichen; was
#: darüber steht, wird gefaltet und in der Übersicht vieler Programme
#: abgeschnitten. Das ist keine Aussage der Norm, sondern eine des Mediums.
EMAIL_BETREFF_MAX = 78

#: Ab hier warnt der Linter. Die Vorschaufenster der gängigen Programme
#: zeigen rund 60 Zeichen; was dahinter steht, liest niemand vor dem Öffnen.
EMAIL_BETREFF_VORSCHAU = 60

#: Wie viel eine Nachricht größer wird als ihre Anhänge.
#:
#: MIME kodiert Anhänge base64: aus drei Byte werden vier. Der Faktor steht
#: hier als Bruch und nicht als gerundete Prozentzahl — er ist keine Messung,
#: sondern die Definition der Kodierung (RFC 2045, Abschnitt 6.8). Microsoft
#: nennt dieselbe Größe in seiner Grenzentabelle als „an additional 33%
#: translation encoding increase“.
#:
#: Er ist der Grund, warum hier die Nachricht gemessen wird und nicht die
#: Datei: Eine 9-MB-Datei geht als 12-MB-Nachricht hinaus, und die Grenzen der
#: Empfänger gelten der Nachricht.
KODIERUNGSAUFSCHLAG = 4 / 3

#: Die Stufen, an denen ein Anhang auffällt — von der schärfsten Grenze zur
#: weitesten. Jede mit ihrer Quelle, gemessen am 29.08.2026 (Issue #183);
#: keine davon steht in einer Norm, deshalb Ebene `praxis` und nie ein Fehler.
#:
#: MB heißt hier 1 048 576 Byte. Weder Microsoft noch Google sagen, welche der
#: beiden Bedeutungen sie meinen; die engere zu nehmen warnt eher zu früh als
#: zu spät, und das ist die richtige Richtung für eine Warnung.
EMAIL_ANHANG_STUFEN = (
    (10 * 1_048_576, "ein lokaler Exchange-Server nimmt sie im Standard nicht an"),
    (25 * 1_048_576, "auch ein persönliches Gmail-Konto nicht"),
    (35 * 1_048_576, "auch ein Microsoft-365-Postfach im Standard nicht"),
)

#: Der Abschnitt `email:` im Profil. Ohne Liste bliebe ein Tippfehler dort
#: stumm — dieselbe Fehlerart, gegen die `_melde_unbekannte` im Frontmatter
#: gebaut wurde.
PROFIL_EMAIL_FELDER = frozenset({
    "absender", "anzeigename", "position", "web", "datenschutz",
    "pflichtangaben", "zusatz", "gruss", "logo",
    # Seit #105: eigene Nummern für die Signatur. Fehlt `telefon`, gilt der
    # Wert aus dem Informationsblock — kein Feld wurde umbenannt, wer nur den
    # Informationsblock pflegt, bekommt dieselbe Signatur wie bisher.
    "telefon", "mobil",
    # Ob gesiezt oder geduzt wird. Steuert NUR Warnungen, nie eine Änderung am
    # Text: Wie jemand seine Leser anspricht, entscheidet er selbst.
    "anrede",
    # Die ständige Blindkopie ins eigene Archiv (#272). Sie tritt NEBEN ein
    # `bcc:` im Frontmatter, nicht an dessen Stelle, und bleibt sichtbar: Der
    # Hinweis auf eine gesetzte Blindkopie wird aus der fertigen Datei gelesen
    # und erscheint deshalb auch für diese Adresse.
    "bcc",
    # Eine fertige Signatur, die woanders erzeugt wurde (#275). Beide Angaben
    # sind Pfade relativ zum Profilordner — dieselbe Grenze wie bei
    # `email.logo`, gehalten von `cli.datei_aus_dem_profilordner`. Die
    # HTML-Fassung ERSETZT die aus dem Profil gebaute Signatur; die
    # Textfassung tut dasselbe im Textteil, damit beide Teile dasselbe sagen.
    "signatur_html", "signatur_text",
    # Der Schreibstil des Absenders (ADR 0053). Geteilt in einen prüfbaren und
    # einen unprüfbaren Teil — siehe PROFIL_STIL_FELDER.
    "stil",
    # Der Ordner, in den `aufraeumen` beantwortete Eingangspost legt (#431).
    # Ohne diese Zeile wird nichts verschoben: Der IMAP-Sonderordner
    # `\Archive` ist an vielen Einrichtungen nicht gekennzeichnet — an den
    # Konten des Betreibers gemessen gibt es ihn nicht —, und nach einem
    # Ordnernamen zu raten verschiebt im Zweifel in den falschen.
    "ablage",
})

#: Der Abschnitt `email.stil:` (ADR 0053). Drei Felder, und die Grenze zwischen
#: ihnen ist die Zusage:
#:
#:   person    ich oder wir. Prüfbar: `pruefe_email_ton` warnt, wenn der Text
#:             die andere Form benutzt.
#:   floskeln  Eigene Wendungen, die der Absender nicht lesen will. Prüfbar wie
#:             die feste Liste in FLOSKELN, nur aus dem Profil.
#:   hinweise  Prosa für das Modell, das formuliert. Geprüft wird NUR die Form
#:             (Liste von Zeichenketten, begrenzte Länge), nie der Inhalt.
#:
#: Warum `hinweise` ungeprüft bleibt: falzmarke gibt Profildaten an kein Modell
#: weiter und versteht keinen Satz. Eine Prüfung, die „Fristen immer als Datum“
#: einzuhalten behauptete, wäre genau die Zusage, die das Werkzeug nicht halten
#: kann. Es überträgt die Vorgabe — `SKILL.md` Schritt 4 sagt, wer sie liest —
#: und erzwingt sie nicht. Dieselbe Linie wie ADR 0039.
PROFIL_STIL_FELDER = frozenset({"person", "floskeln", "hinweise"})

#: Die beiden Formen, die `email.stil.person:` kennt.
STIL_PERSONEN = ("ich", "wir")

#: Nur die Subjektform, bewusst eng. „unser Angebot“ schreibt auch ein
#: Einzelunternehmer, „mein Eindruck“ auch jemand, der sonst „wir“ sagt. Eine
#: Warnung, die bei gültigem Text anschlägt, kostet Vertrauen in alle anderen —
#: dieselbe Grenze wie bei `SIEZEN`/`DUZEN` (#133).
STIL_PERSONENMUSTER = {
    "ich": re.compile(r"\bwir\b", re.I),
    "wir": re.compile(r"\bich\b", re.I),
}

#: Grenzen des Abschnitts. Keine Normaussage, sondern der Datenvertrag: Eine
#: Liste mit 500 Einträgen oder ein Absatz als „Floskel“ ist ein Tippfehler,
#: und ein Tippfehler soll melden statt stillschweigend nichts zu tun.
STIL_FLOSKELN_MAX = 20
STIL_FLOSKEL_ZEICHEN = 60
STIL_HINWEISE_MAX = 10
STIL_HINWEIS_ZEICHEN = 200

#: Der Abschnitt `rechnung:` im Profil (#116). Nur, was ein Brief nicht braucht:
#: Name, Straße, PLZ und Ort stehen unter `absender:` und werden von dort
#: gelesen — doppelt gepflegt liefen die beiden Fassungen auseinander.
PROFIL_RECHNUNG_FELDER = frozenset({"ust_idnr", "steuernummer", "land", "bank", "adresse",
                                    "kleinunternehmer", "kleinunternehmer_hinweis"})

#: `rechnung.bank` (#117): das Konto für den Zahlungsweg in der XML. Die
#: Fußzeile trägt die IBAN weiter als Text für Menschen; das Feld ist die
#: Fassung für die Maschine, und die Prüfung hält beide zusammen.
PROFIL_BANK_FELDER = frozenset({"iban", "bic"})

#: Die beiden Anreden, die das Profil kennt.
ANREDEN = ("sie", "du")

#: Wörter in Versalien, die keine sind: Rechtsformen, Bank- und Registerangaben.
#: Sie stehen so im Handelsregister und lesen sich nicht wie Geschrei.
VERSALIEN_ERLAUBT = frozenset({
    "GMBH", "AG", "KG", "OHG", "UG", "EG", "EV", "SE", "GBR", "MBH",
    "IBAN", "BIC", "HRA", "HRB", "USTID", "USTIDNR", "ID", "PLZ",
    "EUR", "USD", "CHF", "AGB", "DIN", "ISO", "PDF", "URL", "EU", "DE",
})

#: Ab so vielen Buchstaben gilt ein Wort in Versalien als Geschrei. Zwei- und
#: dreistellige Kürzel gibt es zu viele, um sie alle aufzuzählen.
VERSALIEN_AB = 4

INFOBLOCK_FELDER = frozenset(schluessel for schluessel, _ in INFOBLOCK_REIHENFOLGE)

URL_MUSTER = re.compile(r"\bhttps?://\S*", re.I)
#: Der Zaun eines abgesetzten Auszugs, wie CommonMark ihn schreibt: drei oder
#: mehr Backticks oder Tilden, bis zu drei Leerzeichen eingerückt.
AUSZUG_ZAUN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
#: Ein Auszug im Fließtext. Gemessen wird, was zwischen den Backticks steht —
#: das ist der Wortlaut, der unverändert bleiben soll.
AUSZUG_INLINE = re.compile(r"`([^`\n]+)`")
#: Grobform einer E-Mail-Adresse. Was sie offenlässt, prüft `adresse_grund()`.
EMAIL_MUSTER = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
#: Telefonnummer in der Schreibweise der Norm.
#:
#: Bis Issue #133 stand hier `^\+?[\d]{2,4}(\s\d+)*(-\d+)?$` — zwei bis vier
#: Ziffern für die Vorwahl. Deutsche Ortsnetzkennzahlen sind zwei- bis
#: fünfstellig, mit der führenden Null also drei- bis sechsstellig. Alles ab
#: `09401` wurde damit gemeldet, obwohl es richtig war: die Vorwahlen kleinerer
#: Orte, ein erheblicher Teil aller Festnetzanschlüsse. Die Quelle der Regel
#: nennt selbst `09161 6209800`.
#:
#: International steht die Kennzahl OHNE die Null hinter der Ländervorwahl —
#: deshalb zwei Zweige statt einem. Vorher ging `+49 9401 …` durch und
#: `09401 …` nicht: dieselbe Nummer, je nach Notation anders beurteilt.
TELEFON_MUSTER = re.compile(r"^(?:\+\d{1,3}\s\d{1,5}|0\d{2,5})(?:\s\d+)*(?:-\d+)?$")

#: Zeichen, die in einer Telefonnummer nach der Norm nicht vorkommen.
TELEFON_FREMDZEICHEN = ("(", ")", "/", ".", ",", ";")


def telefon_grund(text: str) -> str:
    """Was an dieser Nummer nicht passt — als Satz, nicht als Musterform.

    Die alte Meldung wiederholte nur die Sollform („Vorwahl mit Leerzeichen,
    Durchwahl mit Bindestrich“). Im Fall, der Issue #133 auslöste, war beides
    erfüllt; sie nannte also zwei Dinge, die stimmten, und verschwieg das
    Eigentliche. Wer das liest — auch eine Maschine — fügt einen Bindestrich
    ein, der dort nicht hingehört.
    """
    fremd = [z for z in TELEFON_FREMDZEICHEN if z in text]
    if fremd:
        return ("enthält " + ", ".join(f"`{z}`" for z in fremd)
                + " — die Norm setzt Vorwahl und Rufnummer nur durch ein Leerzeichen ab")
    if text != text.strip():
        return "beginnt oder endet mit einem Leerzeichen"
    if not text.startswith(("0", "+")):
        return "beginnt weder mit `0` noch mit `+` — die Vorwahl fehlt"
    if " " not in text:
        return "hat kein Leerzeichen zwischen Vorwahl und Rufnummer"
    if text.startswith("0") and not re.match(r"^0\d{2,5}\s", text):
        return ("hat eine Vorwahl von " + str(len(text.split(" ")[0]))
                + " Stellen — mit der führenden Null sind drei bis sechs vorgesehen")
    return "folgt nicht der Schreibweise der Norm"


#: Ein Domain-Label: Buchstaben, Ziffern, Bindestriche — aber nicht am Rand.
#:
#: `\w` statt `[A-Za-z0-9]`, damit internationale Namen (`ö.de`) hier NICHT
#: durchfallen: Sie sind nach RFC 6531 zulässig und gehören nach ADR 0035 auf
#: die Ebene Praxis, also zur Warnung — nicht zum Fehler. Der Unterstrich, den
#: `\w` mitbringt, ist ausgeschlossen: In Domänennamen kommt er nicht vor.
DOMAIN_LABEL = re.compile(r"^(?!-)(?!.*_)[\w-]+(?<!-)$")


def adresse_grund(eintrag: str, adresse: str) -> str | None:
    """Was an dieser Adresse nicht stimmt — oder None, wenn sie taugt.

    `parseaddr` zerlegt die Klammerform nach RFC 5322; das bleibt so, ein
    eigener Ausdruck träfe weniger Fälle. Geprüft wird hier, was `parseaddr`
    **offenlässt** — und das ist mehr, als es auf den ersten Blick scheint.

    Gemessen am 28.08.2026 gegen achtzehn Eingaben: Acht ungültige kamen durch,
    darunter der doppelte Punkt (`max@firma..de`) und ein Bindestrich am Rand
    eines Labels. Issue #125 nannte vier andere; zwei davon fing die Grobform
    schon ab. Wer nur `parseaddr` betrachtet, unterschätzt die eine Hälfte und
    übersieht die andere.
    """
    # `parseaddr` entfernt Leerzeichen aus der Adresse: „max@firma .de“ wird zu
    # „max@firma.de“. Ein Tippfehler würde damit still zu einer ANDEREN, gültigen
    # Adresse repariert und der Brief ginge dorthin. Genau das darf nicht sein.
    innen = eintrag.strip()
    if innen.endswith(">") and "<" in innen:
        innen = innen[innen.rindex("<") + 1:-1].strip()
    if innen != adresse and innen.replace(" ", "") == adresse:
        return "enthält ein Leerzeichen — gemeint ist vermutlich " + f"`{adresse}`"

    if adresse.count("@") != 1:
        return "hat nicht genau ein `@`"
    lokal, _, domain = adresse.partition("@")

    if not lokal:
        return "hat keinen Empfängerteil vor dem `@`"
    if lokal.startswith(".") or lokal.endswith("."):
        return "beginnt oder endet vor dem `@` mit einem Punkt"
    if ".." in lokal:
        return "hat zwei Punkte hintereinander vor dem `@`"

    if "." not in domain:
        return "hat keinen Punkt im Domänenteil — die Endung fehlt"
    labels = domain.split(".")
    if any(not teil for teil in labels):
        return "hat einen leeren Teil im Domänennamen — zwei Punkte oder ein Punkt am Rand"
    fehlerhaft = [teil for teil in labels if not DOMAIN_LABEL.match(teil)]
    if fehlerhaft:
        teil = fehlerhaft[0]
        # Den tatsaechlichen Grund nennen, nicht den haeufigsten: Wer bei einem
        # Unterstrich liest, Bindestriche stuenden falsch, sucht an der falschen
        # Stelle.
        if "_" in teil:
            warum = "Unterstriche kommen in Domänennamen nicht vor"
        elif teil.startswith("-") or teil.endswith("-"):
            warum = "Bindestriche stehen nicht am Anfang oder Ende"
        else:
            warum = "erlaubt sind Buchstaben, Ziffern und Bindestriche"
        return f"hat einen unzulässigen Teil im Domänennamen: `{teil}` — {warum}"
    if len(labels[-1]) < 2 or not labels[-1].isalpha():
        return "hat keine gültige Endung"
    return None


def adresse_ist_international(adresse: str) -> bool:
    """Nicht-ASCII in der Adresse.

    Nach RFC 6531 zulässig, von vielen Servern aber abgelehnt. Das ist eine
    Aussage über die Praxis, nicht über die Technik — nach ADR 0035 also nie
    ein Fehler, sondern eine Warnung.
    """
    return not adresse.isascii()
ISO_DATUM = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class Befund:
    zeile: int
    regel: str
    schwere: str
    meldung: str
    korrektur: str = ""

    def als_zeile(self, datei: str) -> str:
        marke = "FEHLER " if self.schwere == FEHLER else "WARNUNG"
        ort = f"{datei}:{self.zeile}" if self.zeile else datei
        text = f"{marke} {ort} {self.regel} — {self.meldung}"
        return f"{text}\n         Korrektur: {self.korrektur}" if self.korrektur else text

    def als_dict(self) -> dict:
        return {
            "zeile": self.zeile, "regel": self.regel, "schwere": self.schwere,
            "meldung": self.meldung, "korrektur": self.korrektur,
        }


@dataclass
class Bericht:
    befunde: list[Befund] = field(default_factory=list)

    def fehler(self, zeile: int, regel: str, meldung: str, korrektur: str = "") -> None:
        """Meldet einen Fehler — soweit die Quellenlage das trägt.

        Alle Maße und Schreibregeln stammen aus Sekundärquellen; der Abgleich
        mit dem Originaltext der DIN 5008:2020-03 steht aus. Solange das so
        ist, darf nur als Fehler gelten, was mehrfach belegt ist. Eine Regel
        aus einer einzigen Quelle wird hier zur Warnung und nennt das in der
        Meldung; eine Regel ohne Beleg wird gar nicht gemeldet.

        Die Herabstufung sitzt bewusst an dieser einen Stelle: Jeder Fehler im
        Linter läuft hier durch, und eine neue Prüfung erbt die Regel, ohne
        dass jemand daran denken muss.
        """
        stufe = regeln.deckel_von_lint(regel)
        if stufe == regeln.DECKEL_KEINE:
            return
        if stufe == regeln.DECKEL_WARNUNG:
            hinweis = regeln.quellenhinweis(regel)
            self.befunde.append(Befund(
                zeile, regel, WARNUNG,
                f"{meldung} — {hinweis}" if hinweis else meldung, korrektur))
            return
        self.befunde.append(Befund(zeile, regel, FEHLER, meldung, korrektur))

    def warnung(self, zeile: int, regel: str, meldung: str, korrektur: str = "") -> None:
        self.befunde.append(Befund(zeile, regel, WARNUNG, meldung, korrektur))

    @property
    def anzahl_fehler(self) -> int:
        return sum(1 for b in self.befunde if b.schwere == FEHLER)

    @property
    def anzahl_warnungen(self) -> int:
        return sum(1 for b in self.befunde if b.schwere == WARNUNG)

    @property
    def ok(self) -> bool:
        return self.anzahl_fehler == 0

    def als_text(self, datei: str) -> str:
        zeilen = [b.als_zeile(datei) for b in self.befunde]
        zeilen.append(f"lint: {self.anzahl_fehler} Fehler, {self.anzahl_warnungen} Warnungen")
        return "\n".join(zeilen)

    def als_dict(self) -> dict:
        return {
            "ok": self.ok,
            "fehler": self.anzahl_fehler,
            "warnungen": self.anzahl_warnungen,
            "befunde": [b.als_dict() for b in self.befunde],
        }


# ── Frontmatter ─────────────────────────────────────────────────────────────

def _feldzeile(kopf_roh: str, feld: str) -> int:
    """Die Zeile, in der ein Feld im Frontmatter steht — für die Meldung.

    `kopf_roh` beginnt mit einem Zeilenumbruch: Beide Stellen, die es erzeugen,
    schneiden mit `text.split("\n---", 2)[0][3:]`, und das entfernt die drei
    Striche der Eröffnungszeile, nicht den Umbruch dahinter. Die erste Zeile
    der Liste ist deshalb leer und steht für ebenjene `---`-Zeile — die
    Zählung ab 1 trifft damit schon die Zeile in der Datei.

    Bis Issue #184 stand hier `return nummer + 1`, gedacht als Ausgleich für
    genau diese `---`-Zeile. Sie war aber bereits mitgezählt, und so nannte
    **jede** Frontmatter-Meldung eine Zeile zu viel: `datum:` in Zeile 6 wurde
    als Zeile 7 gemeldet. Niemandem aufgefallen, weil kein Test die gemeldete
    Zahl je gegen die Datei gehalten hat — `tests/test_lint.py` tut das jetzt.
    """
    return _feldstelle(kopf_roh, feld)[0]


def _feldstelle(kopf_roh: str, feld: str) -> tuple[int, str]:
    """Zeile und roher Wert eines Feldes im Frontmatter, in einem Durchgang.

    Der Wert ist, was hinter `feld:` steht. Steht dort nichts, ist es die
    nächste nicht-leere Zeile: `an:` mit `[ … ]` auf der Folgezeile ist eine
    Flow-Liste wie `an: [ … ]` (Review an PR #573).
    """
    zeilen = kopf_roh.splitlines()
    for nummer, zeile in enumerate(zeilen, start=1):
        if zeile.strip().startswith(f"{feld}:"):
            rest = zeile.strip()[len(feld) + 1:].strip()
            if not rest:
                rest = next((z.strip() for z in zeilen[nummer:] if z.strip()), "")
            return nummer, rest
    # Ohne Frontmatter-Text — zwei Aufrufer geben `""` mit — bleibt nur der
    # Dateianfang. Das ist keine Fundstelle, sondern das Eingeständnis, keine
    # zu haben.
    return 1, ""


def pruefe_datum(wert, zeile: int, bericht: Bericht) -> None:
    """Nur ein existierendes ISO-Datum.

    Bis v0.1.2 rutschte `datum: morgen` unbemerkt durch und stand wörtlich im
    Brief; `2026-13-45` endete in einem Traceback aus PyYAML.
    """
    if isinstance(wert, dt.date):
        return
    text = str(wert).strip()
    # `fromisoformat` nimmt seit Python 3.11 auch das Basisformat `20260825`.
    # Der Datenvertrag nennt JJJJ-MM-TT — was dort steht, gilt.
    try:
        if not ISO_DATUM.match(text):
            raise ValueError(text)
        dt.date.fromisoformat(text)
    except ValueError:
        bericht.fehler(
            zeile, "datum",
            f"„{text}“ ist kein Datum",
            "als ISO-Datum schreiben, z. B. 2026-08-25 — die Ausgabeform bestimmt das Profil",
        )


def pruefe_dialekt(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """Der Wert des Feldes `dialekt`.

    Ein Tippfehler darf nicht stillschweigend zur alten Fassung führen: Der
    Brief sähe dann anders aus als geschrieben, und die Meldung, die erklärt
    warum, käme nie. Die Liste der Fassungen steht in `markdown.py` — hier
    stünde sie ein zweites Mal und liefe auseinander.
    """
    from falzmarke import markdown as markdown_modul

    wert = kopf.get("dialekt")
    if wert is None:
        return
    try:
        markdown_modul.pruefe_fassung(wert)
    except markdown_modul.MarkdownFehler as fehler:
        bericht.fehler(
            _feldzeile(kopf_roh, "dialekt"), "dialekt", fehler.meldung,
            "ohne das Feld gilt die Fassung 1.0 — bestehende Briefe ändern sich nicht")


def _melde_unbekannte(
    schluessel, erlaubt: frozenset, regel: str, kopf_roh: str, bericht: Bericht,
    zeile: int | None = None,
) -> None:
    """Ein Feld, das niemand liest, ist ein Fehler — kein Grund zum Schweigen.

    Bis v0.4.0 verwarf der Renderer jeden Schlüssel, den er nicht abfragte.
    `signatur:` im Brief blieb damit wirkungslos, ohne ein Wort. Das
    widerspricht der Zusage, mit der das Werkzeug antritt: abbrechen statt
    still etwas anderes zu setzen.
    """
    import difflib

    for feld in schluessel:
        if feld in erlaubt:
            continue
        nah = difflib.get_close_matches(str(feld).lower(), sorted(erlaubt), n=1, cutoff=0.6)
        rat = (f"meintest du `{nah[0]}`?" if nah
               else "erlaubt sind: " + ", ".join(sorted(erlaubt)))
        # `zeile` für verschachtelte Felder (#115): `_feldzeile` findet nur die
        # oberste Ebene und fiele für ein Feld in einer Position auf Zeile 1
        # zurück — gemessen, nicht vermutet. Dann nennt der Aufrufer die Zeile
        # des umschließenden Feldes.
        bericht.fehler(
            zeile if zeile is not None else _feldzeile(kopf_roh, str(feld)), regel,
            f"`{feld}` ist kein Feld des Datenvertrags", rat,
        )


def _adressen(wert) -> list[str]:
    """Die Einträge eines Feldes, das einen Wert oder eine Liste davon nimmt.

    Ein Wahrheitswert oder eine Zahl (`cc: yes`, `an: 42`) kommt als ein Eintrag
    zurück, statt mit TypeError abzubrechen (Nachreview #571). Alles andere wie
    bisher, auch für `anlagen_dateien`: Eine Zuordnung liefert ihre Schlüssel
    (Review an PR #573). Den Typ eines Adressfeldes meldet `pruefe_adressfeld`
    selbst, bevor es Einträge liest.
    """
    if isinstance(wert, str):
        return [wert]
    if isinstance(wert, (bool, int, float)):
        return [str(wert)] if wert else []
    return [str(z) for z in (wert or [])]


def _yaml_skalar(text: str, *, flow: bool = False) -> str:
    """`text` so, dass YAML ihn als genau diesen String zurückliest.

    `Erika <c@example.org>` bleibt, wie es ist. Beginnt der Text mit einem
    Anführungszeichen, etwa `"Dr. Erika Muster" <c@example.org>`, liest YAML
    das als gequoteten Wert mit Rest dahinter und bricht ab (Review an PR #528).
    Dann kommt er in einfache Anführungszeichen, ein Apostroph verdoppelt.

    `flow` prüft den Text als Eintrag einer Liste in eckigen Klammern: Dort
    trennt schon ein Komma, was als Zeilenwert noch ein Text war.
    """
    import yaml

    try:
        if flow:
            if yaml.safe_load(f"[{text}]") == [text]:
                return text
        elif yaml.safe_load(text) == text:
            return text
    except yaml.YAMLError:
        pass
    return "'" + text.replace("'", "''") + "'"


def _art(wert) -> str:
    """Wie YAML einen Wert gelesen hat, der keine Adresse ist, für die Meldung."""
    if isinstance(wert, bool):
        return "ein Wahrheitswert (YAML liest `yes`, `no`, `on`, `off` so)"
    if isinstance(wert, (int, float)):
        return "eine Zahl"
    if isinstance(wert, list):
        return "eine Liste"
    if isinstance(wert, dict):
        return "eine Zuordnung `name: wert`"
    if wert is None:
        return "leer"
    return f"ein Wert vom Typ {type(wert).__name__}"


def _typ_abhilfe(wert, feld: str, form: str) -> str:
    """Abhilfe für einen Wert unter `an`, `cc` oder `bcc`, der kein Text ist.

    `form` ist die Stelle wie bei `_komma_abhilfe`. Eine Zuordnung mit genau
    einem Paar ist fast immer ein Name mit Doppelpunkt, `Firma: Muster <…>`:
    YAML liest den Doppelpunkt mit Leerzeichen als Trenner. Der Rat setzt den
    Namen in Anführungszeichen, denn auch `parseaddr` liest einen Doppelpunkt
    ohne sie als Gruppe und verlöre „Firma“ (Review an PR #573).
    """
    if isinstance(wert, dict) and len(wert) == 1:
        (schluessel, rest), = wert.items()
        if isinstance(schluessel, str) and isinstance(rest, str):
            klammer = re.fullmatch(r"(.*?)\s*<([^<>\s]+@[^<>\s]+)>\s*", rest)
            text = (f'"{schluessel}: {klammer.group(1)}" <{klammer.group(2)}>' if klammer
                    else f"{schluessel}: {rest}")
            wert_yaml = _yaml_skalar(text, flow=form == "flow")
            rat = "Doppelpunkt mit Leerzeichen dahinter: YAML liest den Eintrag als Zuordnung, "
            if form == "block":
                return rat + f"in der Liste unter `{feld}:` nur diesen Eintrag ersetzen durch `- {wert_yaml}`"
            if form == "flow":
                return rat + f"in der Liste `{feld}: [ … ]` nur diesen Eintrag ersetzen durch `{wert_yaml}`"
            return rat + f"im Frontmatter `{feld}: {wert_yaml}`"
    if isinstance(wert, dict):
        return "Doppelpunkt mit Leerzeichen dahinter: YAML liest den Wert als Zuordnung, ihn in Anführungszeichen setzen"
    if form == "skalar":
        return f"`{feld}: name@beispiel.de` oder je Adresse eine Zeile `- name@beispiel.de` darunter"
    return f"in der Liste unter `{feld}:` an dieser Stelle eine Adresse eintragen oder den Eintrag entfernen"


def _komma_abhilfe(eintrag: str, feld: str, *, form: str = "skalar",
                   ort: str = "frontmatter") -> str:
    """Abhilfe für einen Adresseintrag, den `parseaddr` nicht zerlegt.

    Ein Komma trennt für RFC 5322 zwei Einträge (#519). Steht links davon schon
    eine Adresse, sind es wirklich zwei Empfänger: Sie gehören in zwei Einträge
    der Liste. Quoten machte daraus einen, die erste Adresse fiele still weg
    (Review an PR #523). Sonst ist es ein Name mit Komma. Der vorgeschlagene
    Wert steht YAML-fertig da, ein Apostroph im Namen ist verdoppelt.

    Der Rat passt zu der Stelle, an der der Eintrag steht (#544). `form` ist
    `skalar` (`an: …`), `block` (je Eintrag eine Zeile `- …`) oder `flow`
    (`an: [ … ]`). In einer Liste ersetzt der Rat nur diesen Eintrag: Eine Zeile
    `an: …` für das ganze Feld hätte die übrigen Empfänger gelöscht, und `lint`
    hätte danach geschwiegen. In einer Flow-Liste steht der Eintrag ohne `- `,
    sonst bricht das YAML (Nachreview #571). `ort` sagt der Aufrufer:
    `profil` für `email.absender`, das dort `absender:` unter `email:` heißt.
    """
    from email.headerregistry import Address
    from email.utils import getaddresses

    flow = form == "flow"
    teile = getaddresses([eintrag])
    if len(teile) > 1 and all("@" in adresse for _, adresse in teile):
        if ort == "profil":
            return f"zwei Adressen in einem Eintrag: `{feld}:` nimmt genau eine Adresse"
        werte = [_yaml_skalar(str(Address(name, *adresse.split("@", 1))), flow=flow)
                 for name, adresse in teile]
        if flow:
            return ("zwei Adressen in einem Eintrag: in der Liste `" + feld + ": [ … ]` "
                    "nur diesen Eintrag durch zwei ersetzen, "
                    + " und ".join(f"`{w}`" for w in werte))
        zeilen = " und ".join(f"`- {w}`" for w in werte)
        if form != "skalar":
            return (f"zwei Adressen in einem Eintrag: in der Liste unter `{feld}:` nur diesen "
                    f"Eintrag durch zwei Zeilen ersetzen, {zeilen}")
        return (f"zwei Adressen in einem Eintrag: aus `{feld}: …` wird der Listenkopf `{feld}:` "
                f"allein, darunter je Adresse eine Zeile, {zeilen}")
    komma = re.fullmatch(r"\s*([^\"<>@]*,[^\"<>@]*?)\s*<([^<>\s]+@[^<>\s]+)>\s*", eintrag)
    if not komma:
        return "erwartet wird `name@beispiel.de` oder `Name <name@beispiel.de>`"
    yaml_wert = _yaml_skalar(f'"{komma.group(1)}" <{komma.group(2)}>', flow=flow)
    rat = "Komma im Namen: Namen in Anführungszeichen setzen, "
    if form == "block":
        return rat + f"in der Liste unter `{feld}:` nur diesen Eintrag ersetzen durch `- {yaml_wert}`"
    if flow:
        return rat + f"in der Liste `{feld}: [ … ]` nur diesen Eintrag ersetzen durch `{yaml_wert}`"
    if ort == "profil":
        return rat + f"im Profil unter `email:` die Zeile `{feld.split('.', 1)[1]}: {yaml_wert}`"
    return rat + f"im Frontmatter `{feld}: {yaml_wert}`"


def pruefe_adressfeld(wert, feld: str, kopf_roh: str, bericht: Bericht, *,
                      ort: str = "frontmatter") -> None:
    """`erika@example.de` oder `Muster GmbH <post@example.de>` — sonst nichts.

    Geparst wird mit `email.utils.parseaddr` aus der Standardbibliothek, nicht
    mit einem eigenen Ausdruck: Die Klammerform ist in RFC 5322 festgelegt und
    hat mehr Fälle, als ein handgeschriebenes Muster trifft.

    `ort` sagt der Aufrufer, nicht der Feldname: `frontmatter` für `an`, `cc`
    und `bcc`, die eine Adresse oder eine Liste nehmen, `profil` für
    `email.absender`, das genau eine Adresse nimmt. Eine Liste dort ging bisher
    ohne Befund durch und wurde beim Versand zu `str(list)`, also zu einem
    kaputten Absender (Nachreview #571).
    """
    from email.utils import parseaddr

    zeile, roh = _feldstelle(kopf_roh, feld)
    if ort == "profil" and not isinstance(wert, str):
        name = feld.split(".", 1)[1]
        bericht.fehler(zeile, feld, f"`{name}:` nimmt genau eine Adresse, im Profil steht {_art(wert)}",
                       f"im Profil unter `email:` eine Zeile `{name}: name@beispiel.de`")
        return
    if not isinstance(wert, (str, list)):
        bericht.fehler(zeile, feld, f"`{feld}:` ist weder eine Adresse noch eine Liste, sondern {_art(wert)}",
                       _typ_abhilfe(wert, feld, "skalar"))
        return
    if isinstance(wert, str):
        form = "skalar"
    else:
        form = "flow" if roh.startswith("[") else "block"
    for eintrag in [wert] if isinstance(wert, str) else wert:
        if not isinstance(eintrag, str):
            bericht.fehler(zeile, feld, f"ein Eintrag unter `{feld}:` ist keine Adresse, sondern {_art(eintrag)}",
                           _typ_abhilfe(eintrag, feld, form))
            continue
        _, adresse = parseaddr(eintrag)
        if not adresse or not EMAIL_MUSTER.match(adresse):
            bericht.fehler(zeile, feld, f"„{eintrag}“ ist keine E-Mail-Adresse",
                           _komma_abhilfe(eintrag, feld, form=form, ort=ort))
            continue
        grund = adresse_grund(eintrag, adresse)
        if grund:
            bericht.fehler(zeile, feld, f"„{eintrag}“ {grund}",
                           "erwartet wird `name@beispiel.de` oder `Name <name@beispiel.de>`")
            continue
        if adresse_ist_international(adresse):
            bericht.warnung(
                zeile, "email.adresse_international",
                f"„{adresse}“ enthält Zeichen ausserhalb von ASCII",
                "nach RFC 6531 zulässig, aber viele Server nehmen solche Adressen nicht an")


def _pruefe_ausschluss(kopf: dict, typ: str, kopf_roh: str, bericht: Bericht) -> None:
    """Felder des jeweils anderen Erzeugnisses melden, mit dem gemeinten Namen.

    Ohne diese Prüfung liefe der Fall über `_melde_unbekannte` und läse sich als
    „`empfaenger` ist kein Feld des Datenvertrags“ — was in einem Briefwerkzeug
    schlicht falsch klingt. Der Fehler ist nicht, dass es das Feld nicht gibt,
    sondern dass es hier nichts bedeutet.
    """
    for feld, ersatz in STATTDESSEN[typ].items():
        if kopf.get(feld) is None:
            continue
        womit = "Brief" if typ == "brief" else "E-Mail"
        wo = "in einer Urkunde" if typ == "urkunde" else f"in einem {womit}"
        rat = f"`{feld}:` durch `{ersatz}:` ersetzen" if ersatz else f"`{feld}:` entfernen"
        bericht.fehler(
            _feldzeile(kopf_roh, feld), "typ",
            f"`{feld}:` gibt es {wo} nicht", rat)


def pruefe_begleitbrief(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """`brief:` — der Brief, der als PDF an dieser Nachricht hängt (#78).

    Geprüft wird hier nur, was ohne Dateizugriff feststeht. Ob die Datei
    existiert und ob sie selbst eine Nachricht ist, meldet `setze_email` beim
    Setzen: Der Linter soll eine Briefdatei nicht nebenbei mitlesen, sonst
    wandert die halbe Prüfkette hierher.
    """
    wert = kopf.get("brief")
    if not isinstance(wert, str) or not wert.strip():
        bericht.fehler(
            _feldzeile(kopf_roh, "brief"), "brief",
            "`brief:` braucht den Pfad einer Briefdatei",
            "relativ zur Nachricht, etwa `brief: kuendigung.md`")
        return
    if not wert.strip().lower().endswith(".md"):
        bericht.fehler(
            _feldzeile(kopf_roh, "brief"), "brief",
            f"`brief: {wert}` ist keine Markdown-Datei",
            "erwartet wird die QUELLE des Briefes, nicht sein PDF — gesetzt wird "
            "er beim Bauen der Nachricht. Ein fertiges PDF gehört in "
            "`anlagen_dateien:`")


def antwort_auf_nicht_ascii(wert: str) -> tuple[str, str] | None:
    """Meldung und Korrektur, wenn `antwort_auf` ein Zeichen außerhalb von ASCII trägt.

    Eine Message-ID besteht nach RFC 5322 nur aus ASCII. Ein einziges anderes
    Zeichen, etwa ein geschütztes Leerzeichen aus der Anzeige eines
    Mailprogramms, ließ die ganze Kopfzeile kodieren, gültige Kennungen
    eingeschlossen, und die Antwort fiel aus ihrem Verlauf, ohne Meldung
    (Nachlese #602). `eml.baue` lehnt mit demselben Satz ab, für die Wege ohne
    `lint`.
    """
    for stelle, zeichen in enumerate(wert, 1):
        if not zeichen.isascii():
            meldung = (f"„{wert}“ enthält an Stelle {stelle} das Zeichen "
                       f"U+{ord(zeichen):04X}. Eine Message-ID besteht nur aus ASCII; die "
                       "Kopfzeile würde kodiert, und die Antwort fiele aus ihrem Verlauf")
            korrektur = ("die Kennung aus dem Quelltext der Ursprungsmail kopieren, nicht aus "
                         "der Anzeige; ein geschütztes Leerzeichen (U+00A0) durch ein normales "
                         "ersetzen")
            return meldung, korrektur
    return None


def antwort_auf_fehler(wert: str) -> tuple[str, str] | None:
    """Meldung und Korrektur, wenn `antwort_auf` nicht aus Message-IDs besteht.

    Zuerst ASCII, unabhängig vom Rest: Ein angehängtes geschütztes Leerzeichen
    bekam bis zum Review von #606 die Meldung über spitze Klammern, weil der Wert
    dann nicht mehr auf `>` endete, und die Korrektur verfehlte die Ursache.

    Danach darf nichts übrig bleiben als Kennungen in spitzen Klammern und
    Leerraum. Bis dahin reichte `<` vorn und `>` hinten, und `<a@x> b@x <c@x>`
    galt als gültig. `eml.baue` prüft mit derselben Funktion, weil
    `dienst.email` nicht lintet: Ohne Klammern landete der ganze Wert in
    `In-Reply-To`. Zwei Kennungen ohne Leerraum dazwischen (`<a@x><b@x>`) sind
    nach RFC 5322 eine gültige Liste; `baue` schreibt sie getrennt.
    """
    fremd = antwort_auf_nicht_ascii(wert)
    if fremd:
        return fremd
    from falzmarke.postfach import _KENNUNG

    rest = _KENNUNG.sub(" ", wert).split()
    if not rest and _KENNUNG.search(wert):
        return None
    was = f"„{rest[0]}“ in „{wert}“" if rest and _KENNUNG.search(wert) else f"„{wert}“"
    return (f"{was} ist keine Message-ID",
            "eine Message-ID steht in spitzen Klammern: `<kennung@beispiel.de>`; mehrere "
            "durch Leerzeichen getrennt, die beantwortete zuletzt")


def pruefe_email_frontmatter(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """Der Datenvertrag der E-Mail-Fassung (ADR 0034)."""
    _melde_unbekannte(kopf.keys(), EMAIL_FRONTMATTER_FELDER, "frontmatter", kopf_roh, bericht)
    pruefe_dialekt(kopf, kopf_roh, bericht)
    _pruefe_ausschluss(kopf, "email", kopf_roh, bericht)

    # `brief:` bringt Betreff und Profil mit (#78). Sie hier trotzdem zu
    # verlangen hiesse, dieselbe Angabe zweimal zu fordern — genau das, wogegen
    # die Kopplung gebaut ist. `an:` bleibt Pflicht: Eine Postanschrift ist
    # keine Mailadresse, und der Brief trägt keine.
    # `"brief" in kopf` und nicht `kopf.get("brief")`: Ein leeres Feld ist ein
    # Tippfehler, kein fehlendes Feld — es wird unten gemeldet. Geerbt wird
    # natürlich nur von einem echten Pfad.
    genannt = "brief" in kopf
    erbt = bool(kopf.get("brief"))
    for feld in EMAIL_PFLICHTFELDER:
        if kopf.get(feld):
            continue
        if erbt and feld in ERBBARE_FELDER:
            continue
        bericht.fehler(1, feld, "Pflichtfeld fehlt", f"`{feld}:` im Frontmatter ergänzen")

    if genannt:
        pruefe_begleitbrief(kopf, kopf_roh, bericht)

    for feld in ("an", "cc", "bcc"):
        # `cc: no` und `cc: 0` sind falsch, aber kein leeres Feld (Review an PR #573).
        if kopf.get(feld) not in (None, ""):
            pruefe_adressfeld(kopf[feld], feld, kopf_roh, bericht)

    betreff = str(kopf.get("betreff") or "").strip()
    if betreff:
        ort = _feldzeile(kopf_roh, "betreff")
        # Dieselben zwei Regeln wie im Brief. Sie stehen hier noch einmal, weil
        # der E-Mail-Zweig früh zurückkehrt — und weil sie in einer Mail aus
        # einem anderen Grund gelten: Das Leitwort „Betreff:“ steht im
        # Vorschaufenster neben dem, was der Client ohnehin „Betreff“ nennt.
        if betreff.lower().startswith(("betreff:", "betreff ")):
            bericht.fehler(ort, "email.betreff_leitwort", "beginnt mit dem Leitwort „Betreff“",
                           "das Leitwort entfällt — der Client schreibt es davor")
        if betreff.endswith("."):
            bericht.fehler(ort, "email.betreff_schlusspunkt", "endet mit einem Punkt",
                           "der Betreff steht ohne Schlusspunkt")
        if len(betreff) > EMAIL_BETREFF_MAX:
            bericht.fehler(
                ort, "email.betreff",
                f"{len(betreff)} Zeichen — mehr als {EMAIL_BETREFF_MAX}",
                "kürzen; viele Programme schneiden die Übersicht früher ab")
        elif len(betreff) > EMAIL_BETREFF_VORSCHAU:
            bericht.warnung(
                ort, "email.betreff",
                f"{len(betreff)} Zeichen — das Vorschaufenster zeigt oft "
                f"nur {EMAIL_BETREFF_VORSCHAU}",
                "was hinten steht, liest niemand vor dem Öffnen")

    anrede = str(kopf.get("anrede") or "").strip()
    if anrede and not anrede.endswith(","):
        bericht.fehler(_feldzeile(kopf_roh, "anrede"), "anrede", "endet nicht mit Komma",
                       "das Werkzeug hält ein Komma am Ende der Anrede für richtig")

    gruss = str(kopf.get("gruss") or "").strip()
    if gruss.endswith(","):
        bericht.fehler(_feldzeile(kopf_roh, "gruss"), "gruss", "endet mit Komma",
                       "das Werkzeug hält die Grußformel ohne Komma für richtig")

    # Zweimal dieselbe Adresse heißt: Der Empfänger bekommt die Mail zweimal,
    # oder sein Server verwirft eine — beides bemerkt der Absender nicht.
    for feld in ("an", "cc", "bcc"):
        adressen = [parseaddr(e)[1].casefold() for e in _adressen(kopf.get(feld))]
        doppelt = sorted({a for a in adressen if adressen.count(a) > 1 and a})
        if doppelt:
            bericht.fehler(
                _feldzeile(kopf_roh, feld), feld,
                "dieselbe Adresse steht mehrfach: " + ", ".join(doppelt),
                "jede Adresse einmal nennen")

    antwort = kopf.get("antwort_auf")
    if antwort and (fremd := antwort_auf_fehler(str(antwort))):
        bericht.fehler(_feldzeile(kopf_roh, "antwort_auf"), "antwort_auf", *fremd)

    # `erledigt` gilt nur für eine Antwort (#549). Warnung, kein Fehler: Ein
    # falscher Wert setzt das Fähnchen, und das ist die sichere Seite. Geprüft
    # wird der Typ, nicht der Wert: `1 in (True, False)` ist wahr, `1` zählt für
    # `faehnchen.ist_erledigt` aber nicht als Ja (Nachreview #553).
    if "erledigt" in kopf:
        erledigt = kopf.get("erledigt")
        if not antwort:
            bericht.warnung(
                _feldzeile(kopf_roh, "erledigt"), "erledigt",
                "`erledigt` ohne `antwort_auf` bewirkt nichts — es gibt keine Ursprungsmail, "
                "an der ein Fähnchen stünde",
                "`antwort_auf` mit der Message-ID der beantworteten Mail ergänzen, "
                "oder die Zeile weglassen")
        if not (isinstance(erledigt, bool)
                or (isinstance(erledigt, str) and erledigt.strip().casefold() in ("ja", "nein"))):
            bericht.warnung(
                _feldzeile(kopf_roh, "erledigt"), "erledigt",
                f"`erledigt: {erledigt}` ist weder `ja` noch `nein` — gilt als nicht erledigt, "
                "das Fähnchen wird gesetzt",
                "`erledigt: ja`, wenn die Antwort die Sache abschließt, sonst die Zeile weglassen")


#: Höflichkeitsformen, großgeschrieben. `Ihr` fehlt bewusst: „Ihr“ ist auch
#: das Possessiv der dritten Person Plural und am Satzanfang nicht von der
#: Anrede zu unterscheiden.
SIEZEN = re.compile(r"(?<![.!?]\s)\b(Sie|Ihnen|Ihre[nmrs]?)\b")

#: Dieselbe Vorsicht andersherum: `deren`, `dessen` und `da` fangen nicht mit
#: `du` an, aber `dein` steckt in nichts anderem.
DUZEN = re.compile(r"\b(du|dir|dich|dein(e[nmrs]?)?)\b")

#: Ein Wort in Versalien. Bindestriche gehören dazu (`USt-IdNr`), Ziffern nicht.
VERSALIEN = re.compile(r"\b[A-ZÄÖÜ][A-ZÄÖÜ-]{%d,}\b" % (VERSALIEN_AB - 2))


#: Wendungen, die nichts sagen — als Muster, nicht als Wortliste.
#:
#: Jede steht hier, weil sie **leer** ist: Sie liesse sich streichen, ohne dass
#: die Nachricht etwas verloere. Das ist die Aufnahmebedingung, und sie ist eng
#: gemeint. „Vielen Dank fuer die Unterlagen“ bleibt draussen — der Dank gilt
#: einer Sache. „Vielen Dank fuer Ihre Zeit“ steht drin: Er gilt nichts.
#:
#: Warum Muster und keine Liste: Dieselbe Floskel kommt in Varianten —
#: „ich hoffe, es geht Ihnen gut“ und „ich hoffe, es geht dir gut“. Sie einzeln
#: aufzuzaehlen hiesse, beim naechsten Duzen eine zu vergessen.
#:
#: Bewusst NICHT dabei: „im Anhang finden Sie“, „bei Rueckfragen stehe ich zur
#: Verfuegung“, „mit freundlichen Gruessen“. Die ersten beiden tragen eine
#: Information, die dritte ist die Grussformel. Eine Warnung, die bei
#: gueltigem Text anschlaegt, kostet Vertrauen in alle anderen (#133).
#:
#: Aus demselben Grund abgelehnt, obwohl sie auf jeder Floskelliste stehen:
#: „im Rahmen von“ (traegt in „im Rahmen der Wartung“ einen Bezug) und
#: „nicht nur …, sondern auch“ (traegt in „nicht nur die Vorlage, sondern auch
#: das Logo“ zwei Gegenstaende). Beide sind oft Schmuck und manchmal Inhalt —
#: und ein Muster, das das nicht unterscheiden kann, gehoert nicht hierher.
#: Als Prosa stehen sie in `references/stil.md` unter „Was gestrichen wird“;
#: dort liest sie ein Mensch, der den Unterschied sieht.
#:
#: „jederzeit gerne zur Verfuegung“ steht drin, „bei Rueckfragen stehe ich zur
#: Verfuegung“ nicht: Der Verstaerker ist das Leere, nicht die Erreichbarkeit.
FLOSKELN = [
    (re.compile(r"\bich hoffe,?\s+(?:diese|die)\s+(?:e-?mail|nachricht|zeilen)\b", re.I),
     "„ich hoffe, diese E-Mail …“"),
    (re.compile(r"\bich hoffe,?\s+es geht\s+(?:ihnen|dir|euch)\b", re.I),
     "„ich hoffe, es geht Ihnen gut“"),
    (re.compile(r"\bwollte (?:mich )?nur (?:kurz )?(?:melden|nachfragen|nachhaken)\b", re.I),
     "„wollte mich nur kurz melden“"),
    (re.compile(r"\bvielen dank für\s+(?:ihre|deine|eure)\s+zeit\b", re.I),
     "„vielen Dank für Ihre Zeit“"),
    (re.compile(r"\b(?:ich )?freue mich auf\s+(?:ihre|deine|eure)\s+(?:rückmeldung|antwort)\b", re.I),
     "„ich freue mich auf Ihre Rückmeldung“"),
    (re.compile(r"\bwie bereits (?:erwähnt|gesagt|besprochen)\s*,?\s*(?:möchte|wollte) ich\b", re.I),
     "„wie bereits erwähnt, möchte ich …“"),
    (re.compile(r"\bin diesem sinne\b", re.I), "„in diesem Sinne“"),
    # Ab hier die Muster aus #402. Jedes ist einzeln gegen die Bedingung oben
    # geprueft, nicht als Paket uebernommen.
    (re.compile(r"\bes ist wichtig zu (?:beachten|erwähnen|wissen)\b", re.I),
     "„es ist wichtig zu beachten“"),
    (re.compile(r"\b(?:zusammenfassend|abschließend)\s+(?:lässt sich sagen|kann man sagen)\b", re.I),
     "„zusammenfassend lässt sich sagen“"),
    (re.compile(r"\bin der heutigen\s+\w+(?:en)?\s+(?:zeit|welt|geschäftswelt)\b", re.I),
     "„in der heutigen schnelllebigen Zeit“"),
    (re.compile(r"\bjederzeit\s+(?:gerne\s+)?zu(?:r| Ihrer) Verfügung\b", re.I),
     "„jederzeit gerne zur Verfügung“"),
    (re.compile(r"\ban dieser stelle (?:möchte|würde) ich\b", re.I),
     "„an dieser Stelle möchte ich …“"),
    (re.compile(r"\bwie sie (?:sicher|bereits|ja) wissen\b", re.I),
     "„wie Sie sicher wissen“"),
    (re.compile(r"\bim voraus (?:schon )?(?:vielen|herzlichen) dank\b", re.I),
     "„im Voraus vielen Dank“"),
    (re.compile(r"\b(?:ich würde mich|wir würden uns) (?:sehr )?freuen\b", re.I),
     "„wir würden uns freuen“"),
]


def pruefe_email_ton(profil: dict, kopf: dict, body: str, bericht: Bericht) -> None:
    """Anrede und Lautstärke — beides nur als Warnung (#105).

    **Es wird nie etwas geändert.** Wie jemand seine Leser anspricht, entscheidet
    er selbst; das Werkzeug sagt nur, wenn Profil und Text auseinandergehen.

    Die Prüfung ist bewusst schmal gehalten. Eine Warnung, die bei gültigem Text
    anschlägt, kostet Vertrauen in alle anderen — das war die Lehre aus der
    Telefonprüfung (#133). Deshalb kein `Ihr` am Satzanfang und keine Kürzel
    unter vier Buchstaben.
    """
    abschnitt = profil.get("email") or {}
    anrede = str(abschnitt.get("anrede") or "").strip().lower()
    text = "\n".join([str(kopf.get("anrede") or ""), body])

    if anrede == "du":
        treffer = sorted({m.group(0) for m in SIEZEN.finditer(text)})
        if treffer:
            bericht.warnung(
                1, "email.anrede_ton",
                "das Profil sagt `anrede: du`, im Text steht "
                + ", ".join(f"„{w}“" for w in treffer[:3]),
                "entweder das Profil oder den Text angleichen — geändert wird hier nichts")
    elif anrede == "sie":
        treffer = sorted({m.group(0).lower() for m in DUZEN.finditer(text)})
        if treffer:
            bericht.warnung(
                1, "email.anrede_ton",
                "das Profil sagt `anrede: sie`, im Text steht "
                + ", ".join(f"„{w}“" for w in treffer[:3]),
                "entweder das Profil oder den Text angleichen — geändert wird hier nichts")

    # Floskeln (#106). Warnung, nie Fehler: Ob ein Satz leer ist, ist eine
    # Aussage ueber den Stil und nicht ueber die Technik — nach ADR 0035 die
    # Ebene Praxis. Geaendert wird nichts; wie jemand schreibt, entscheidet er.
    leer = []
    for muster, name in FLOSKELN:
        if muster.search(body):
            leer.append(name)
    if leer:
        bericht.warnung(
            1, "email.floskel",
            "sagt nichts: " + ", ".join(leer[:3]),
            "die Zeile liesse sich streichen, ohne dass die Nachricht etwas "
            "verliert — dann sollte sie es auch")

    geschrien = sorted({w for w in VERSALIEN.findall(body)
                        if len(w.replace("-", "")) >= VERSALIEN_AB
                        and w.replace("-", "").replace(".", "") not in VERSALIEN_ERLAUBT})
    if geschrien:
        bericht.warnung(
            1, "email.versalien",
            "in Großbuchstaben geschrieben: " + ", ".join(f"„{w}“" for w in geschrien[:3]),
            "das liest sich wie Schreien — für Betonung reicht **fett**")

    _pruefe_eigenen_stil(abschnitt.get("stil"), body, bericht)


def _ohne_auszuege(body: str) -> str:
    """Der Text ohne wortgetreue Auszüge — für die Stilprüfungen aus dem Profil.

    Ein Auszug ist fremder Wortlaut: eine zitierte Protokollzeile, eine
    Fehlermeldung, die Antwort eines Kunden. Dass dort „wir“ oder „zeitnah“
    steht, sagt über den Stil des Absenders nichts — es wäre eine Warnung bei
    gültigem Text, und die kostet Vertrauen in alle anderen (#133).

    Die feste Floskelliste (`FLOSKELN`) bleibt davon unberührt: Was sie heute
    tut, halten Tests fest, und eine Änderung daran ist ein eigener Vorgang.
    """
    zeilen = []
    zaun = ""
    for zeile in body.splitlines():
        zaun_zeile = AUSZUG_ZAUN.match(zeile)
        if zaun_zeile is not None:
            marke = zaun_zeile.group(1)
            if not zaun:
                zaun = marke
            elif marke[0] == zaun[0] and len(marke) >= len(zaun):
                zaun = ""
            continue
        if zaun:
            continue
        zeilen.append(AUSZUG_INLINE.sub(" ", zeile))
    return "\n".join(zeilen)


def _pruefe_eigenen_stil(stil, body: str, bericht: Bericht) -> None:
    """`email.stil.person:` und `email.stil.floskeln:` am Text (ADR 0053).

    Beides Warnung, nie Fehler, und es wird nichts geändert: Wie jemand
    schreibt, entscheidet er selbst — dieselbe Zusage wie bei `email.floskel`
    und `email.anrede_ton`.

    `hinweise:` kommt hier nicht vor. Das Werkzeug versteht keinen Satz; eine
    Prüfung, die „Fristen immer als Datum“ einzuhalten behauptete, wäre eine
    Zusage ohne Deckung. Wer die Hinweise liest, steht in `SKILL.md` Schritt 4.
    """
    if not isinstance(stil, dict):
        return
    text = _ohne_auszuege(body)

    person = str(stil.get("person") or "").strip().lower()
    muster = STIL_PERSONENMUSTER.get(person)
    if muster is not None:
        treffer = sorted({m.group(0).lower() for m in muster.finditer(text)})
        if treffer:
            bericht.warnung(
                1, "email.stil_person",
                f"das Profil sagt `stil.person: {person}`, im Text steht "
                + ", ".join(f"„{w}“" for w in treffer),
                "entweder das Profil oder den Text angleichen — geändert wird hier nichts")

    eigene = stil.get("floskeln")
    if isinstance(eigene, (list, tuple)):
        getroffen = []
        for wendung in eigene:
            if not isinstance(wendung, str) or not wendung.strip():
                continue
            # Als Wort gesucht, nicht als Ausdruck: Ein Regex aus dem Profil
            # wäre eine Fläche, die niemand prüft, und eine Zeichenkette mit
            # `(` brächte den Lauf zum Absturz statt zu einer Meldung.
            if re.search(rf"\b{re.escape(wendung.strip())}\b", text, re.I):
                getroffen.append(wendung.strip())
        if getroffen:
            bericht.warnung(
                1, "email.stil_floskel",
                "aus der eigenen Liste im Profil: "
                + ", ".join(f"„{w}“" for w in getroffen[:3]),
                "streichen oder durch die Sache ersetzen, die gemeint ist — "
                "die Liste steht in `email.stil.floskeln:` des Profils")


def pruefe_briefkopf(profil: dict, bericht: Bericht) -> None:
    """Der Abschnitt `briefkopf:` eines Profils.

    Bisher prüfte hier gar nichts — und `logo_hoehe_mm` ohne `logo` wirkt nie,
    ohne dass es jemand erfährt. Die Höhenangabe ist ein starkes Zeichen dafür,
    dass ein Logo gewollt war; dass keines gesetzt ist, ist wahrscheinlich ein
    Versehen (#244).

    Warnung, kein Fehler: Es kann Absicht sein, die Höhe für ein später
    ergänztes Logo schon einzutragen.

    Der erste Treffer war `example.yaml` selbst — dort stand die Höhe aktiv
    neben einem auskommentierten `logo:`. Beide sind jetzt auskommentiert; ein
    mitgeliefertes Profil, das bei jedem Lint warnt, wäre Lärm.
    """
    abschnitt = profil.get("briefkopf")
    if not isinstance(abschnitt, dict):
        return
    if abschnitt.get("logo_hoehe_mm") is not None and not abschnitt.get("logo"):
        bericht.warnung(
            1, "briefkopf.logo_hoehe_mm",
            "gesetzt, aber `briefkopf.logo:` fehlt — die Höhe wirkt nicht",
            "entweder ein `logo:` ergänzen oder die Höhenangabe entfernen")


def pruefe_email_profil(profil: dict, bericht: Bericht,
                       profil_pfad=None) -> None:
    """Der Abschnitt `email:` eines Profils.

    Die Pflichtangaben je Rechtsform bleiben Hinweistext mit Quelle (ADR 0005).
    Gemeldet wird nur, dass das Feld leer ist — welche Angaben eine GmbH
    braucht, ist eine Rechtsfrage, und falzmarke beantwortet keine.
    """
    abschnitt = profil.get("email")
    if not isinstance(abschnitt, dict):
        bericht.fehler(
            1, "email.profil", "das Profil hat keinen Abschnitt `email:`",
            "`email:` mit mindestens `absender:` ergänzen — siehe references/frontmatter.md")
        return

    _melde_unbekannte(abschnitt.keys(), PROFIL_EMAIL_FELDER, "email.profil", "", bericht)

    if not abschnitt.get("absender"):
        bericht.fehler(
            1, "email.absender", "`email.absender:` fehlt im Profil",
            "die Absenderadresse steht im Profil, nicht im einzelnen Schreiben")
    else:
        pruefe_adressfeld(abschnitt["absender"], "email.absender", "", bericht,
                          ort="profil")

    anrede = abschnitt.get("anrede")
    if anrede is not None and str(anrede).strip().lower() not in ANREDEN:
        bericht.fehler(
            1, "email.anrede", f"`email.anrede: {anrede}` gibt es nicht",
            "bekannt sind " + " und ".join(f"`{a}`" for a in ANREDEN))

    pruefe_email_ablage(abschnitt, bericht)

    pruefe_email_stil(abschnitt, bericht)

    pruefe_email_logo(profil, profil_pfad, bericht)

    if not abschnitt.get("pflichtangaben"):
        bericht.warnung(
            1, "email.pflichtangaben", "`email.pflichtangaben:` ist leer",
            "je nach Rechtsform verlangt § 37a HGB bzw. § 35a GmbHG Angaben in "
            "jeder Geschäftsmail — falzmarke prüft das nicht, es erinnert nur")


def pruefe_email_ablage(abschnitt: dict, bericht: Bericht) -> None:
    """Die Form von `email.ablage:` — der Ablageordner für `aufraeumen` (#431).

    Geprüft wird nur, dass der Name lesbar ist. Ob der Ordner existiert und ob
    er ein erlaubtes Ziel ist, weiß allein der Server: Welcher Ordner mit
    `\\Sent` gekennzeichnet ist, steht nicht im Profil. Diese Prüfung ist
    deshalb bewusst schwächer als die Sperre in `falzmarke.ablage`.

    Fehler und nicht Warnung: Das ist der Datenvertrag, und `ablage: ""` soll
    melden, nicht stillschweigend „verschiebe nichts“ bedeuten — derselbe
    Grund wie bei `email.anrede` und `email.stil.person`.
    """
    ablage = abschnitt.get("ablage")
    if ablage is None:
        return
    if not isinstance(ablage, str) or not ablage.strip():
        bericht.fehler(
            1, "email.ablage", "`email.ablage:` ist kein Ordnername",
            "den Ordner angeben, in den beantwortete Eingangspost wandert, "
            "etwa `ablage: Archiv` — siehe references/frontmatter.md")
        return
    if ablage != ablage.strip():
        bericht.fehler(
            1, "email.ablage", f"`email.ablage: {ablage!r}` hat Leerraum am Rand",
            "IMAP vergleicht den Namen zeichengenau — den Leerraum entfernen")


def pruefe_email_stil(abschnitt: dict, bericht: Bericht) -> None:
    """Die Form des Abschnitts `email.stil:` (ADR 0053).

    Geprüft wird, dass die Angaben lesbar sind — nicht, ob sie befolgt werden.
    `hinweise:` ist Prosa für das Modell, das formuliert; dazu sagt diese
    Prüfung nichts außer: Es ist eine Liste von Sätzen, und sie ist nicht
    endlos.

    Fehler und nicht Warnung, in jedem Fall hier: Das ist der Datenvertrag,
    und ein Tippfehler darf nicht stillschweigend nichts bewirken. `person:
    isch` soll melden, nicht die Prüfung abschalten — derselbe Grund wie bei
    `email.anrede` und `dialekt`.
    """
    stil = abschnitt.get("stil")
    if stil is None:
        return
    if not isinstance(stil, dict):
        bericht.fehler(
            1, "email.stil", "`email.stil:` ist kein Abschnitt",
            "als Unterabschnitt mit `person:`, `floskeln:` oder `hinweise:` "
            "schreiben — siehe references/frontmatter.md")
        return

    _melde_unbekannte(stil.keys(), PROFIL_STIL_FELDER, "email.stil", "", bericht)

    person = stil.get("person")
    if person is not None and str(person).strip().lower() not in STIL_PERSONEN:
        bericht.fehler(
            1, "email.stil", f"`email.stil.person: {person}` gibt es nicht",
            "bekannt sind " + " und ".join(f"`{w}`" for w in STIL_PERSONEN))

    for feld, hoechstens, zeichen in (("floskeln", STIL_FLOSKELN_MAX, STIL_FLOSKEL_ZEICHEN),
                                      ("hinweise", STIL_HINWEISE_MAX, STIL_HINWEIS_ZEICHEN)):
        werte = stil.get(feld)
        if werte is None:
            continue
        if isinstance(werte, str) or not isinstance(werte, (list, tuple)):
            bericht.fehler(
                1, "email.stil", f"`email.stil.{feld}:` ist keine Liste",
                "je Eintrag eine Zeile mit `- ` davor")
            continue
        if len(werte) > hoechstens:
            bericht.fehler(
                1, "email.stil",
                f"`email.stil.{feld}:` hat {len(werte)} Einträge, höchstens {hoechstens}",
                "kürzen — eine Liste, die niemand mehr liest, wirkt auch nicht")
        for eintrag in werte:
            if not isinstance(eintrag, str) or not eintrag.strip():
                bericht.fehler(
                    1, "email.stil",
                    f"`email.stil.{feld}:` enthält einen Eintrag, der kein Text ist",
                    "je Eintrag eine Zeichenkette")
                continue
            if len(eintrag) > zeichen:
                bericht.fehler(
                    1, "email.stil",
                    f"`email.stil.{feld}:` hat einen Eintrag mit {len(eintrag)} Zeichen, "
                    f"höchstens {zeichen}",
                    "kürzen — bei `floskeln` ist eine Wendung gemeint, kein Satz")


def pruefe_rechnung_profil(profil: dict, bericht: Bericht) -> None:
    """Der Abschnitt `rechnung:` eines Profils (#116).

    Was § 14 Absatz 4 Nummer 1 und 2 UStG vom Aussteller verlangt, steht im
    Profil und nicht im einzelnen Schreiben — wie die übrigen Absenderangaben.
    Bis zu diesem Vorgang behauptete der Kommentar zu `RECHNUNG_PFLICHTFELDER`,
    das werde „dort geprüft“; eine solche Prüfung gab es nicht. Dies ist sie.

    Geprüft wird, dass die Angaben DA sind, nicht ob sie gelten. Eine USt-IdNr.
    gegen das Bundeszentralamt abzugleichen hieße Netz (ADR 0005).
    """
    from falzmarke import emit_xml as _emit_xml

    absender = profil.get("absender")
    if not isinstance(absender, dict):
        absender = {}
    fehlend = [f for f in ("name", "strasse", "plz", "ort") if not absender.get(f)]
    if fehlend:
        bericht.fehler(
            1, "rechnung.aussteller",
            "`absender:` im Profil fehlt " + ", ".join(f"`{f}:`" for f in fehlend),
            "§ 14 Absatz 4 Nummer 1 UStG verlangt den vollständigen Namen und die "
            "vollständige Anschrift des Ausstellers")

    abschnitt = profil.get("rechnung")
    if not isinstance(abschnitt, dict):
        bericht.fehler(
            1, "rechnung.aussteller", "das Profil hat keinen Abschnitt `rechnung:`",
            "`rechnung:` mit `land:` und `ust_idnr:` oder `steuernummer:` ergänzen — "
            "siehe references/frontmatter.md")
        return

    _melde_unbekannte(abschnitt.keys(), PROFIL_RECHNUNG_FELDER,
                      "rechnung.aussteller", "", bericht)

    if not abschnitt.get("land"):
        bericht.fehler(
            1, "rechnung.aussteller", "`rechnung.land:` fehlt im Profil",
            "der Ländercode nach ISO 3166-1 alpha-2, etwa `DE` — ein Brief braucht ihn "
            "nicht, die eingebettete XML schon, und geraten wird er nicht")
    elif not _emit_xml.laendercode_gueltig(abschnitt["land"]):
        bericht.fehler(
            1, "rechnung.land",
            f"`rechnung.land: {abschnitt['land']}` ist kein ISO-3166-1-Alpha-2-Code",
            "zwei Großbuchstaben aus der amtlichen Liste, etwa `DE` — die eingebettete "
            "XML übernimmt den Wert unverändert als `CountryID`")

    bank = abschnitt.get("bank")
    if bank is not None:
        if not isinstance(bank, dict):
            bericht.fehler(1, "rechnung.aussteller", "`rechnung.bank:` ist kein Abschnitt",
                           "`bank:` mit `iban:` und optional `bic:`")
        else:
            _melde_unbekannte(bank.keys(), PROFIL_BANK_FELDER, "rechnung.aussteller", "", bericht)
            _pruefe_iban(profil, bank, bericht)

    if abschnitt.get("adresse") is not None:
        grund = adresse_grund("rechnung.adresse", str(abschnitt["adresse"]))
        if grund:
            bericht.fehler(1, "rechnung.adresse", grund,
                           "die elektronische Adresse des Ausstellers ist eine E-Mail-Adresse")

    if "kleinunternehmer" in abschnitt and not isinstance(abschnitt["kleinunternehmer"], bool):
        bericht.fehler(
            1, "rechnung.kleinunternehmer",
            f"`rechnung.kleinunternehmer: {abschnitt['kleinunternehmer']}` ist weder `true` "
            "noch `false`",
            "der Status stellt die Steuerkategorie der Rechnung um und wird nicht aus "
            "Text geraten — `true` oder `false` ohne Anführungszeichen")

    if not (abschnitt.get("ust_idnr") or abschnitt.get("steuernummer")):
        bericht.fehler(
            1, "rechnung.steuernummer",
            "weder `rechnung.ust_idnr:` noch `rechnung.steuernummer:` steht im Profil",
            "§ 14 Absatz 4 Nummer 2 UStG verlangt eine von beiden; welche, entscheidet "
            "der Aussteller")


def _pruefe_iban(profil: dict, bank: dict, bericht: Bericht) -> None:
    """Form und Prüfziffer — und ob die Fußzeile dieselbe IBAN nennt (#117)."""
    from falzmarke import emit_xml as _emit_xml

    if not bank.get("iban"):
        bericht.fehler(1, "rechnung.aussteller", "`rechnung.bank:` ohne `iban:`",
                       "die IBAN ergänzen oder den Abschnitt `bank:` weglassen")
        return
    if not _emit_xml.iban_gueltig(bank["iban"]):
        bericht.fehler(
            1, "rechnung.iban", f"`rechnung.bank.iban: {bank['iban']}` ist keine gültige IBAN",
            "Ländercode, zwei Prüfziffern, Kontokennung — die Prüfziffer nach ISO 13616 "
            "stimmt nicht. Geprüft wird die Form, nicht ob das Konto existiert")
        return
    fusszeile = " ".join(
        str(zeile) for spalte in (profil.get("fusszeile") or [])
        for zeile in (spalte if isinstance(spalte, list) else [spalte]))
    if _emit_xml.iban_normal(bank["iban"]) not in _emit_xml.iban_normal(fusszeile):
        bericht.warnung(
            1, "rechnung.iban_fusszeile",
            "die IBAN aus `rechnung.bank` steht nicht in der Fußzeile",
            "Die Fußzeile ist die Fassung für Menschen, das Feld die für die XML. Nennen "
            "sie verschiedene Konten, überweist der Empfänger je nach Leseweg woandershin")


def pruefe_eingebettet(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """`eingebettet:` — Dateien, die IM PDF stecken, nicht dahinter.

    Der Unterschied zu `anlagen_dateien:` ist der ganze Punkt: Jene haengt
    Seiten hinten an, das PDF wird laenger und ein Mensch blaettert hin. Diese
    hier legt eine Datei **in** das PDF; sichtbar wird nichts, lesbar ist sie
    fuer ein Programm. Das ist der Weg, auf dem spaeter eine Rechnung im
    XML-Format mitreist (Issue #114, Grundlage fuer #111).

    Wer etwas einbettet, bekommt PDF/A-**3b** statt 2b. Das ist keine
    Bequemlichkeit, sondern die Stufe, die Einbettung ueberhaupt zulaesst:
    PDF/A-2 kennt keine beliebigen Dateien im Dokument. Umgestellt wird nur auf
    Verlangen — wer nichts einbettet, bekommt weiter 2b (ADR 0033).
    """
    eintraege = kopf.get("eingebettet")
    if eintraege is None:
        return
    zeile = _feldzeile(kopf_roh, "eingebettet")
    if not isinstance(eintraege, list) or not eintraege:
        bericht.fehler(
            zeile, "eingebettet", "`eingebettet:` braucht eine Liste von Einträgen",
            "je Eintrag `datei:`, `typ:` und `beschreibung:` — siehe references/frontmatter.md")
        return

    for nummer, eintrag in enumerate(eintraege, start=1):
        wo = f"Eintrag {nummer} unter `eingebettet:`"
        if not isinstance(eintrag, dict):
            bericht.fehler(zeile, "eingebettet", f"{wo} ist kein Abschnitt",
                           "erwartet werden `datei:`, `typ:` und `beschreibung:`")
            continue
        _melde_unbekannte(eintrag.keys(), EINBETTUNG_FELDER, "eingebettet", kopf_roh, bericht)
        for feld in EINBETTUNG_PFLICHT:
            if not eintrag.get(feld):
                bericht.fehler(
                    zeile, "eingebettet", f"{wo}: `{feld}:` fehlt",
                    "PDF/A-3b verlangt Dateiname, Medientyp und eine Beschreibung — "
                    "ohne sie lehnt schon der Satz ab")
        beziehung = eintrag.get("beziehung")
        if beziehung is not None and str(beziehung).lower() not in EINBETTUNG_BEZIEHUNGEN:
            bericht.fehler(
                zeile, "eingebettet", f"{wo}: `beziehung: {beziehung}` gibt es nicht",
                "PDF/A-3 kennt " + ", ".join(f"`{b}`" for b in EINBETTUNG_BEZIEHUNGEN))


def pruefe_email_logo(profil: dict, profil_pfad, bericht: Bericht) -> None:
    """Ein Logo in der Signatur muss auf hellem UND dunklem Grund tragen.

    Die Signatur schaltet ihre Farben um, sobald das Schema dunkel ist — Text,
    gedaempfter Text und Trennlinie. **Das Logo kann das nicht.** Es ist ein
    Rasterbild, und ein Rasterbild hat keine Farbe, die eine Medienabfrage
    aendern koennte; SVG waere umschaltbar, wird von Outlook aber nicht
    dargestellt (`eml.LOGO_FORMATE`).

    Der Ausweg ueber zwei Bilder und eine `display`-Regel steht nicht offen: Der
    `<style>`-Block einer erzeugten Nachricht ist nach ADR 0034 auf Farbangaben
    beschraenkt, und eine Ausnahme, die auch Sichtbarkeit steuert, ist keine
    enge Ausnahme mehr. Es bleibt die Wahl des Absenders — und die wird hier
    gemessen statt vorausgesetzt (Issue #154).

    Warnung, nicht Fehler: Ob ein Logo traegt, ist eine Aussage ueber die
    Wahrnehmung auf einem Grund, den kein Mailprogramm im Datenmodell nennt.
    Nach ADR 0035 gehoert das auf die Ebene Praxis.

    Seit #243 kennt `email.logo` drei Formen. Datei und Data-URI werden beide
    gemessen — die eine aus der Datei, die andere aus ihren Bytes. Bei einer
    Adresse geht es nicht, ohne sie abzurufen; dann sagt die Pruefung genau
    das, statt stillzuschweigen. Die vorige Fassung kehrte bei allem, was keine
    Datei war, wortlos zurueck.
    """
    if profil_pfad is None:
        return
    from falzmarke import eml

    try:
        quelle = eml.logo_quelle(profil, profil_pfad)
    except ValueError:
        # Das Format meldet `eml.baue` beim Setzen mit eigener Meldung. Hier
        # nochmal zu melden hiesse, denselben Fehler zweimal zu erzaehlen.
        return
    if quelle is None:
        return
    if quelle.art == "url":
        # NICHT GEPRUEFT ist kein Gruen.
        #
        # Ein Logo hinter einer Adresse laesst sich hier nicht messen: Dafuer
        # muesste das Werkzeug sie abrufen, und das tut es nicht (ADR 0034).
        # Stillschweigend durchzuwinken waere die schlechteste der drei
        # Moeglichkeiten — dann sieht die Pruefung gruen aus und hat nichts
        # angesehen. Sie sagt stattdessen, dass sie nichts sagen kann.
        bericht.warnung(
            1, "email.logo_kontrast",
            "das Logo liegt unter einer Adresse und wurde deshalb NICHT gemessen",
            "ein Logo in der Mail schaltet seine Farben nicht um — es muss auf hellem "
            "wie auf dunklem Grund lesbar sein. Wer das geprueft haben will, legt die "
            "Datei neben das Profil")
        return
    if quelle.art == "daten":
        # Die Data-URI traegt ihre Bytes mit sich; gemessen wird dieselbe
        # Flaeche wie bei einer Datei. `farbe.tragender_anteil` nimmt beides,
        # seit es diesen Fall gibt — der Umweg ueber eine temporaere Datei
        # haette zwei Fallen gehabt: Ihr Name landete in der Meldung, und zwei
        # gleichzeitige Laeufe schrieben einander die Datei um.
        import base64

        try:
            bild = base64.b64decode(quelle.quelle.split(";base64,", 1)[1], validate=False)
        except (IndexError, ValueError) as fehler:
            bericht.warnung(
                1, "email.logo_kontrast", f"die Data-URI liess sich nicht lesen: {fehler}",
                "`email.logo` als Data-URI muss base64-kodiert sein")
            return
        name = "das Logo aus `email.logo` (Data-URI)"
    else:
        bild = quelle.pfad
        if bild is None or not bild.is_file():
            return
        name = f"`{bild.name}`"

    from falzmarke import farbe

    try:
        ohne = farbe.logo_grund_ohne_halt(bild)
    except Exception as fehler:                      # noqa: BLE001
        # Ein unlesbares Bild ist NICHT stillschweigend in Ordnung: Es faellt
        # sonst erst beim Empfaenger auf, und dort als fehlendes Logo.
        bericht.warnung(
            1, "email.logo_kontrast", f"{name} liess sich nicht messen: {fehler}",
            "das Bild muss ein lesbares Rasterbild sein — sonst kommt es beim "
            "Empfaenger gar nicht an")
        return
    if not ohne:
        return

    bericht.warnung(
        1, "email.logo_kontrast",
        f"{name} traegt auf {' und '.join(ohne)} Grund nicht "
        f"(unter {int(farbe.ANTEIL_MINDEST * 100)} % der sichtbaren Flaeche "
        f"erreichen {farbe.SCHWELLE:.0f}:1 nach WCAG 1.4.11)",
        "ein Logo in der Mail schaltet seine Farben nicht um — es muss auf "
        "beiden Gruenden lesbar sein, oder `email.logo` bleibt aus")


#: Ab wie vielen Spalten eine Tabelle in einer Mail gemeldet wird (#104).
#: Keine Messung, sondern eine Setzung — siehe `regeln/email.yaml`.
EMAIL_TABELLE_SPALTEN = 5

#: Die Trennzeile einer Markdown-Tabelle: nur Striche, Doppelpunkte, Balken.
#: An ihr wird gezählt und nicht an der Kopfzeile — sie hat je Spalte genau
#: einen Eintrag, auch wenn eine Zelle leer ist.
TABELLENTRENNER = re.compile(r"^\s*\|?[\s:|-]*-[\s:|-]*\|[\s:|-]*$")


def pruefe_email_tabellen(body: str, versatz: int, bericht: Bericht) -> None:
    """Wie breit eine Tabelle im Mailfenster wird (Issue #104).

    Gezählt wird an der Trennzeile: `| --- | --- |` trägt je Spalte einen
    Eintrag, auch wenn in der Kopfzeile eine Zelle leer bleibt. Gemeldet wird
    die Kopfzeile darüber — dort steht, was der Verfasser ändern muss.
    """
    for nummer, zeile in enumerate(body.splitlines(), start=1 + versatz):
        if not TABELLENTRENNER.match(zeile):
            continue
        spalten = len([t for t in zeile.strip().strip("|").split("|")])
        if spalten < EMAIL_TABELLE_SPALTEN:
            continue
        bericht.fehler(
            max(1, nummer - 1), "email.tabelle_spalten",
            f"die Tabelle hat {spalten} Spalten — in einem Mailfenster bricht sie um, "
            "bis eine Zeile nicht mehr zusammengehört",
            "Spalten zusammenfassen oder die Tabelle als PDF-Anlage beilegen — "
            "dort steht sie auf fester Breite",
        )


def pruefe_anhanggroesse(kopf: dict, basis, kopf_roh: str, bericht: Bericht) -> None:
    """Wie groß die Nachricht mit ihren Anhängen wird — in Stufen (Issue #183).

    Bis dahin gab es dazu eine einzelne Grenze von 10 MB in `verify --email`,
    ohne einen Satz, woher sie kommt. Sie war nicht falsch — es ist der
    Standardwert einer lokalen Exchange-Server-Organisation —, aber darüber war
    sofort Schluss, obwohl dieselbe Nachricht bei den meisten Empfängern
    durchgeht. Genau das kritisiert #100 unter „Grenzen sind Wände statt
    Stufen“.

    Gemeldet wird die höchste überschrittene Stufe, nicht jede: Wer 40 MB
    anhängt, braucht nicht dreimal dasselbe zu lesen.

    **Warnung, nie Fehler.** Welche Grenze gilt, hängt am Postfach des
    Empfängers, und das kennt der Absender nicht. Die Ebene `praxis` deckelt
    das in `regeln/email.yaml`, nicht die Wahl an dieser Stelle.
    """
    from pathlib import Path as _Pfad

    dateien = [_Pfad(basis) / str(n) for n in _adressen(kopf.get("anlagen_dateien"))]
    vorhanden = [d for d in dateien if d.is_file()]
    if not vorhanden:
        # Eine fehlende Datei meldet der Erzeuger mit Dateinamen; hier wäre es
        # dieselbe Meldung ein zweites Mal.
        return

    roh = sum(d.stat().st_size for d in vorhanden)
    nachricht = int(roh * KODIERUNGSAUFSCHLAG)

    getroffen = [(grenze, grund) for grenze, grund in EMAIL_ANHANG_STUFEN
                 if nachricht > grenze]
    if not getroffen:
        return
    grenze, grund = getroffen[-1]
    # `fehler()` und nicht `warnung()`, obwohl eine Warnung herauskommt: Nur
    # dieser Weg läuft durch `regeln.deckel_von_lint`, und dort deckelt die
    # Ebene `praxis` die Meldung auf eine Warnung und hängt den Hinweis an, der
    # sagt warum (ADR 0035). Direkt gewarnt, wäre die Ebene in der Regeldatei
    # bloß Zierde — gemessen am 29.08.2026: Die Regel auf `technik` und
    # `fehler` umzustellen ließ jeden Test grün.
    bericht.fehler(
        _feldzeile(kopf_roh, "anlagen_dateien"), "email.anlage_groesse",
        f"die Nachricht wird rund {nachricht / 1_048_576:.1f} MB groß "
        f"({roh / 1_048_576:.1f} MB Dateien plus Kodierung) — mehr als "
        f"{grenze // 1_048_576} MB, {grund}",
        "die Anlage kleiner rechnen, aufteilen oder einen Link auf eine "
        "Ablage schicken",
    )


def pruefe_email_anlagen(kopf: dict, body: str, kopf_roh: str, bericht: Bericht) -> None:
    """Jede Anlage soll im Text vorkommen — als Hinweis, nicht als Eingriff.

    Ein Werkzeug, das ungefragt Sätze in einen Brieftext schreibt, schreibt
    irgendwann den falschen. Gemeldet wird deshalb nur, dass der Dateiname
    nirgends auftaucht; was daraus folgt, entscheidet der Absender.

    Gesucht wird nach dem Namen **ohne** Endung: Im Fließtext steht „das
    Angebot 2026-0815“, nicht „angebot-2026-0815.pdf“.
    """
    from pathlib import Path as _Pfad

    unten = body.casefold()
    for eintrag in _adressen(kopf.get("anlagen_dateien")):
        stamm = _Pfad(str(eintrag)).stem
        kerne = [stamm.casefold()] + [t for t in re.split(r"[-_.]", stamm.casefold()) if len(t) > 3]
        if not any(k in unten for k in kerne):
            bericht.warnung(
                _feldzeile(kopf_roh, "anlagen_dateien"), "email.anlage",
                f"„{eintrag}“ wird im Text nicht genannt",
                "Anlagen im Text erwähnen — falzmarke fügt dafür keinen Satz ein")


def _als_zahl(wert) -> float | None:
    """Eine Zahl aus YAML — oder None, wenn es keine ist.

    `bool` ist in Python eine Unterklasse von `int`; `menge: ja` ergäbe sonst 1.
    Ein Text wie „1.240,00“ wird NICHT gelesen: Die Schreibweise mit Tausenderpunkt
    ist die des gesetzten Briefes, nicht die des Datenvertrags. Wer sie in die
    Quelle schreibt, bekommt eine Meldung statt einer stillen Deutung.
    """
    if isinstance(wert, bool) or not isinstance(wert, (int, float)):
        return None
    return float(wert)


def _nachkommastellen(wert) -> int | None:
    """Wie viele Nachkommastellen der Wert in der Quelle trägt — `None`, wenn keine Zahl.

    Über die Zeichenfolge, nicht über `float`: `1240.005` und `1240.01` sind als
    Fließkommazahl beide „irgendwas“, als Text sieht man, was dastand.
    """
    from decimal import Decimal, InvalidOperation

    if isinstance(wert, bool):
        return None
    try:
        exponent = Decimal(str(wert).strip()).as_tuple().exponent
    except (InvalidOperation, ValueError):
        return None
    return max(0, -exponent) if isinstance(exponent, int) else None


def _pruefe_summenzahl(wert, feld: str, stellen: int, ort: int, bericht: Bericht) -> None:
    """Ein Feld unter `summen:` ist eine Zahl mit höchstens `stellen` Nachkommastellen.

    Bis zum Review von #116 lief ein Text hier still durch (`_als_zahl` → `None`, und
    die Rechenprobe übersprang ihn) und brach erst im Emitter mit einem Traceback ab.
    """
    if wert is None:
        return
    if _als_zahl(wert) is None:
        bericht.fehler(ort, "rechnung.betrag_stellen", f"`{feld}: {wert}` ist keine Zahl",
                       "ohne Tausenderpunkt und mit Punkt als Dezimaltrenner: 1240.00")
        return
    n = _nachkommastellen(wert)
    if n is not None and n > stellen:
        bericht.fehler(ort, "rechnung.betrag_stellen",
                       f"`{feld}: {wert}` hat {n} Nachkommastellen",
                       f"höchstens {stellen} — gerundet wird nicht (ADR 0039)")


def _pruefe_erechnung_kopf(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """`erechnung:`, `leitweg_id:` und `kaeuferreferenz:` im Kopf (#117)."""
    from falzmarke import emit_xml as _emit_xml

    if kopf.get("erechnung") is not None:
        wert = str(kopf["erechnung"]).strip().lower()
        if wert not in _emit_xml.ERECHNUNG_AUSPRAEGUNGEN:
            bericht.fehler(
                _feldzeile(kopf_roh, "erechnung"), "rechnung.erechnung",
                f"`erechnung: {kopf['erechnung']}` kennt falzmarke nicht",
                "erlaubt sind " + ", ".join(f"`{a}`" for a in _emit_xml.ERECHNUNG_AUSPRAEGUNGEN)
                + " — ohne Angabe gilt `en16931`")
    if kopf.get("leitweg_id") and kopf.get("kaeuferreferenz"):
        bericht.fehler(
            _feldzeile(kopf_roh, "kaeuferreferenz"), "rechnung.referenz",
            "`leitweg_id:` und `kaeuferreferenz:` stehen beide da",
            "beide gehen in dasselbe Feld (BT-10) — an eine Behörde die Leitweg-ID, "
            "sonst die Referenz des Käufers")
    if kopf.get("leitweg_id") is not None and not _emit_xml.leitweg_id_gueltig(kopf["leitweg_id"]):
        bericht.fehler(
            _feldzeile(kopf_roh, "leitweg_id"), "rechnung.leitweg_id",
            f"`leitweg_id: {kopf['leitweg_id']}` ist keine gültige Leitweg-ID",
            "Grobadressierung (2–12 Ziffern), optional `-` und Feinadressierung, dann `-` und "
            "zwei Prüfziffern — die Prüfziffer stimmt nicht oder die Form. Ob die Behörde "
            "die ID kennt, prüft falzmarke nicht")


def pruefe_xrechnung(kopf: dict, profil: dict, bericht: Bericht) -> None:
    """Was eine XRechnung über EN 16931 hinaus verlangt — braucht Kopf UND Profil.

    Dieselbe Liste wie der Emitter (`emit_xml.xrechnung_maengel`), damit `lint`
    und das Erzeugen nie Verschiedenes verlangen. Unter EN 16931 schweigt sie.
    """
    from falzmarke import emit_xml as _emit_xml

    try:
        art = _emit_xml.auspraegung(kopf)
    except _emit_xml.RechnungUnvollstaendig:
        return                       # meldet `rechnung.erechnung`
    if art != _emit_xml.ERECHNUNG_XRECHNUNG:
        return
    for mangel in _emit_xml.xrechnung_maengel(kopf, profil):
        bericht.fehler(1, "rechnung.xrechnung", f"für `erechnung: xrechnung` fehlt {mangel}",
                       "XRechnung verlangt Käuferreferenz, Kontakt, Konto und die "
                       "elektronischen Adressen beider Seiten")


def pruefe_steuerangaben(kopf: dict, profil: dict, kopf_roh: str, bericht: Bericht) -> None:
    """Steuersatz und Steuerzeilen — abhängig davon, ob das Profil `kleinunternehmer:` sagt.

    Braucht Kopf UND Profil, wie `pruefe_xrechnung`. Dieselbe Liste wie der
    Emitter (`emit_xml.kleinunternehmer_maengel`), damit `lint` und das Erzeugen
    nie Verschiedenes verlangen (ADR 0041).
    """
    from falzmarke import emit_xml as _emit_xml

    hinweise = {
        "rechnung.position": "§ 14 Absatz 4 Nummer 8 UStG verlangt den anzuwendenden Steuersatz",
        "rechnung.steuer": "falzmarke setzt keine Rechnung ohne Steuerzeile als Regelsatz-Rechnung",
        "rechnung.kleinunternehmer_hinweis":
            "den eigenen Wortlaut eintragen; ob er genügt, bewertet falzmarke nicht",
        "rechnung.kleinunternehmer_steuer": "`steuersatz:`, `summen.steuer` und `steuer_gesamt` streichen",
        "rechnung.kleinunternehmer_summe": "beide Beträge prüfen — falzmarke setzt keinen ein",
    }
    for regel, meldung in _emit_xml.kleinunternehmer_maengel(kopf, profil):
        feld = "summen" if regel != "rechnung.position" else "positionen"
        zeile = 1 if regel == "rechnung.kleinunternehmer_hinweis" else _feldzeile(kopf_roh, feld)
        bericht.fehler(zeile, regel, meldung, hinweise[regel])


def pruefe_rechnungsfelder(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """Die Felder, die eine Rechnung von einem Brief unterscheiden (#115).

    **Das Werkzeug rechnet nicht** (ADR 0039). Positionsbeträge und Summen stehen
    in der Quelle; geprüft wird nur, ob sie zueinander passen — ohne sie zu
    ersetzen und ohne den Lauf anzuhalten. Ausdrücklich NICHT nachgerechnet wird
    der Steuerbetrag je Satz: Das wäre Satz mal Bemessungsgrundlage, und damit
    stünde die Rundungsregel zur Wahl, die der Absender verantwortet.
    """
    from falzmarke import emit_xml as _emit_xml

    nummer = kopf.get("rechnungsnummer")
    # Nur Leerraum: `""` und ein fehlendes Feld meldet schon der Pflichtfeld-Check
    # im Aufrufer — beides zu melden gab zwei Befunde für einen Fehler (gemessen).
    if nummer and not str(nummer).strip():
        bericht.fehler(
            _feldzeile(kopf_roh, "rechnungsnummer"), "rechnung.nummer",
            "`rechnungsnummer:` ist leer",
            "eine fortlaufende Nummer eintragen — sie identifiziert die Rechnung einmalig")

    datum_felder = [f for f in ("leistungsdatum", "leistungszeitraum") if kopf.get(f) is not None]
    if len(datum_felder) == 2:
        bericht.fehler(
            _feldzeile(kopf_roh, "leistungszeitraum"), "rechnung.leistung",
            "`leistungsdatum:` und `leistungszeitraum:` stehen beide da",
            "eines von beiden — ein Zeitpunkt oder ein Zeitraum")
    if kopf.get("leistungsdatum") is not None:
        pruefe_datum(kopf["leistungsdatum"], _feldzeile(kopf_roh, "leistungsdatum"), bericht)
    zeitraum = kopf.get("leistungszeitraum")
    if zeitraum is not None:
        if not (isinstance(zeitraum, dict) and set(zeitraum) == {"von", "bis"}):
            bericht.fehler(
                _feldzeile(kopf_roh, "leistungszeitraum"), "rechnung.leistung",
                "`leistungszeitraum:` braucht genau `von:` und `bis:`",
                "leistungszeitraum: {von: 2026-09-01, bis: 2026-09-30}")
        else:
            for teil in ("von", "bis"):
                pruefe_datum(zeitraum[teil], _feldzeile(kopf_roh, "leistungszeitraum"), bericht)

    if kopf.get("zahlungsziel") is not None:
        ort = _feldzeile(kopf_roh, "zahlungsziel")
        pruefe_datum(kopf["zahlungsziel"], ort, bericht)

    # `empfaenger_anschrift:` — der Empfänger noch einmal, aber in Feldern (#116).
    # Freiwillig: Wer einen Brief setzt, braucht es nicht. Steht es da, wird es
    # geprüft — sonst bliebe ein Tippfehler stumm, und genau dagegen gibt es
    # `_melde_unbekannte`.
    anschrift = kopf.get("empfaenger_anschrift")
    if anschrift is not None:
        ort_anschrift = _feldzeile(kopf_roh, "empfaenger_anschrift")
        if not isinstance(anschrift, dict):
            bericht.fehler(
                ort_anschrift, "rechnung.empfaenger",
                "`empfaenger_anschrift:` ist kein Abschnitt mit Feldern",
                "erwartet werden `name:`, `strasse:`, `plz:`, `ort:` und `land:`")
        else:
            _melde_unbekannte(anschrift.keys(), EMPFAENGER_ANSCHRIFT_FELDER,
                              "rechnung.empfaenger", kopf_roh, bericht,
                              zeile=ort_anschrift)
            fehlend = [f for f in sorted(EMPFAENGER_ANSCHRIFT_PFLICHT)
                       if not anschrift.get(f)]
            if fehlend:
                bericht.fehler(
                    ort_anschrift, "rechnung.empfaenger",
                    "`empfaenger_anschrift:` fehlt "
                    + ", ".join(f"`{f}:`" for f in fehlend),
                    "die XML braucht die Anschrift des Empfängers in Feldern — aus den "
                    "freien Zeilen von `empfaenger:` lässt sie sich nicht sicher ablesen")

            if anschrift.get("adresse") is not None:
                grund = adresse_grund("empfaenger_anschrift.adresse", str(anschrift["adresse"]))
                if grund:
                    bericht.fehler(ort_anschrift, "rechnung.empfaenger_adresse", grund,
                                   "die elektronische Adresse des Empfängers ist eine "
                                   "E-Mail-Adresse")

            if anschrift.get("land") and not _emit_xml.laendercode_gueltig(anschrift["land"]):
                bericht.fehler(
                    ort_anschrift, "rechnung.land",
                    f"`empfaenger_anschrift.land: {anschrift['land']}` ist kein "
                    "ISO-3166-1-Alpha-2-Code",
                    "zwei Großbuchstaben aus der amtlichen Liste, etwa `DE` — die "
                    "eingebettete XML übernimmt den Wert unverändert als `CountryID`")

    _pruefe_erechnung_kopf(kopf, kopf_roh, bericht)

    positionen = kopf.get("positionen")
    if positionen is None:
        return                      # „Pflichtfeld fehlt“ meldet der Aufrufer
    ort = _feldzeile(kopf_roh, "positionen")
    if not isinstance(positionen, list):
        bericht.fehler(ort, "rechnung.position", "`positionen:` ist keine Liste",
                       "jede Position als eigener Eintrag mit `- bezeichnung: …`")
        return

    summe_positionen = 0.0
    lesbar = True
    positionen_saetze: set[float] = set()
    for nummer_pos, position in enumerate(positionen, start=1):
        if not isinstance(position, dict):
            bericht.fehler(ort, "rechnung.position",
                           f"Position {nummer_pos} ist kein Eintrag mit Feldern",
                           "bezeichnung, menge, steuersatz und betrag als Felder angeben")
            lesbar = False
            continue
        # Abnahme 2 aus #115: Ein Tippfehler in einer Position bleibt nicht stumm.
        _melde_unbekannte(position.keys(), POSITION_FELDER, "rechnung.position",
                          kopf_roh, bericht, zeile=ort)
        for feld in POSITION_PFLICHT:
            if position.get(feld) is None or position.get(feld) == "":
                bericht.fehler(ort, "rechnung.position",
                               f"Position {nummer_pos}: `{feld}:` fehlt",
                               "falzmarke ergänzt nichts — auch keinen Betrag (ADR 0039)")
                lesbar = False
        for feld in ("menge", "einzelpreis", "steuersatz", "betrag"):
            if feld in position and position[feld] is not None \
                    and _als_zahl(position[feld]) is None:
                bericht.fehler(ort, "rechnung.position",
                               f"Position {nummer_pos}: `{feld}: {position[feld]}` ist keine Zahl",
                               "ohne Tausenderpunkt und mit Punkt als Dezimaltrenner: 1240.00")
                lesbar = False
        # Die Stellenzahl kommt aus dem Emitter, nicht aus einer zweiten Konstante:
        # Liefen beide auseinander, meldete `lint` etwas anderes, als die XML verlangt.
        from falzmarke import emit_xml as _emit_xml
        for feld, stellen in (("betrag", _emit_xml.BETRAG_STELLEN),
                              ("steuersatz", _emit_xml.BETRAG_STELLEN),
                              ("einzelpreis", _emit_xml.MENGE_STELLEN),
                              ("menge", _emit_xml.MENGE_STELLEN)):
            if position.get(feld) is None or _als_zahl(position.get(feld)) is None:
                continue                # fehlt oder keine Zahl — oben schon gemeldet
            n = _nachkommastellen(position[feld])
            if n is not None and n > stellen:
                bericht.fehler(ort, "rechnung.betrag_stellen",
                               f"Position {nummer_pos}: `{feld}: {position[feld]}` hat "
                               f"{n} Nachkommastellen",
                               f"höchstens {stellen} — gerundet wird nicht (ADR 0039)")
        satz = _als_zahl(position.get("steuersatz"))
        if satz is not None and not 0 <= satz < 100:
            bericht.fehler(ort, "rechnung.position",
                           f"Position {nummer_pos}: Steuersatz {satz:g} liegt außerhalb 0 bis 99",
                           "in Prozent angeben: 19 für 19 %")
        if satz is not None:
            positionen_saetze.add(round(satz, 2))
        betrag = _als_zahl(position.get("betrag"))
        if betrag is not None:
            summe_positionen += betrag

    summen = kopf.get("summen")
    if summen is None:
        return
    ort = _feldzeile(kopf_roh, "summen")
    if not isinstance(summen, dict):
        bericht.fehler(ort, "rechnung.summen", "`summen:` ist kein Eintrag mit Feldern",
                       "netto, steuer und brutto als Felder angeben")
        return
    _melde_unbekannte(summen.keys(), SUMMEN_FELDER, "rechnung.summen", kopf_roh, bericht,
                      zeile=ort)

    from falzmarke import emit_xml as _emit_xml
    for feld in ("netto", "brutto", "steuer_gesamt"):
        _pruefe_summenzahl(summen.get(feld), f"summen.{feld}", _emit_xml.BETRAG_STELLEN,
                           ort, bericht)

    netto = _als_zahl(summen.get("netto"))
    brutto = _als_zahl(summen.get("brutto"))
    steuern = summen.get("steuer") or []
    steuer_summe = 0.0
    summen_saetze: set[float] = set()
    if isinstance(steuern, list):
        for eintrag in steuern:
            if isinstance(eintrag, dict):
                _melde_unbekannte(eintrag.keys(), STEUER_FELDER, "rechnung.summen",
                                  kopf_roh, bericht, zeile=ort)
                for feld in ("betrag", "basis", "satz"):
                    _pruefe_summenzahl(eintrag.get(feld), f"summen.steuer.{feld}",
                                       _emit_xml.BETRAG_STELLEN, ort, bericht)
                wert = _als_zahl(eintrag.get("betrag"))
                if wert is not None:
                    steuer_summe += wert
                satz_eintrag = _als_zahl(eintrag.get("satz"))
                if satz_eintrag is not None:
                    summen_saetze.add(round(satz_eintrag, 2))

    # Der teure Fall aus #119: Die Positionstabelle im PDF zeigt nie den
    # Steuersatz einer einzelnen Position, nur die Sammelzeilen aus
    # `summen.steuer`. Ein Positions-Satz ohne passende Zeile verlässt die
    # Quelle nur über die eingebettete XML — ein PDF, das nur 19 % zeigt, und
    # eine XML, die zusätzlich 7 % trägt, sehen beide richtig aus.
    fehlende_saetze = sorted(positionen_saetze - summen_saetze)
    if fehlende_saetze:
        bericht.fehler(
            ort, "rechnung.steuersatz",
            "Steuersatz " + ", ".join(f"{s:g} %" for s in fehlende_saetze)
            + " aus den Positionen hat keine passende Zeile in `summen.steuer`",
            "die PDF-Tabelle zeigt nur die Sammelzeilen aus `summen.steuer` — ohne eigene "
            "Zeile verlässt der Satz die Quelle nur über die eingebettete XML")

    # Die Rechenproben. Beide über GEGEBENE Werte — sie bilden nichts, sie
    # vergleichen. Eine Warnung, kein Fehler: ADR 0039 sagt, dass eine Rechnung
    # mit widersprüchlichen Summen durchgeht, und genau das tut sie hier.
    toleranz = SUMMEN_TOLERANZ_CENT / 100 * max(1, len(steuern) if isinstance(steuern, list) else 1)
    if netto is not None and lesbar and abs(summe_positionen - netto) > toleranz:
        bericht.warnung(
            ort, "rechnung.summen",
            f"die Positionen ergeben {summe_positionen:.2f}, `netto:` sagt {netto:.2f}",
            "falzmarke rechnet nicht nach und ersetzt nichts — die Quelle ist maßgeblich")
    if netto is not None and brutto is not None and abs(netto + steuer_summe - brutto) > toleranz:
        bericht.warnung(
            ort, "rechnung.summen",
            f"netto {netto:.2f} plus Steuer {steuer_summe:.2f} ergibt nicht brutto {brutto:.2f}",
            "falzmarke rechnet nicht nach und ersetzt nichts — die Quelle ist maßgeblich")
    steuer_gesamt = _als_zahl(summen.get("steuer_gesamt"))
    if steuer_gesamt is not None and abs(steuer_gesamt - steuer_summe) > toleranz:
        # Warnung wie die übrigen Proben: Die XML übernimmt `steuer_gesamt:` so, wie
        # es dasteht (#116). Die Probe sagt nur, dass es nicht zusammenpasst.
        bericht.warnung(
            ort, "rechnung.summen",
            f"`steuer_gesamt:` sagt {steuer_gesamt:.2f}, die Steuerbeträge ergeben "
            f"{steuer_summe:.2f}",
            "falzmarke rechnet nicht nach und ersetzt nichts — die Quelle ist maßgeblich")


def _ort_datum_felder(text: str) -> tuple[int, int]:
    """Unterstrichketten im Rohtext und Felder, die daraus werden — zwei Zahlen.

    Dieselbe Zählprobe wie im Brieftext (`markdown._pruefe_felder`), hier für
    die eine Zeile, die nicht durch den Parser läuft.
    """
    from falzmarke import markdown as markdown_modul

    return (len(markdown_modul.FELD_ROH.findall(text)),
            len(markdown_modul.FELD.findall(text)))


def pruefe_urkunde_frontmatter(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    """Der Datenvertrag der Urkunde (ADR 0048).

    Nichts hiervon ist eine Aussage der DIN 5008 — die Norm beschreibt den
    Geschäftsbrief. Was hier geprüft wird, ist der eigene Datenvertrag: ob das
    Werkzeug mit der Eingabe das Blatt setzen kann, das es verspricht.
    """
    ausgeschlossen = STATTDESSEN["urkunde"]
    _melde_unbekannte(
        [f for f in kopf.keys() if f not in ausgeschlossen],
        URKUNDE_FRONTMATTER_FELDER, "frontmatter", kopf_roh, bericht)
    _pruefe_ausschluss(kopf, "urkunde", kopf_roh, bericht)
    pruefe_dialekt(kopf, kopf_roh, bericht)

    for feld in URKUNDE_PFLICHTFELDER:
        if not kopf.get(feld):
            bericht.fehler(1, feld, "Pflichtfeld fehlt", f"`{feld}:` im Frontmatter ergänzen")

    titel = kopf.get("titel")
    if titel is not None:
        ort = _feldzeile(kopf_roh, "titel")
        if not isinstance(titel, str):
            bericht.fehler(ort, "urkunde.titel", "`titel:` ist kein Text",
                           "eine Zeile schreiben, bei einem Doppelpunkt darin in Anführungszeichen")
        elif not titel.strip():
            bericht.fehler(ort, "urkunde.titel", "`titel:` ist leer",
                           "der Titel steht über dem Text und in der Kopfzeile jeder Folgeseite")
        elif len(titel.strip()) > TITEL_MAX_ZEICHEN:
            bericht.fehler(ort, "urkunde.titel", f"{len(titel.strip())} Zeichen",
                           f"höchstens {TITEL_MAX_ZEICHEN} — der Titel steht auch in der "
                           "Kopfzeile jeder Folgeseite")

    parteien = kopf.get("parteien")
    if parteien is not None:
        ort = _feldzeile(kopf_roh, "parteien")
        if not isinstance(parteien, list) or not parteien or \
                not all(isinstance(p, dict) for p in parteien):
            bericht.fehler(ort, "urkunde.parteien", "`parteien:` ist keine Liste von Einträgen",
                           "je Partei ein Eintrag mit `name:`, dazu `anschrift:` und `zusatz:`")
        else:
            if len(parteien) > URKUNDE_MAX_PARTEIEN:
                bericht.fehler(
                    ort, "urkunde.parteien", f"{len(parteien)} Parteien",
                    f"gesetzt werden höchstens {URKUNDE_MAX_PARTEIEN}, nebeneinander — "
                    "weitere im Text nennen")
            for partei in parteien:
                _melde_unbekannte(partei.keys(), PARTEI_FELDER, "urkunde.parteien",
                                  kopf_roh, bericht, zeile=ort)
                if not isinstance(partei.get("name"), str) or not partei["name"].strip():
                    bericht.fehler(ort, "urkunde.parteien", "eine Partei ohne `name:`",
                                   "jede Partei braucht einen Namen")
                anschrift = partei.get("anschrift")
                zeilen = [anschrift] if isinstance(anschrift, str) else anschrift
                if anschrift is not None and (
                        not isinstance(zeilen, list)
                        or not all(isinstance(z, str) and z.strip() for z in zeilen)):
                    bericht.fehler(
                        ort, "urkunde.parteien", "`anschrift:` ist keine Zeile und keine Zeilenliste",
                        "wie bei `empfaenger:` schreiben: eine Zeile oder eine Liste von Zeilen")
                elif zeilen and len(zeilen) > PARTEI_MAX_ANSCHRIFTZEILEN:
                    bericht.fehler(
                        ort, "urkunde.parteien", f"{len(zeilen)} Anschriftzeilen",
                        f"höchstens {PARTEI_MAX_ANSCHRIFTZEILEN} je Partei")
                zusatz = partei.get("zusatz")
                if zusatz is not None and not isinstance(zusatz, str):
                    bericht.fehler(ort, "urkunde.parteien", "`zusatz:` ist kein Text",
                                   "er wird wörtlich gesetzt, etwa `(im Folgenden „Mieter“)`")

    unterschriften = kopf.get("unterschriften")
    if unterschriften is not None:
        ort = _feldzeile(kopf_roh, "unterschriften")
        if not isinstance(unterschriften, list) or \
                not all(isinstance(u, dict) for u in unterschriften):
            bericht.fehler(
                ort, "urkunde.unterschriften", "`unterschriften:` ist keine Liste von Einträgen",
                "je Unterschrift ein Eintrag mit `name:`, dazu wahlweise `rolle:`")
        else:
            if len(unterschriften) > URKUNDE_MAX_UNTERSCHRIFTEN:
                bericht.fehler(
                    ort, "urkunde.unterschriften", f"{len(unterschriften)} Unterschriften",
                    f"gesetzt werden höchstens {URKUNDE_MAX_UNTERSCHRIFTEN}, nebeneinander")
            for unterschrift in unterschriften:
                _melde_unbekannte(unterschrift.keys(), UNTERSCHRIFT_FELDER,
                                  "urkunde.unterschriften", kopf_roh, bericht, zeile=ort)
                name = unterschrift.get("name")
                if not isinstance(name, str) or not name.strip():
                    bericht.fehler(ort, "urkunde.unterschriften", "eine Unterschrift ohne `name:`",
                                   "unter jeder Linie steht ein Name")
                rolle = unterschrift.get("rolle")
                if rolle is not None and not isinstance(rolle, str):
                    bericht.fehler(ort, "urkunde.unterschriften", "`rolle:` ist kein Text",
                                   "ein Wort unter dem Namen, etwa `Vermieter`")

    ort_datum = kopf.get("ort_datum")
    if ort_datum is not None:
        ort = _feldzeile(kopf_roh, "ort_datum")
        if not isinstance(ort_datum, str) or not ort_datum.strip():
            bericht.fehler(
                ort, "urkunde.ort_datum", "`ort_datum:` ist kein Text",
                "die Zeile fertig schreiben, etwa `Musterstadt, den 12.10.2026` — ein "
                "Datum allein liest YAML als Datum; fehlt das Feld, steht eine leere Linie")
        else:
            from falzmarke import markdown as markdown_modul

            ketten, felder = _ort_datum_felder(ort_datum)
            # Ein Unterstrich, der zu keinem Feld gehört, stünde als Zeichen im
            # Blatt: `____,__` ergäbe ein Feld, ein Komma und zwei Striche.
            uebrig = "_" in markdown_modul.FELD.sub("", ort_datum)
            zu_lang = [len(t) for t in markdown_modul.FELD.findall(ort_datum)
                       if len(t) > markdown_modul.FELD_MAX]
            if zu_lang:
                bericht.fehler(
                    ort, "urkunde.ort_datum",
                    f"Ausfüllfeld aus {zu_lang[0]} Unterstrichen",
                    f"mehr als {markdown_modul.FELD_MAX} passen nicht in eine Zeile "
                    "(2 mm je Unterstrich, 165 mm Satzbreite)")
            if ketten != felder or uebrig:
                bericht.fehler(
                    ort, "urkunde.ort_datum",
                    f"{ketten} Unterstrichkette(n), aber {felder} Ausfüllfeld(er)"
                    + (" — und Unterstriche, die zu keinem Feld gehören" if uebrig else ""),
                    "ein Feld braucht mindestens drei Unterstriche und muss frei stehen: "
                    "`Musterstadt, den ________`")

    seiten_max = kopf.get("seiten_max")
    if seiten_max is not None and (
            isinstance(seiten_max, bool) or not isinstance(seiten_max, int) or seiten_max < 1):
        bericht.fehler(
            _feldzeile(kopf_roh, "seiten_max"), "urkunde.seiten_max",
            f"`seiten_max: {seiten_max}` ist keine Seitenzahl",
            "eine ganze Zahl ab 1 — so viele Seiten darf das Schriftstück höchstens haben")

    for feld in ("blocksatz", "paraphen"):
        if feld in kopf and not isinstance(kopf[feld], bool):
            bericht.fehler(
                _feldzeile(kopf_roh, feld), f"urkunde.{feld}",
                f"`{feld}: {kopf[feld]}` ist weder `true` noch `false`",
                f"`{feld}: true` schaltet es ein; ohne das Feld ist es aus")
    if kopf.get("paraphen") is True:
        unterschriften_da = (bool(kopf.get("unterschriften")) if "unterschriften" in kopf
                             and kopf["unterschriften"] is not None
                             else bool(kopf.get("parteien")))
        if not unterschriften_da:
            bericht.fehler(
                _feldzeile(kopf_roh, "paraphen"), "urkunde.paraphen",
                "`paraphen: true` ohne Unterschriften",
                "Paraphen sind die Initialen derer, die unterschreiben — ohne "
                "`unterschriften:` oder `parteien:` gibt es niemanden, der sie setzt")

    anlagen = kopf.get("anlagen")
    zeilen = [anlagen] if isinstance(anlagen, str) else anlagen
    if anlagen is not None and (
            not isinstance(zeilen, list) or not all(isinstance(z, str) and z.strip() for z in zeilen)):
        bericht.fehler(
            _feldzeile(kopf_roh, "anlagen"), "urkunde.anlagen",
            "`anlagen:` ist keine Zeile und keine Zeilenliste",
            "je Anlage eine Zeile — gesetzt wird der Vermerk, angehängt wird nichts")


#: Eine Überschrift erster Ebene in ATX-Schreibweise. Die Setext-Form
#: (`Titel` über `====`) fängt `pruefe_urkunde_body` an der Unterstreichung.
UEBERSCHRIFT_1 = re.compile(r"^ {0,3}(?:> ?)*#(?:\s|$)")
SETEXT_1 = re.compile(r"^ {0,3}=+\s*$")
ZAUN = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def pruefe_urkunde_body(body: str, versatz: int, bericht: Bericht) -> None:
    """Im Text einer Urkunde beginnt die Gliederung bei `##`.

    Die erste Ebene ist vergeben: Der Titel aus dem Frontmatter wird als
    Überschrift erster Ebene gesetzt. Eine zweite daneben ergäbe ein Dokument
    mit zwei Titeln — für das Auge kaum zu sehen, für ein Vorleseprogramm ein
    zweites Schriftstück im selben Blatt.
    """
    im_zaun = None
    vorher_text = False
    for nummer, zeile in enumerate(body.splitlines(), start=1 + versatz):
        zaun = ZAUN.match(zeile)
        if zaun:
            zeichen = zaun.group(1)[0]
            im_zaun = None if im_zaun == zeichen else (im_zaun or zeichen)
            vorher_text = False
            continue
        if im_zaun:
            continue
        if UEBERSCHRIFT_1.match(zeile) or (vorher_text and SETEXT_1.match(zeile)):
            bericht.fehler(
                nummer, "urkunde.ueberschrift",
                "Überschrift erster Ebene im Text",
                "die erste Ebene ist der `titel:` — Abschnitte beginnen mit `##`")
        vorher_text = bool(zeile.strip()) and not zeile.lstrip().startswith(("#", "|", ">"))


def pruefe_frontmatter(kopf: dict, kopf_roh: str, bericht: Bericht) -> None:
    typ = str(kopf.get("typ") or "brief")
    if typ not in TYPEN:
        gemeint = typ.strip().lower() in GEMEINT_URKUNDE
        bericht.fehler(
            _feldzeile(kopf_roh, "typ"), "typ", f"`typ: {typ}` ist unbekannt",
            ("gemeint ist `typ: urkunde` — das Schriftstück ohne Anschriftfeld, mit "
             "Titel und Unterschriften" if gemeint
             else "möglich sind: " + ", ".join(TYPEN)))
        typ = "urkunde" if gemeint else "brief"
    if typ == "urkunde":
        pruefe_urkunde_frontmatter(kopf, kopf_roh, bericht)
        return
    if typ == "email":
        pruefe_email_frontmatter(kopf, kopf_roh, bericht)
        # Das Datum der Nachricht setzt falzmarke selbst (#236) — aus der Uhr,
        # nicht aus diesem Feld. Still übergehen wäre die Fehlerart, gegen die
        # dieses Werkzeug antritt.
        if kopf.get("datum") is not None:
            bericht.warnung(
                _feldzeile(kopf_roh, "datum"), "email.datum",
                "`datum:` wird in einer E-Mail nicht übernommen",
                "die Kopfzeile `Date` entsteht beim Setzen der Nachricht; die Zeile kann weg")
        return

    # Eine Rechnung ist ein Schreiben (#115): Sie läuft durch denselben Zweig wie
    # der Brief — Anschrift, Betreff, Datum und Vermerke gelten dort genauso —,
    # nur mit eigener Feld- und Pflichtliste. Ein eigener Zweig müsste jede
    # Briefprüfung wiederholen und vergäße eine.
    rechnung = typ == "rechnung"
    felder = RECHNUNG_FRONTMATTER_FELDER if rechnung else FRONTMATTER_FELDER
    pflicht = RECHNUNG_PFLICHTFELDER if rechnung else PFLICHTFELDER

    _melde_unbekannte(kopf.keys(), felder, "frontmatter", kopf_roh, bericht)
    _pruefe_ausschluss(kopf, typ, kopf_roh, bericht)
    pruefe_dialekt(kopf, kopf_roh, bericht)
    if isinstance(kopf.get("infoblock"), dict):
        _melde_unbekannte(
            kopf["infoblock"].keys(), INFOBLOCK_FELDER, "infoblock", kopf_roh, bericht)

    if rechnung:
        pruefe_rechnungsfelder(kopf, kopf_roh, bericht)

    for feld in pflicht:
        if not kopf.get(feld):
            rat = f"`{feld}:` im Frontmatter ergänzen"
            if feld == "empfaenger" and not rechnung:
                # Die Stelle, an der jemand den anderen Typ findet: Wer ein
                # Papier ohne Empfänger setzen will, landet genau hier.
                rat += " — kein Anschriftfeld gewollt? Dann `typ: urkunde`"
            bericht.fehler(1, feld, "Pflichtfeld fehlt", rat)

    if kopf.get("datum") is not None:
        pruefe_datum(kopf["datum"], _feldzeile(kopf_roh, "datum"), bericht)

    pruefe_eingebettet(kopf, kopf_roh, bericht)

    empfaenger = kopf.get("empfaenger")
    if empfaenger:
        zeilen = [empfaenger] if isinstance(empfaenger, str) else list(empfaenger)
        ort = _feldzeile(kopf_roh, "empfaenger")
        if len(zeilen) > ANSCHRIFT_MAX_ZEILEN:
            bericht.fehler(
                ort, "empfaenger", f"{len(zeilen)} Zeilen",
                f"die Anschriftzone fasst {ANSCHRIFT_MAX_ZEILEN} Zeilen — Angaben zusammenfassen",
            )
        if any(not str(z).strip() for z in zeilen):
            bericht.fehler(ort, "empfaenger", "Leerzeile im Anschriftfeld",
                           "die Norm sieht im Anschriftfeld keine Leerzeilen vor")
        if len(zeilen) >= 2:
            letzte = str(zeilen[-1]).strip()
            vorletzte = str(zeilen[-2]).strip()
            if letzte.isupper() and len(letzte) > 3 and not vorletzte.isupper():
                bericht.warnung(
                    ort, "empfaenger",
                    f"„{letzte}“ sieht nach einer Auslandsanschrift aus",
                    "bei Auslandspost gehören Bestimmungsort und Land in Großbuchstaben",
                )

    vermerke = kopf.get("vermerke") or []
    if isinstance(vermerke, str):
        vermerke = [vermerke]
    if len(vermerke) > VERMERKE_MAX_ZEILEN:
        bericht.fehler(
            _feldzeile(kopf_roh, "vermerke"), "vermerke", f"{len(vermerke)} Zeilen",
            f"die Zusatz- und Vermerkzone fasst {VERMERKE_MAX_ZEILEN} Zeilen",
        )

    betreff = str(kopf.get("betreff") or "").strip()
    if betreff:
        ort = _feldzeile(kopf_roh, "betreff")
        if betreff.lower().startswith("betreff"):
            bericht.fehler(ort, "betreff.leitwort", "beginnt mit dem Leitwort „Betreff“",
                           "das Leitwort entfällt — der Betreff steht für sich")
        if betreff.endswith("."):
            bericht.fehler(ort, "betreff.schlusspunkt", "endet mit einem Punkt",
                           "der Betreff steht ohne Schlusspunkt")
        if len(betreff) > BETREFF_MAX_ZEICHEN:
            bericht.fehler(
                ort, "betreff", f"{len(betreff)} Zeichen",
                f"höchstens zwei Zeilen, das sind rund {BETREFF_MAX_ZEICHEN} Zeichen",
            )

    anrede = str(kopf.get("anrede") or "").strip()
    if anrede and not anrede.endswith(","):
        bericht.fehler(_feldzeile(kopf_roh, "anrede"), "anrede", "endet nicht mit Komma",
                       "das Werkzeug hält ein Komma am Ende der Anrede für richtig")

    gruss = str(kopf.get("gruss") or "").strip()
    if gruss.endswith(","):
        bericht.fehler(_feldzeile(kopf_roh, "gruss"), "gruss", "endet mit Komma",
                       "das Werkzeug hält die Grußformel ohne Komma für richtig")

    infoblock = kopf.get("infoblock") or {}
    if isinstance(infoblock, dict):
        ort = _feldzeile(kopf_roh, "infoblock")
        for schluessel, wert in infoblock.items():
            if wert is None:
                continue
            text = str(wert)
            if len(text) > INFOBLOCK_WERT_MAX:
                bericht.fehler(
                    ort, f"infoblock.{schluessel}", f"{len(text)} Zeichen",
                    f"höchstens {INFOBLOCK_WERT_MAX} — sonst reicht die Zeile über den rechten "
                    "Rand des Satzspiegels hinaus",
                )
            if schluessel == "email" and not EMAIL_MUSTER.match(text):
                bericht.fehler(ort, "infoblock.email", f"„{text}“ ist keine E-Mail-Adresse",
                               "Form: name@example.de")
            if schluessel in ("telefon", "fax") and not TELEFON_MUSTER.match(text):
                bericht.warnung(
                    ort, f"infoblock.{schluessel}",
                    f"„{text}“ {telefon_grund(text)}",
                    "Schreibweise der Norm: 0941 620-9800, international +49 941 620-9800",
                )


# ── Body ────────────────────────────────────────────────────────────────────

def pruefe_body(body: str, versatz: int, bericht: Bericht,
                dialekt: object = None, typ: str = "brief") -> None:
    """Der Brieftext, Zeile für Zeile — vor dem Rendern.

    Warum die Länge eines Auszugs hier gemessen wird und nicht am PDF
    (Issue #173): Eine Zeile über `AUSZUG_ZEICHEN` hat genau zwei Ausgänge,
    und nur der eine fiel bisher auf.

    * **Ohne Umbruchstelle** läuft sie nach rechts aus dem Satzspiegel.
      `verify` meldet das seit jeher.
    * **Mit einem Leerzeichen** bricht der Satz sie um — still. Gemessen am
      29.08.2026: eine 81 Zeichen lange Protokollzeile steht im PDF auf zwei
      Zeilen, die zweite beginnt mit `temperatur=`, und der Lauf meldet
      `42/42 Maße eingehalten`. Ein umbrochener Protokolleintrag ist ein
      anderer Eintrag; genau dagegen ist der wortgetreue Auszug gebaut.

    Typst lässt sich den Umbruch nicht abgewöhnen — acht Wege sind an #173
    gemessen, nur geschützte Leerzeichen wirken, und die ändern die Zeichen
    selbst. Bleibt, die Zeile zu melden, bevor sie gesetzt wird. Hier steht
    dafür die Zeilennummer der Quelldatei; im PDF steht sie nicht mehr.

    Gemeldet wird die Länge, nicht die Umbruchstelle. Wo Typst genau bricht,
    hängt an der Position des letzten Leerzeichens — das wäre eine zweite
    Behauptung, die altern kann, ohne dass es jemand merkt.
    """
    from falzmarke import markdown as markdown_modul
    from falzmarke import zeichen as zeichen_modul
    from falzmarke.geometrie import AUSZUG_ZEICHEN, AUSZUG_ZEICHEN_INLINE

    # Unsichtbare Zeichen (ADR 0052). Eigene Schleife vor der Zeilenschleife,
    # und gemeldet wird immer über `bericht.fehler`: Welche Stufe ein Befund
    # trägt, entscheidet die Regeldatei (`zeichen.geschuetzt` steht dort auf
    # `deckel: warnung`). Eine Stufe im Code wäre eine zweite Wahrheit.
    #
    # Gilt auch im wortgetreuen Auszug — dort am meisten: Ein Zero-Width-Zeichen
    # verändert den zitierten Wortlaut, und genau dagegen ist der Auszug gebaut.
    for befund in zeichen_modul.befunde(body, versatz):
        bericht.fehler(befund.zeile, befund.regel, befund.meldung, befund.hinweis)

    # Auszüge gibt es erst ab Dialekt 1.1. Ohne ihn sind Backticks
    # gewöhnlicher Text, und den darf der Satz umbrechen.
    auszuege = str(dialekt or markdown_modul.STANDARDFASSUNG) != "1.0"
    # Der Satzspiegel ist eine Grenze des Papiers (#109). Eine E-Mail hat
    # keinen: Der Textteil lässt Auszugszeilen ungefaltet stehen, der HTML-Teil
    # bricht sie nach dem Lesefenster um. Die Warnung spräche dort von einem
    # Rand, den es nicht gibt.
    auszuege = auszuege and typ != "email"

    #: Das Zaunzeichen des offenen Auszugs, sonst leer.
    zaun = ""

    for nummer, zeile in enumerate(body.splitlines(), start=1 + versatz):
        zaun_zeile = AUSZUG_ZAUN.match(zeile)

        if auszuege and zaun_zeile is None and zaun and len(zeile) > AUSZUG_ZEICHEN:
            bericht.warnung(
                nummer, "auszug",
                f"die Zeile im wortgetreuen Auszug hat {len(zeile)} Zeichen und passt "
                f"damit nicht in den Satzspiegel (bis {AUSZUG_ZEICHEN})",
                "kürzen oder als Anlage beilegen — ohne Leerzeichen läuft sie über den "
                "rechten Rand, mit Leerzeichen bricht der Satz sie um, und dann steht ein "
                "anderer Wortlaut auf dem Papier",
            )

        if auszuege and zaun_zeile is None and not zaun:
            for stelle in AUSZUG_INLINE.finditer(zeile):
                inhalt = stelle.group(1)
                if len(inhalt) <= AUSZUG_ZEICHEN_INLINE:
                    continue
                gekuerzt = inhalt if len(inhalt) <= 22 else inhalt[:22] + "…"
                bericht.warnung(
                    nummer, "auszug",
                    f"der wortgetreue Auszug „{gekuerzt}“ hat {len(inhalt)} Zeichen und "
                    f"passt damit in keine Zeile (bis {AUSZUG_ZEICHEN_INLINE})",
                    "kürzen oder abgesetzt schreiben — sonst bricht der Satz ihn um. Ein "
                    "kürzerer Auszug kann das ebenfalls, je nachdem, wo im Satz er "
                    "beginnt; das zeigt erst das gesetzte PDF",
                )

        if zaun_zeile is not None:
            marke = zaun_zeile.group(1)
            if not zaun:
                zaun = marke
            elif marke[0] == zaun[0] and len(marke) >= len(zaun):
                zaun = ""

        if zeile.endswith("  ") and zeile.strip():
            bericht.warnung(
                nummer, "umbruch", "zwei Leerzeichen am Zeilenende erzeugen einen Umbruch",
                "besser einen Backslash setzen — zwei Leerzeichen sieht man in keiner Vorschau",
            )
        if "\t" in zeile:
            bericht.warnung(nummer, "tabulator", "Tabulator im Text wird zu einem Leerzeichen",
                            "Tabulatoren entfernen")
        for treffer in URL_MUSTER.finditer(zeile):
            roh = treffer.group().rstrip(".,;:)")
            zerlegt = urlparse(roh)
            if not zerlegt.netloc or " " in roh:
                bericht.fehler(nummer, "url", f"„{roh}“ ist keine wohlgeformte Adresse",
                               "Schema und Hostname prüfen")


# Keine eigene Glyphenprüfung.
#
# Der Auftrag sah vor, jedes Zeichen gegen die cmap der Profilschrift zu halten.
# Gemessen am 25.08.2026 ist das überflüssig und wäre die schlechtere Lösung:
#
#   1. Mit `ignore_system_fonts` und PDF/A bricht Typst selbst ab und nennt das
#      Zeichen: `the text "🙂" could not be displayed with font "Libertinus Serif"`.
#   2. Ohne PDF/A entsteht Tofu — und weil das Zeichen dann im PDF-Text fehlt,
#      schlägt die Vollständigkeitsprüfung in `verify` an.
#
# Eine selbst gepflegte Zeichenliste könnte dagegen von der Wirklichkeit
# abweichen: Sie veraltet mit jeder Schriftversion und meldet dann Zeichen als
# fehlend, die es gibt — oder umgekehrt. Der Renderer weiß es genau.
#
# Der Preis ist Zeit: Der Befund kommt nach dem Render statt in Millisekunden.
