"""Die E-Mail-Fassung als Datei: `.eml` und die Begleitdateien (#63).

Zwei Zusagen tragen alles andere und werden deshalb gegen ihre Gegenprobe
geprüft: **Sie versendet nichts** — keine Message-ID, kein Weg nach außen — und
**zwei Läufe mit `SOURCE_DATE_EPOCH` ergeben dieselben Bytes**, sonst ist ein
Golden-Vergleich unmöglich und jede Änderung sieht aus wie eine Änderung.

`Date` steht seit #236 in jeder Datei und ist damit das einzig Veränderliche;
die Byte-Zusage gilt deshalb nur noch mit gesetzter Umgebungsvariablen.
"""

from __future__ import annotations

import email
import os
import re
from email import policy
from email.utils import formatdate, parsedate_to_datetime
from pathlib import Path

import pytest
import yaml

from falzmarke import eml, emit_html, markdown as md
from conftest import SKILL, REPO

PROFIL_DATEI = SKILL / "falzmarke" / "typst" / "profiles" / "example.yaml"
QUELLE = "wie besprochen erhalten Sie das Angebot.\n\n- Punkt eins\n- Punkt zwei\n"
KOPF = {
    "an": ["erika.muster@example.de", "Müller GmbH <post@example.de>"],
    "cc": "zweiter@example.de",
    "betreff": "Angebot Nr. 2026-0815 — Überprüfung",
    "anrede": "Sehr geehrte Frau Muster,",
    "unterzeichner": "Erika Muster",
}


@pytest.fixture
def profil() -> dict:
    return yaml.safe_load(PROFIL_DATEI.read_text(encoding="utf-8"))


@pytest.fixture
def bloecke():
    return md.lies(QUELLE)


def _baue(profil, bloecke, kopf=None, **kw):
    return eml.baue(kopf or KOPF, profil, QUELLE, bloecke, **kw)


def _geparst(nachricht):
    return email.message_from_bytes(nachricht.as_bytes(), policy=policy.default)


def _teile(nachricht) -> list[str]:
    return [t.get_content_type() for t in _geparst(nachricht).walk()
            if t.get_content_maintype() != "multipart"]


# ── Sie versendet nichts ────────────────────────────────────────────────────

def test_keine_message_id(profil, bloecke):
    """Eine `.eml` mit eigener Message-ID ist keine Vorlage mehr, sondern eine
    Mail, die es nie gab."""
    assert _baue(profil, bloecke)["Message-ID"] is None


# ── Blindkopie (#242) ───────────────────────────────────────────────────────

BCC = "Archiv <archiv@example.com>"


def test_bcc_steht_als_kopfzeile_in_der_datei(profil, bloecke):
    """Damit das Mailprogramm die Adresse übernehmen kann, ohne dass sie
    jemand abtippt — der Zweck des Feldes ist ja, dass man sie nicht vergisst."""
    nachricht = _baue(profil, bloecke, kopf={**KOPF, "bcc": [BCC]})
    assert nachricht["Bcc"] == BCC


def test_ohne_bcc_steht_keine_da(profil, bloecke):
    """Gegenprobe: Eine leere Kopfzeile wäre schlimmer als keine — sie sähe in
    der Rohansicht so aus, als sei eine Blindkopie gesetzt."""
    assert _baue(profil, bloecke)["Bcc"] is None


def test_die_vorschau_zeigt_die_blindkopie_nicht(profil, bloecke):
    """Die `.html` ist zum Ansehen und Herauskopieren da. Stünde dort eine
    Zeile „Blindkopie: …“, ginge sie beim Kopieren mit — und das Feld täte das
    Gegenteil dessen, wofür es da ist. `An` und `Kopie` stehen sehr wohl drin;
    ohne diesen Vergleich wüsste man nicht, ob der Kopf überhaupt etwas zeigt.
    """
    html = eml.begleit_html({**KOPF, "cc": "sichtbar@example.de", "bcc": [BCC]},
                            profil, bloecke)
    assert "sichtbar@example.de" in html, "der Vorschaukopf zeigt gar nichts"
    assert "archiv@example.com" not in html
    assert "Blindkopie" not in html


def test_date_auch_ohne_source_date_epoch(profil, bloecke, monkeypatch):
    """RFC 5322 führt `orig-date` als Pflichtfeld. Fehlte es, zeigte das
    Mailprogramm beim Weiterleiten „(null), (null)“ im Text an (#236)."""
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    gesetzt = _baue(profil, bloecke)["Date"]
    assert gesetzt is not None
    assert parsedate_to_datetime(str(gesetzt)) is not None


def test_source_date_epoch_hat_vorrang(profil, bloecke, monkeypatch):
    """Gegenprobe zum Test darüber: Ohne sie wüsste man nur, dass irgendein
    Datum dasteht — nicht, dass die Umgebung es bestimmen kann. Genau darauf
    stehen die Goldens."""
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1788134400")
    assert _baue(profil, bloecke)["Date"] == formatdate(1788134400.0, localtime=False)


# ── Zwei Läufe, dieselben Bytes ─────────────────────────────────────────────

def test_zwei_laeufe_sind_byteidentisch(profil, bloecke, monkeypatch):
    """Nur mit `SOURCE_DATE_EPOCH`. Seit #236 trägt jede Nachricht ein `Date`;
    ohne die Variable ist es der Erzeugungszeitpunkt, und zwei Läufe über eine
    Sekundengrenze ergäben verschiedene Bytes. Diesen Fall hier zu prüfen wäre
    ein Test, der meistens grün ist und gelegentlich rot — die teuerste Sorte.
    Die Zusage lautet deshalb genau so weit, wie sie trägt."""
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1788134400")
    assert _baue(profil, bloecke).as_bytes() == _baue(profil, bloecke).as_bytes()


def test_eine_andere_quelle_ergibt_andere_bytes(profil):
    """Gegenprobe: Wären die Trennstrings konstant statt aus der Quelle
    abgeleitet, wäre der Test darüber trivial grün."""
    a = eml.baue(KOPF, profil, QUELLE, md.lies(QUELLE)).as_bytes()
    b = eml.baue(KOPF, profil, QUELLE + "Ein Satz mehr.\n",
                 md.lies(QUELLE + "\nEin Satz mehr.\n")).as_bytes()
    assert a != b


def test_geschachtelte_teile_haben_verschiedene_trennstrings(profil, bloecke, tmp_path):
    """Trügen zwei Ebenen denselben, endete die äußere dort, wo die innere
    beginnt — und kein Parser fände den Anhang."""
    anlage = tmp_path / "angebot.pdf"
    anlage.write_bytes(b"%PDF-1.4 x")
    nachricht = _baue(profil, bloecke, kopf={**KOPF, "anlagen_dateien": ["angebot.pdf"]},
                      brief_pfad=tmp_path / "m.md")
    grenzen = [t.get_boundary() for t in nachricht.walk()
               if t.get_content_maintype() == "multipart"]
    assert len(grenzen) == len(set(grenzen)) == 2, grenzen


# ── Aufbau ──────────────────────────────────────────────────────────────────

def test_ohne_anhang_nur_alternative(profil, bloecke):
    assert _geparst(_baue(profil, bloecke)).get_content_type() == "multipart/alternative"
    assert _teile(_baue(profil, bloecke)) == ["text/plain", "text/html"]


def test_mit_anhang_kommt_mixed_darueber(profil, bloecke, tmp_path):
    (tmp_path / "angebot.pdf").write_bytes(b"%PDF-1.4 kein echtes PDF")
    nachricht = _baue(profil, bloecke, kopf={**KOPF, "anlagen_dateien": ["angebot.pdf"]},
                      brief_pfad=tmp_path / "m.md")
    geparst = _geparst(nachricht)
    assert geparst.get_content_type() == "multipart/mixed"
    anhang = [t for t in geparst.walk() if t.get_filename()][0]
    assert anhang.get_filename() == "angebot.pdf"
    assert anhang.get_content() == b"%PDF-1.4 kein echtes PDF"


def test_fehlende_anlage_bricht_ab(profil, bloecke, tmp_path):
    with pytest.raises(FileNotFoundError):
        _baue(profil, bloecke, kopf={**KOPF, "anlagen_dateien": ["fehlt.pdf"]},
              brief_pfad=tmp_path / "m.md")


def test_textteil_ist_flowed(profil, bloecke):
    teil = [t for t in _geparst(_baue(profil, bloecke)).walk()
            if t.get_content_type() == "text/plain"][0]
    assert teil.get_param("format") == "flowed"
    assert teil.get_param("delsp") == "yes"


@pytest.mark.parametrize("art", ["text/plain", "text/html"])
def test_text_nie_base64(profil, bloecke, art):
    """Eine Mail, deren Textteil als base64 ankommt, ist in jedem
    Rohansicht-Fenster unlesbar — und die Rohansicht ist das, was von einer
    `.eml` als Vorlage übrig bleibt."""
    teil = [t for t in _geparst(_baue(profil, bloecke)).walk()
            if t.get_content_type() == art][0]
    assert teil["Content-Transfer-Encoding"] == "quoted-printable"


def test_kopfzeilen_ueberstehen_den_parser(profil, bloecke):
    geparst = _geparst(_baue(profil, bloecke, kopf={**KOPF, "antwort_auf": "<k@example.de>"}))
    assert geparst["From"] == "Erika Muster <muster@example.de>"
    assert "post@example.de" in geparst["To"] and "erika.muster@example.de" in geparst["To"]
    assert geparst["Cc"] == "zweiter@example.de"
    assert geparst["Subject"] == KOPF["betreff"]
    assert geparst["In-Reply-To"] == "<k@example.de>"
    assert geparst["References"] == "<k@example.de>"


#: So lang wie eine Kennung von Outlook (86 Zeichen), ausgedacht.
LANGE_KENNUNG = "<" + "A" * 39 + "@" + "B" * 14 + ".eurprd00.prod.outlook.example>"


def _rohkopf(roh: bytes, name: bytes) -> list[bytes]:
    """Die Zeilen einer Kopfzeile, Fortsetzungen eingeschlossen, so wie sie in
    der Datei stehen."""
    zeilen = roh.split(b"\n\n", 1)[0].split(b"\n")
    for i, zeile in enumerate(zeilen):
        if zeile.lower().startswith(name.lower() + b":"):
            j = i + 1
            while j < len(zeilen) and zeilen[j][:1] in (b" ", b"\t"):
                j += 1
            return zeilen[i:j]
    raise AssertionError(f"{name!r} fehlt im Kopf")


@pytest.mark.parametrize("antwort_auf", [
    LANGE_KENNUNG,
    f"<k@example.de> {LANGE_KENNUNG} {LANGE_KENNUNG.replace('A', 'C')}",
])
def test_lange_kennung_steht_unkodiert_in_der_datei(profil, bloecke, antwort_auf):
    """Python 3.12 und 3.13 falten eine Kennung über 78 Zeichen als
    `=?utf-8?q?=3C…?=`. Kein Mailprogramm erkennt sie so wieder, die Antwort fällt
    aus ihrem Verlauf. Der Parser dekodiert das Kodierte zurück, ein Vergleich
    nach `_geparst` wäre darum auch beim Fehler grün. Geprüft werden die Rohbytes."""
    nachricht = _baue(profil, bloecke, kopf={**KOPF, "antwort_auf": antwort_auf})
    roh = nachricht.as_bytes()
    # In-Reply-To nennt nur die beantwortete Mail, References die Kette (Nachlese #602).
    for name, soll in ((b"In-Reply-To", antwort_auf.split()[-1]), (b"References", antwort_auf)):
        zeilen = _rohkopf(roh, name)
        assert not any(b"=?" in z for z in zeilen), zeilen
        # Gilt für Kennungen dieser Länge. Eine einzelne über rund 985 Zeichen
        # bleibt eine überlange Zeile, siehe `eml._Richtlinie` (Nachlese #602).
        assert all(len(z) <= 998 for z in zeilen)
        assert all(z[:1] == b" " for z in zeilen[1:])
        for kennung in soll.split():
            assert any(kennung.encode() in z for z in zeilen), (kennung, zeilen)
    geparst = _geparst(nachricht)
    assert " ".join(geparst["In-Reply-To"].split()) == antwort_auf.split()[-1]
    assert " ".join(geparst["References"].split()) == antwort_auf


@pytest.mark.parametrize("kette, eltern", [
    ("<a@example.de> <b@example.de> <c@example.de>", "<c@example.de>"),
    ("<a@example.de>\t<b@example.de>", "<b@example.de>"),
    ("<a@example.de><b@example.de>", "<b@example.de>"),
    ("<c@example.de>", "<c@example.de>"),
], ids=["drei", "tab", "ohne-leerraum", "eine"])
def test_in_reply_to_nennt_nur_die_beantwortete_mail(profil, bloecke, tmp_path, kette, eltern):
    """RFC 5322, Abschnitt 3.6.4: `In-Reply-To` nennt die Eltern, `References`
    die ganze Kette. Bis zur Nachlese von #602 stand die ganze Kette in beiden.
    Das Fähnchen (`faehnchen.setze`) liest `In-Reply-To` und setzte bei mehr
    als einer Kennung keines. `entwurfsfelder` reicht den Bezug dorthin weiter."""
    nachricht = _baue(profil, bloecke, kopf={**KOPF, "antwort_auf": kette})
    geparst = _geparst(nachricht)
    assert geparst["In-Reply-To"] == eltern, (
        f"In-Reply-To nennt nicht nur die beantwortete Mail: {geparst['In-Reply-To']!r}")
    # Die Kennungen, nicht die Wörter: `<a><b>` ist eine Liste aus zwei (RFC 5322)
    # und steht seit dem Review von #606 getrennt in `References`.
    assert geparst["References"].split() == re.findall(r"<[^<>\s]+>", kette)
    datei = tmp_path / "antwort.eml"
    datei.write_bytes(nachricht.as_bytes())
    assert eml.entwurfsfelder(datei)["antwort_auf"] == eltern


@pytest.mark.parametrize("kette", [
    "<k@example.de> " + LANGE_KENNUNG,
    "<märz@example.de>",
], ids=["geschuetztes-leerzeichen", "umlaut"])
def test_antwort_auf_ausserhalb_von_ascii_baut_keine_kodierte_kennung(profil, bloecke, kette):
    """Ein einziges Zeichen außerhalb von ASCII ließ die ganze Kopfzeile kodieren,
    gültige Kennungen eingeschlossen, ohne Meldung; unter 3.14.7 brach `as_bytes`
    mit UnicodeEncodeError ab. `dienst.email` lintet nicht, deshalb lehnt `baue`
    selbst ab, mit Stelle und Zeichen (Nachlese #602)."""
    fremd = next(z for z in kette if not z.isascii())
    with pytest.raises(ValueError, match=re.escape(f"U+{ord(fremd):04X}")):
        _baue(profil, bloecke, kopf={**KOPF, "antwort_auf": kette})


def test_eine_doppelte_kennung_zaehlt_an_ihrer_letzten_stelle(profil, bloecke):
    """Review von #606, Befund 1: `postfach.kennungen` behielt das erste Vorkommen.
    Aus `<a> <b> <a>`, einer Antwort auf `<a>`, wurde eine Antwort auf `<b>`,
    und das Fähnchen saß an der falschen Mail."""
    nachricht = _baue(profil, bloecke, kopf={
        **KOPF, "antwort_auf": "<a@example.de> <b@example.de> <a@example.de>"})
    geparst = _geparst(nachricht)
    assert geparst["In-Reply-To"] == "<a@example.de>", (
        f"In-Reply-To nennt nicht die zuletzt genannte Mail: {geparst['In-Reply-To']!r}")
    assert geparst["References"] == "<b@example.de> <a@example.de>"


@pytest.mark.parametrize("kette, references", [
    ("<a@example.de><b@example.de>", "<a@example.de> <b@example.de>"),
    ("<a@example.de> <b@example.de> <b@example.de>", "<a@example.de> <b@example.de>"),
    ("<a@example.de>   <b@example.de>", "<a@example.de> <b@example.de>"),
], ids=["ohne-leerraum", "doppelt", "mehr-leerraum"])
def test_references_steht_aus_den_kennungen_nicht_roh(profil, bloecke, kette, references):
    """Review von #606, Befund 5: `References` übernahm den Frontmatter-Wert roh,
    mit Doppelten und ohne Leerraum zwischen zwei Kennungen. Geprüft werden die
    Rohbytes; der Parser zöge `<a><b>` beim Lesen nicht auseinander."""
    roh = _baue(profil, bloecke, kopf={**KOPF, "antwort_auf": kette}).as_bytes()
    assert _rohkopf(roh, b"References") == [b"References: " + references.encode()], (
        f"References nicht aus den Kennungen geschrieben: {_rohkopf(roh, b'References')}")
    assert _rohkopf(roh, b"In-Reply-To") == [b"In-Reply-To: <b@example.de>"]


@pytest.mark.parametrize("kette", [
    "a@example.de b@example.de",
    "<a@example.de> b@example.de",
    "<a@example.de>>",
    "<>",
    "   ",
], ids=["ohne-klammern", "eine-ohne-klammern", "klammer-zu-viel", "leer-in-klammern",
        "nur-leerraum"])
def test_antwort_auf_ohne_spitze_klammern_baut_nicht(profil, bloecke, kette):
    """Review von #606, Befund 3: Ein Wert ohne spitze Klammern landete ganz in
    `In-Reply-To`. `lint` meldete ihn, `dienst.email` lintet aber nicht. `baue`
    lehnt jetzt mit demselben Satz ab wie `lint`."""
    with pytest.raises(ValueError, match="ist keine Message-ID"):
        _baue(profil, bloecke, kopf={**KOPF, "antwort_auf": kette})


@pytest.mark.parametrize("sprache", ["de", "en"])
def test_content_language_steht_im_umschlag(profil, bloecke, sprache):
    """`set_content` und `add_alternative` räumen jede `Content-*`-Kopfzeile
    aus dem Umschlag. Vorher gesetzt war sie am Ende spurlos weg — weder oben
    noch in einem der Teile."""
    nachricht = _baue(profil, bloecke, kopf={**KOPF, "sprache": sprache})
    assert _geparst(nachricht)["Content-Language"] == sprache


# ── Die Quelle reist nur auf Verlangen mit (ADR 0034, Punkt 3) ──────────────

def test_ohne_quellteil_als_vorgabe(profil, bloecke):
    assert "text/markdown" not in _teile(_baue(profil, bloecke))


def test_mit_quelle_haengt_die_quelle_an(profil, bloecke):
    nachricht = _baue(profil, bloecke, mit_quelle=True)
    assert _teile(nachricht) == ["text/plain", "text/markdown", "text/html"]
    teil = [t for t in _geparst(nachricht).walk()
            if t.get_content_type() == "text/markdown"][0]
    assert teil.get_param("variant") == "CommonMark"
    assert teil.get_content().strip() == QUELLE.strip()


# ── Signatur ────────────────────────────────────────────────────────────────

def test_signatur_beginnt_mit_der_trennzeile(profil, bloecke):
    text = eml.textteil(KOPF, profil, bloecke)
    assert f"\n{eml.SIGNATUR_TRENNER}\n" in text
    assert eml.SIGNATUR_TRENNER.endswith(" "), "der Trenner ist `-- ` mit Leerzeichen"


def test_die_trennzeile_uebersteht_quoted_printable(profil, bloecke):
    """Das Leerzeichen am Ende ist Teil der Trennzeile. Ohne Kodierung würde es
    unterwegs abgeschnitten und die Signatur wäre keine mehr."""
    roh = _baue(profil, bloecke).as_string()
    assert "--=20" in roh, roh[:400]


def test_signatur_ohne_doppelungen(profil):
    """Die Fußzeile eines Briefes trägt die Anschrift ein zweites Mal — auf
    Papier in einer anderen Spalte, in einer Signatur untereinander."""
    zeilen = eml.signatur_zeilen(profil, KOPF)
    schluessel = [" ".join(z.split()).casefold() for z in zeilen]
    assert len(schluessel) == len(set(schluessel)), zeilen


def test_ohne_pflichtangaben_kommt_die_anschrift_aus_dem_absender(profil):
    ohne = {**profil, "email": {k: v for k, v in profil["email"].items()
                                if k != "pflichtangaben"}}
    zeilen = eml.signatur_zeilen(ohne, KOPF)
    assert any("Musterweg 12" in z and "93055" in z for z in zeilen), zeilen


def test_die_reihenfolge_steht_fest(profil):
    zeilen = eml.signatur_zeilen(profil, KOPF)
    assert zeilen[0] == "Erika Muster"
    assert zeilen.index("Geschäftsführerin") < zeilen.index("muster@example.de")
    assert zeilen[-1].startswith("Diese E-Mail")


def test_ohne_absender_gibt_es_kein_from(profil, bloecke):
    ohne = {**profil, "email": {}}
    with pytest.raises(ValueError, match="email.absender"):
        eml.baue(KOPF, ohne, QUELLE, bloecke)


# ── Begleitdateien ──────────────────────────────────────────────────────────

def test_begleit_html_traegt_den_vorschaukopf(profil, bloecke):
    seite = eml.begleit_html(KOPF, profil, bloecke)
    assert "Betreff:" in seite and "An:" in seite


def test_der_vorschaukopf_steht_nicht_in_der_mail(profil, bloecke):
    """Dort stünden An und Betreff ein zweites Mal — unter denen, die der
    Mailclient ohnehin anzeigt."""
    assert "Betreff:" not in eml.htmlteil(KOPF, profil, bloecke)


def test_schreibe_legt_drei_dateien_an(profil, bloecke, tmp_path):
    nachricht = _baue(profil, bloecke)
    dateien = eml.schreibe(nachricht, tmp_path / "nachricht",
                           html=eml.begleit_html(KOPF, profil, bloecke),
                           text=eml.textteil(KOPF, profil, bloecke))
    assert sorted(p.suffix for p in dateien) == [".eml", ".html", ".txt"]
    assert all(p.stat().st_size > 0 for p in dateien)


def test_schreibe_hinterlaesst_keine_reste(profil, bloecke, tmp_path):
    nachricht = _baue(profil, bloecke)
    eml.schreibe(nachricht, tmp_path / "nachricht", html="<p>x</p>", text="x")
    assert [p.name for p in tmp_path.iterdir() if p.suffix == ".teil"] == []


def test_schreibe_ersetzt_eine_bestehende_fassung(profil, bloecke, tmp_path):
    ziel = tmp_path / "nachricht"
    ziel.with_suffix(".txt").write_text("alt", encoding="utf-8")
    eml.schreibe(_baue(profil, bloecke), ziel, html="<p>x</p>", text="neu")
    assert ziel.with_suffix(".txt").read_text(encoding="utf-8") == "neu"


# ── Die erweiterte Grenze (#104) ────────────────────────────────────────────

@pytest.mark.parametrize("html,erwartet", [
    # Zwei Bilder sind eines zu viel. Diese Grenze traegt seit #243, was vorher
    # die Quellenregel nebenbei mittrug: `data:` und fremde Adressen sind
    # zulaessig, seit `email.logo` sie annimmt — die Anzahl ist dann das
    # Einzige, was zwischen einer Signatur und einem Werbebrief steht.
    ('<img src="cid:x" alt="x" width="8" height="8">'
     '<img src="https://x.invalid/y.png" alt="y" width="8" height="8">',
     "2 Bilder"),
    ('<img src="https://x.invalid/p.gif" alt="" width="1" height="1">', "Zählpixel"),
    ('<img src="cid:x" alt="x">', "Breiten- oder Höhenangabe"),
    ('<form action="https://x.invalid"></form>', "Formular"),
    ('<td onclick="x()">a</td>', "Ereignis-Attribut"),
    ('<table><tr><td>a</td></tr></table>', "role=presentation"),
])
def test_was_eine_erzeugte_mail_nicht_enthalten_darf(html, erwartet):
    """Die Liste aus #104. Jeder Fall einzeln, sonst deckt ein Treffer den
    nächsten zu."""
    gefunden = " | ".join(emit_html.verstoesse(html))
    assert erwartet in gefunden, f"{erwartet!r} fehlt in: {gefunden!r}"


@pytest.mark.parametrize("html", [
    '<img src="cid:x" alt="x" width="120" height="40">',
    # Seit #243: Der Baukasten im Browser hat keinen MIME-Container, deshalb
    # nimmt `email.logo` auch eine Data-URI und eine Adresse. Was das beim
    # Empfaenger kostet, sagt `eml.logo_hinweis()` — es ist kein Verstoss.
    '<img src="data:image/png;base64,iVBOR" alt="x" width="10" height="10">',
    '<img src="https://example.invalid/logo.png" alt="x" height="40">',
    '<table role="presentation"><tr><td>a</td></tr></table>',
    '<table><tr><th>Kopf</th></tr><tr><td>a</td></tr></table>',
])
def test_und_was_sie_enthalten_darf(html):
    """Ohne die Gegenstücke wüsste man nur, dass die Prüfung meldet — nicht,
    ob sie trifft."""
    assert emit_html.verstoesse(html) == []


def test_eine_datentabelle_im_umschlag_wird_noch_gesehen():
    """Der Fall, an dem das erste Muster scheiterte: `<table>(.*?)</table>`
    fand beim Umschlag das Ende der INNEREN Tabelle und übersprang deren
    Anfang — eine Datentabelle ohne Kopf blieb dadurch unbemerkt."""
    html = ('<table role="presentation"><tr><td>'
            '<table><tr><td>ohne Kopf</td></tr></table>'
            "</td></tr></table>")
    assert emit_html.verstoesse(html), "die innere Tabelle wurde übersehen"


def test_der_umschlag_ist_linksbuendig_und_ohne_deckel():
    """Ein Geschäftsbrief beginnt links, und der Umschlag deckelt nichts mehr.

    Bis #264 stand hier `align="center"` bei 600 px: Die Nachricht saß mittig
    im Fenster, während die Signatur des Mailprogramms darunter am linken Rand
    begann, und Datentabellen wurden in den Deckel gequetscht. Beide Breiten
    sagen jetzt dasselbe — das Attribut für die Word-Engine, der Stil für alle
    anderen (#104).
    """
    seite = emit_html.dokument("<p>Text</p>")
    umschlag = re.search(r"<table role=\"presentation\"[^>]*>", seite)
    assert umschlag, "der Umschlag fehlt — der Test misst nichts"
    marke = umschlag.group(0)
    assert 'align="left"' in marke, f"nicht linksbündig: {marke}"
    assert 'align="center"' not in marke, "der zentrierte Satz steht wieder da"
    assert 'width="100%"' in marke, "das Attribut fehlt — die Word-Engine liest nur dieses"
    assert "max-width" not in marke, f"der Deckel ist zurück: {marke}"
    assert 'role="presentation"' in seite
    assert '<div style="max-width' not in seite, "der alte div-Umschlag steht noch da"


def test_nichts_deckelt_die_breite_weder_text_noch_tabelle():
    """Niemand begrenzt die Breite — und die Zellen brechen trotzdem nicht.

    Der Weg dieser Prüfung: Bis #264 deckelte der Umschlag alles und quetschte
    Datentabellen. Danach saß der Deckel am Fließtext. Mit #289 ist er ganz weg,
    weil die 640 px keine Quelle hatten. Was bleibt, ist die Bruchsperre in den
    Zellen — die hat einen Grund, der nichts mit Lesebreite zu tun hat.
    """
    seite = emit_html.dokument(
        emit_html.absatz("Ein Satz.")
        + emit_html.tabelle([["Datum", "Betrag"], ["16.05.2026", "892,50 EUR"]],
                            ["left", "right"])
    )
    absatz = re.search(r"<p [^>]*>", seite).group(0)
    assert "max-width" not in absatz, f"der Deckel ist zurück: {absatz}"

    liste = emit_html.liste(["Ein Punkt."])
    assert "max-width" not in liste, f"die Liste ist gedeckelt: {liste}"

    datentabelle = re.search(r'<table class="fm-t"[^>]*>', seite).group(0)
    assert "max-width" not in datentabelle, f"die Tabelle ist gedeckelt: {datentabelle}"

    zellen = re.findall(r'<t[hd] class="fm-t fm-r"[^>]*>', seite)
    ohne = [z for z in zellen if "word-break: normal" not in z]
    assert zellen, "keine Datenzellen gefunden — der Test misst nichts"
    assert not ohne, f"Zellen ohne Bruchsperre: {ohne}"

    rechts = [z for z in zellen if "text-align: right" in z]
    assert rechts, "keine rechtsbündige Zelle — der Test misst nichts"
    lose = [z for z in rechts if "white-space: nowrap" not in z]
    assert not lose, f"Zahl und Einheit dürfen auseinanderbrechen: {lose}"


# ── Was aus der fertigen Datei in einen Entwurf wandert (#263) ──────────────

def _mit_anlage(tmp_path, profil):
    """Eine Nachricht mit Kopie und einer Anlage, geschrieben wie im Betrieb."""
    anlage = tmp_path / "rechnung.pdf"
    anlage.write_bytes(b"%PDF-1.7\n" + b"x" * 100)
    quelle = "wie besprochen die Unterlagen.\n"
    kopf = {**KOPF, "cc": ["Buchhaltung <buch@example.com>"],
            "anlagen_dateien": [str(anlage)]}
    nachricht = eml.baue(kopf, profil, quelle, md.lies(quelle))
    ziel = tmp_path / "post.eml"
    ziel.write_bytes(nachricht.as_bytes(policy=nachricht.policy))
    return ziel


def test_entwurfsfelder_liest_die_geschriebene_datei(tmp_path, profil):
    felder = eml.entwurfsfelder(_mit_anlage(tmp_path, profil))
    assert felder["betreff"] == KOPF["betreff"]
    assert felder["an"] and all("@" in a for a in felder["an"])
    assert felder["kopie"] == ["buch@example.com"]
    # #305: Der Absender wandert mit, damit der Entwurf vom richtigen Konto kommt.
    assert felder["absender"] and "@" in felder["absender"] and "<" not in felder["absender"]
    assert felder["html"].startswith("<!DOCTYPE html>")
    assert [(n, len(b)) for n, b in felder["anhaenge"]] == [("rechnung.pdf", 109)]


def test_die_adressen_kommen_ohne_anzeigenamen(tmp_path, profil):
    """In den Entwurf geht die Adresse. Ein Anzeigename darf ein Komma tragen —
    in Anführungszeichen, wie RFC 5322 es verlangt. An einem Komma zu trennen
    zerlegte genau diese Adressen."""
    quelle = "kurz.\n"
    kopf = {**KOPF, "an": ['"Muster, Anna" <anna@example.com>']}
    nachricht = eml.baue(kopf, profil, quelle, md.lies(quelle))
    ziel = tmp_path / "komma.eml"
    ziel.write_bytes(nachricht.as_bytes(policy=nachricht.policy))
    assert eml.entwurfsfelder(ziel)["an"] == ["anna@example.com"]


LOGO_PROFIL = REPO / "examples" / "email" / "profiles" / "email-logo.yaml"


def test_entwurfsfelder_liefert_die_inline_bilder(tmp_path):
    """ADR 0049: Thunderbird bekommt nur den Rumpf. Das Logo, auf das er mit
    `cid:` zeigt, muss als Kennung, Typ und Bytes mitkommen — aus der
    geschriebenen Datei, nicht neu von Platte."""
    profil = yaml.safe_load(LOGO_PROFIL.read_text(encoding="utf-8"))
    quelle = "kurz.\n"
    nachricht = eml.baue(KOPF, profil, quelle, md.lies(quelle), profil_pfad=LOGO_PROFIL)
    ziel = tmp_path / "logo.eml"
    ziel.write_bytes(nachricht.as_bytes(policy=nachricht.policy))
    felder = eml.entwurfsfelder(ziel)
    ((kennung, mime, daten),) = felder["inline"]
    assert kennung == eml.LOGO_CID and mime == "image/png"
    assert daten == (LOGO_PROFIL.parent / "assets" / "mail-logo.png").read_bytes()
    assert f'src="cid:{eml.LOGO_CID}"' in felder["html"]
    assert felder["anhaenge"] == [], "das Logo ist kein Anhang"


def test_ohne_logo_gibt_es_keine_inline_teile(tmp_path, profil):
    """Gegenprobe: Die Anlage darf nicht als Inline-Teil durchgehen."""
    felder = eml.entwurfsfelder(_mit_anlage(tmp_path, profil))
    assert felder["inline"] == [] and len(felder["anhaenge"]) == 1


def test_entwurfsfelder_startet_nichts(tmp_path, profil):
    """Die Grenze aus ADR 0038, Punkt 5: Wer die Felder liest, hat noch kein
    fremdes Programm angefasst."""
    import sys as sys_modul
    vorher = "falzmarke.oeffnen" in sys_modul.modules
    eml.entwurfsfelder(_mit_anlage(tmp_path, profil))
    assert vorher == ("falzmarke.oeffnen" in sys_modul.modules)


# ── Ein ständiges Bcc aus dem Profil (#272) ────────────────────────────────

def test_ohne_profilfeld_aendert_sich_nichts(profil):
    """Die tragende Gegenprobe: Ein Profil ohne `email.bcc` erzeugt keine
    Blindkopie — sonst bekämen alle bestehenden Nachrichten still eine."""
    assert eml.blindkopien({}, profil) == []
    assert eml.blindkopien({"bcc": ["x@example.com"]}, profil) == ["x@example.com"]


def test_das_profil_setzt_eine_staendige_blindkopie():
    profil = {"email": {"bcc": "archiv@example.com"}}
    assert eml.blindkopien({}, profil) == ["archiv@example.com"]
    # Und sie tritt NEBEN die fachliche, nicht an ihre Stelle.
    assert eml.blindkopien({"bcc": ["kollege@example.com"]}, profil) == [
        "kollege@example.com", "archiv@example.com"]


def test_dieselbe_adresse_steht_nur_einmal():
    """Zweimal gesetzt stünde sie sichtbar doppelt im Kopf. Verglichen wird die
    Adresse, nicht die Schreibweise — die zuerst genannte bleibt."""
    profil = {"email": {"bcc": "archiv@example.com"}}
    assert eml.blindkopien({"bcc": ["Archiv <archiv@example.com>"]}, profil) == [
        "Archiv <archiv@example.com>"]


def test_die_blindkopie_aus_dem_profil_steht_in_der_datei(tmp_path, profil):
    """Vom Profilfeld bis in den Kopf der geschriebenen Nachricht."""
    quelle = "kurz.\n"
    mit_bcc = {**profil, "email": {**profil["email"], "bcc": "archiv@example.com"}}
    nachricht = eml.baue(KOPF, mit_bcc, quelle, md.lies(quelle))
    ziel = tmp_path / "post.eml"
    ziel.write_bytes(nachricht.as_bytes(policy=nachricht.policy))
    assert "archiv@example.com" in str(nachricht["Bcc"])
    # Und sie kommt auf dem Weg zum Entwurf mit (#272, Teil 2).
    assert eml.entwurfsfelder(ziel)["blindkopie"] == ["archiv@example.com"]


def test_ohne_profilfeld_traegt_die_datei_keine_blindkopie(tmp_path, profil):
    """Gegenprobe. Ohne sie belegte der Test darüber nur, dass irgendwo eine
    Adresse steht."""
    quelle = "kurz.\n"
    nachricht = eml.baue(KOPF, profil, quelle, md.lies(quelle))
    assert nachricht["Bcc"] is None


# ── Die Brücke ins Mailprogramm (#108) ───────────────────────────────────────
#
# Für die Programme, die keine `.eml` öffnen — Gmail und Outlook im Browser.

from urllib.parse import parse_qs, unquote, urlsplit  # noqa: E402


def _zerlegt(adresse: str) -> tuple[str, dict[str, str]]:
    teile = urlsplit(adresse)
    assert teile.scheme == "mailto"
    felder = {k: v[0] for k, v in parse_qs(teile.query, keep_blank_values=True).items()}
    return unquote(teile.path), felder


def test_der_link_traegt_an_kopie_betreff_und_text(profil, bloecke):
    an, felder = _zerlegt(eml.mailto_adresse(KOPF, profil, bloecke))
    assert an == "erika.muster@example.de,post@example.de", "Namen gehören nicht in die Adresse"
    assert felder["cc"] == "zweiter@example.de"
    assert felder["subject"] == KOPF["betreff"]
    assert felder["body"].startswith("Sehr geehrte Frau Muster,\r\n")
    assert "Punkt zwei" in felder["body"]


def test_zeilenumbrueche_als_crlf_wie_rfc_6068_es_verlangt(profil, bloecke):
    adresse = eml.mailto_adresse(KOPF, profil, bloecke)
    assert "%0D%0A" in adresse
    assert "%0A" not in adresse.replace("%0D%0A", ""), "ein nacktes LF im Text"


def test_der_link_traegt_weder_blindkopie_noch_signatur(profil, bloecke):
    """Die Blindkopie ginge beim Herauskopieren mit; die Signatur setzt das
    Mailprogramm selbst, sie käme sonst doppelt an."""
    adresse = eml.mailto_adresse({**KOPF, "bcc": [BCC]}, profil, bloecke)
    assert "archiv" not in adresse and "bcc" not in adresse.lower()
    _, felder = _zerlegt(adresse)
    absender = profil["email"]["absender"]
    assert absender not in felder["body"], "die Signatur steht im Text"
    assert "-- " not in felder["body"]


def test_die_vorschau_zeigt_den_link(profil, bloecke):
    seite = eml.begleit_html(KOPF, profil, bloecke)
    assert 'href="mailto:' in seite and "Im Mailprogramm öffnen" in seite
    assert "Im Mailprogramm öffnen" not in eml.htmlteil(KOPF, profil, bloecke), \
        "der Link gehört in die Vorschau, nicht in die Nachricht"


def test_zu_lang_heisst_kein_link_sondern_ein_hinweis(profil):
    """Über der Grenze kürzten Firefox unter Windows und das klassische Outlook
    still — ein halber Text im Entwurf wäre schlimmer als gar keiner."""
    lang = md.lies(" ".join(["Wortlaut"] * 400) + "\n")
    assert len(eml.mailto_adresse(KOPF, profil, lang)) > eml.MAILTO_GRENZE
    seite = eml.begleit_html(KOPF, profil, lang)
    assert 'href="mailto:' not in seite
    assert "Zu lang für einen Link" in seite


def test_die_vorschau_mit_link_bleibt_ohne_verstoss(profil, bloecke):
    seite = eml.begleit_html(KOPF, profil, bloecke)
    assert eml.emit_html.nicht_umschaltbar(seite) == []
