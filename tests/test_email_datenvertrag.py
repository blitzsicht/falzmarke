"""Der Datenvertrag der E-Mail-Fassung: `typ: email` (#62, ADR 0034).

Je Regel ein Fall, der sie auslöst, und einer, der sie nicht auslösen darf —
dasselbe Vorgehen wie in `test_lint.py`. Der zweite ist der wichtigere: Eine
Prüfung, die immer feuert, ist so wertlos wie eine, die nie feuert.
"""

from __future__ import annotations

import re

import pytest
import yaml

from falzmarke import cli as falzmarke
from falzmarke import lint as lint_modul
from conftest import REPO, SKILL

PROFILE = SKILL / "falzmarke" / "typst" / "profiles"

MAIL = """typ: email
profil: example
an: erika.muster@example.de
betreff: Angebot Nr. 2026-0815
anrede: Sehr geehrte Frau Muster,
"""

BRIEF = """profil: example
empfaenger: [Muster GmbH, Musterstraße 1, 12345 Musterstadt]
datum: 2026-08-25
betreff: Angebot Nr. 2026-0815
"""


def linte(tmp_path, kopf: str, body: str = "Text der Nachricht.\n"):
    pfad = tmp_path / "nachricht.md"
    pfad.write_text(f"---\n{kopf}---\n{body}", encoding="utf-8")
    return falzmarke.linte(pfad, profil_verzeichnis=PROFILE)


def regeln(bericht) -> set[str]:
    return {b.regel for b in bericht.befunde}


def warnungen(bericht) -> set[str]:
    return {b.regel for b in bericht.befunde if b.schwere == lint_modul.WARNUNG}


# ── Der gültige Fall ────────────────────────────────────────────────────────

def test_gueltige_mail_ist_sauber(tmp_path):
    """Ohne diesen Fall wüsste man nur, dass die Prüfungen feuern."""
    bericht = linte(tmp_path, MAIL)
    assert bericht.befunde == [], bericht.als_text("nachricht.md")


def test_der_brief_bleibt_unberuehrt(tmp_path):
    assert linte(tmp_path, BRIEF).befunde == []


# ── Die beiden Welten schließen sich aus ────────────────────────────────────

def test_empfaenger_in_einer_mail_verweist_auf_an(tmp_path):
    bericht = linte(tmp_path, MAIL + "empfaenger: [Muster GmbH]\n")
    assert "typ" in regeln(bericht)
    text = bericht.als_text("nachricht.md")
    assert "`an:`" in text, text


def test_an_in_einem_brief_verweist_auf_empfaenger(tmp_path):
    bericht = linte(tmp_path, BRIEF + "an: post@example.de\n")
    assert "typ" in regeln(bericht)
    assert "`empfaenger:`" in bericht.als_text("nachricht.md")


@pytest.mark.parametrize("feld", ["form: B", "vermerke: [Einschreiben]", "betreff_kurz: kurz",
                                  "signatur: keine", "anlagen: [Angebot]", "norm: din5008"])
def test_papierfelder_gibt_es_in_einer_mail_nicht(tmp_path, feld):
    """Sie beschreiben ein Blatt Papier. Eine Mail hat keins."""
    assert "typ" in regeln(linte(tmp_path, MAIL + feld + "\n"))


def test_unbekannter_typ_bricht_ab(tmp_path):
    bericht = linte(tmp_path, MAIL.replace("typ: email", "typ: fax"))
    assert "typ" in regeln(bericht)
    assert "brief, email" in bericht.als_text("nachricht.md")


# ── Adressen ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("wert", [
    "erika.muster@example.de",
    "Muster GmbH <post@example.de>",
    "[a@example.de, Zweiter <b@example.de>]",
])
def test_gueltige_adressen_gehen_durch(tmp_path, wert):
    assert linte(tmp_path, MAIL.replace("an: erika.muster@example.de", f"an: {wert}")).befunde == []


@pytest.mark.parametrize("wert", ['"Erika Muster"', '"erika@"', '"@example.de"',
                                  '"erika example de"'])
def test_ungueltige_adressen_fallen_auf(tmp_path, wert):
    bericht = linte(tmp_path, MAIL.replace("an: erika.muster@example.de", f"an: {wert}"))
    assert "an" in regeln(bericht), bericht.als_text("nachricht.md")


def test_an_ist_pflicht(tmp_path):
    bericht = linte(tmp_path, MAIL.replace("an: erika.muster@example.de\n", ""))
    assert "an" in regeln(bericht)


def test_cc_wird_genauso_geprueft(tmp_path):
    assert "cc" in regeln(linte(tmp_path, MAIL + "cc: kein-adresse\n"))
    assert linte(tmp_path, MAIL + "cc: [zweiter@example.de]\n").befunde == []


def test_bcc_wird_genauso_geprueft(tmp_path):
    """Der Blindverteiler ist eine Adressliste wie die anderen — eine kaputte
    Adresse darin fällt genauso auf (#242)."""
    assert "bcc" in regeln(linte(tmp_path, MAIL + "bcc: kein-adresse\n"))
    assert linte(tmp_path, MAIL + "bcc: [archiv@example.com]\n").befunde == []


def _korrektur(bericht, regel: str, wort: str) -> str:
    """Die Korrektur des Befundes zu `regel`, dessen Meldung `wort` nennt."""
    treffer = [b.korrektur for b in bericht.befunde
               if b.regel == regel and wort in b.meldung]
    assert treffer, bericht.als_text("nachricht.md")
    return treffer[0]


def test_bcc_im_brief_ist_ein_fehler(tmp_path):
    """Ein Blindverteiler steht auf keinem Briefbogen — wer eine Kopie bekommt,
    ohne im Verteiler zu stehen, ist auf Papier nicht vorgesehen. Anders als
    `cc` bekommt `bcc` deshalb keinen Ersatzvorschlag: Es gibt keinen."""
    bericht = linte(tmp_path, BRIEF + "bcc: [archiv@example.com]\n")
    assert "`bcc:` entfernen" in _korrektur(bericht, "typ", "bcc")


def test_und_cc_bekommt_sehr_wohl_einen(tmp_path):
    """Gegenprobe. Ohne sie wüsste man nur, dass für `bcc` kein Vorschlag
    kommt — nicht, dass das der Unterschied ist und nicht der Normalfall."""
    bericht = linte(tmp_path, BRIEF + "cc: [zweiter@example.de]\n")
    assert "verteiler" in _korrektur(bericht, "typ", "cc")


# ── Betreff und Datum ───────────────────────────────────────────────────────

def test_betreff_ueber_78_zeichen(tmp_path):
    lang = "A" * (lint_modul.EMAIL_BETREFF_MAX + 1)
    bericht = linte(tmp_path, MAIL.replace("betreff: Angebot Nr. 2026-0815", f"betreff: {lang}"))
    assert "email.betreff" in regeln(bericht)


def test_betreff_genau_auf_der_grenze_ist_erlaubt(tmp_path):
    """Die Grenze selbst muss durchgehen — sonst prüft der Test daneben.

    Kein *Fehler*; die Vorschauwarnung ab 60 Zeichen greift hier sehr wohl und
    soll es auch (#64, E6).
    """
    grad = "A" * lint_modul.EMAIL_BETREFF_MAX
    bericht = linte(tmp_path, MAIL.replace("betreff: Angebot Nr. 2026-0815",
                                           f"betreff: {grad}"))
    assert bericht.anzahl_fehler == 0, bericht.als_text("nachricht.md")
    assert warnungen(bericht) == {"email.betreff"}


def test_kurzer_betreff_loest_keine_vorschauwarnung_aus(tmp_path):
    """Gegenprobe: Ohne sie wüsste man nur, dass die Warnung feuert."""
    kurz = "A" * (lint_modul.EMAIL_BETREFF_VORSCHAU - 1)
    assert linte(tmp_path, MAIL.replace("betreff: Angebot Nr. 2026-0815",
                                        f"betreff: {kurz}")).befunde == []


def test_datum_in_einer_mail_ist_eine_warnung_kein_fehler(tmp_path):
    """Die Zeile kann aus einem Brief stammen, der zur Mail umgeschrieben
    wurde. Ein Fehler hielte den Lauf an, obwohl nichts kaputt ist."""
    bericht = linte(tmp_path, MAIL + "datum: 2026-08-25\n")
    assert "email.datum" in warnungen(bericht)
    assert bericht.anzahl_fehler == 0


@pytest.mark.parametrize("wert, sauber", [
    ("<kennung@example.de>", True),
    ("kennung@example.de", False),
    ("<kennung@example.de", False),
    ("<a@example.de> <b@example.de>", True),
    ("<a@example.de><b@example.de>", True),
    ("<a@example.de> b@example.de <c@example.de>", False),
    ("<a@example.de>>", False),
])
def test_antwort_auf_ist_eine_message_id(tmp_path, wert, sauber):
    """Bis zum Review von #606 reichten `<` vorn und `>` hinten: Eine Kennung
    ohne Klammern in der Mitte einer Kette ging durch. Zwei Kennungen ohne
    Leerraum dazwischen sind nach RFC 5322 eine gültige Liste."""
    bericht = linte(tmp_path, MAIL + f'antwort_auf: "{wert}"\n')
    assert ("antwort_auf" in regeln(bericht)) != sauber, (
        f"antwort_auf {wert!r}: erwartet {'sauber' if sauber else 'ein Fehler'}")


@pytest.mark.parametrize("wert, zeichen", [
    ("<k@example.de> <l@example.de>", "U+00A0 an Stelle 15"),
    ("<märz@example.de>", "U+00E4 an Stelle 3"),
    ("<k@example.de>\u00a0", "U+00A0 an Stelle 15"),
    ("\u00a0<k@example.de>", "U+00A0 an Stelle 1"),
    ("<k@example.de> <l@example.de>", None),
], ids=["geschuetztes-leerzeichen", "umlaut", "angehaengt", "vorangestellt", "kontrolle-ascii"])
def test_antwort_auf_ausserhalb_von_ascii_ist_ein_fehler(tmp_path, wert, zeichen):
    """Ein geschütztes Leerzeichen aus der Anzeige eines Mailprogramms ließ die
    ganze Kopfzeile kodieren, gültige Kennungen eingeschlossen, und die Antwort
    fiel aus ihrem Verlauf. `lint` ließ den Wert durch, weil er mit `<` beginnt
    und mit `>` endet (Nachlese #602). Die Kontrolle: eine Kette aus ASCII
    bleibt sauber.

    Steht das Zeichen am Rand, endete der Wert nicht mehr auf `>`, und die
    Meldung sprach von spitzen Klammern statt vom Zeichen (Review von #606,
    Befund 4). Die ASCII-Prüfung kommt jetzt zuerst."""
    bericht = linte(tmp_path, MAIL + f'antwort_auf: "{wert}"\n')
    befunde = [b for b in bericht.befunde if b.regel == "antwort_auf"]
    if zeichen is None:
        assert befunde == [], bericht.als_text("nachricht.md")
        return
    assert befunde, f"Nicht-ASCII in antwort_auf blieb still: {wert!r}"
    (befund,) = befunde
    assert befund.schwere == lint_modul.FEHLER
    assert f"das Zeichen {zeichen.split()[0]}" in befund.meldung
    assert f"an Stelle {zeichen.split()[-1]}" in befund.meldung
    assert "nur aus ASCII" in befund.meldung and "Verlauf" in befund.meldung
    assert "geschütztes Leerzeichen" in befund.korrektur


@pytest.mark.parametrize("wert, sauber", [
    ("ja", True), ("nein", True), ("Ja", True), ("true", True), ("yes", True), ("false", True),
    ('"yes"', False), ("1", False), ("0", False), ("vielleicht", False), ("", False),
], ids=lambda w: str(w) or "leer")
def test_erledigt_warnt_bei_jedem_wert_ausser_ja_und_nein(tmp_path, wert, sauber):
    """Die Warnung muss genau dort anschlagen, wo `faehnchen.ist_erledigt` den
    Wert anders liest, als er gemeint sein dürfte. `1` ist in YAML eine Zahl und
    `1 == True` — zählt für das Fähnchen aber nicht als Ja (Nachreview #553)."""
    bericht = linte(tmp_path, MAIL + 'antwort_auf: "<frage@example.de>"\n'
                    + f"erledigt: {wert}\n")
    assert ("erledigt" in regeln(bericht)) != sauber, (
        f"erledigt: {wert!r} — Warnung erwartet: {not sauber}")


def test_erledigt_ohne_antwort_auf_warnt(tmp_path):
    """Ohne `antwort_auf` gibt es keine Ursprungsmail und kein Fähnchen; `erledigt`
    bewirkt dann nichts (Code-Review #553: die Warnung war ungeprüft)."""
    bericht = linte(tmp_path, MAIL + "erledigt: ja\n")
    meldungen = [b.meldung for b in bericht.befunde if b.regel == "erledigt"]
    assert any("ohne `antwort_auf` bewirkt nichts" in m for m in meldungen), (
        f"`erledigt` ohne `antwort_auf` blieb still: {meldungen}")
    assert "erledigt" in warnungen(bericht) and bericht.anzahl_fehler == 0
    mit = linte(tmp_path, MAIL + 'antwort_auf: "<frage@example.de>"\nerledigt: ja\n')
    assert "erledigt" not in regeln(mit)                                    # Gegenprobe


# ── Das Profil ──────────────────────────────────────────────────────────────

def test_das_beispielprofil_traegt_den_abschnitt():
    profil = yaml.safe_load((PROFILE / "example.yaml").read_text(encoding="utf-8"))
    bericht = lint_modul.Bericht()
    lint_modul.pruefe_email_profil(profil, bericht)
    assert bericht.befunde == [], bericht.als_text("example.yaml")


@pytest.mark.parametrize("profil, regel", [
    ({}, "email.profil"),
    ({"email": {"tippfehlr": 1, "absender": "a@b.de", "pflichtangaben": "x"}}, "email.profil"),
    ({"email": {"pflichtangaben": "x"}}, "email.absender"),
    ({"email": {"absender": "kein-adresse", "pflichtangaben": "x"}}, "email.absender"),
    ({"email": {"absender": "a@b.de"}}, "email.pflichtangaben"),
])
def test_profilfehler_fallen_auf(profil, regel):
    bericht = lint_modul.Bericht()
    lint_modul.pruefe_email_profil(profil, bericht)
    assert regel in {b.regel for b in bericht.befunde}, [b.regel for b in bericht.befunde]


def test_pflichtangaben_sind_eine_erinnerung_kein_fehler():
    """falzmarke prüft keine Rechtsform (ADR 0005). Ein Fehler wäre eine
    Zusage, die es nicht einlösen kann."""
    bericht = lint_modul.Bericht()
    lint_modul.pruefe_email_profil({"email": {"absender": "a@b.de"}}, bericht)
    assert bericht.anzahl_fehler == 0
    assert "email.pflichtangaben" in {b.regel for b in bericht.befunde}


def test_ein_brief_braucht_keinen_email_abschnitt(tmp_path):
    """Die Profilprüfung darf nur bei `typ: email` greifen — sonst würde jeder
    Brief mit einem Profil ohne `email:` plötzlich meckern."""
    ohne = tmp_path / "ohne-email.yaml"
    profil = yaml.safe_load((PROFILE / "example.yaml").read_text(encoding="utf-8"))
    del profil["email"]
    ohne.write_text(yaml.safe_dump(profil, allow_unicode=True), encoding="utf-8")
    pfad = tmp_path / "brief.md"
    pfad.write_text(f"---\n{BRIEF.replace('profil: example', f'profil: {ohne}')}---\nText.\n",
                    encoding="utf-8")
    assert falzmarke.linte(pfad).befunde == []


# ── Code und Doku halten zusammen ───────────────────────────────────────────

def _dokumentierte_felder(block_nummer: int) -> set[str]:
    vertrag = (REPO / "skill" / "references" / "frontmatter.md").read_text(encoding="utf-8")
    block = vertrag.split("```yaml")[block_nummer].split("```", 1)[0]
    return set(re.findall(r"^\s*([a-z_]+):", block, flags=re.M))


def test_die_email_felder_stehen_in_der_doku():
    dokumentiert = _dokumentierte_felder(2)
    assert dokumentiert, "der Doku-Block wurde nicht gefunden — der Test misst nichts"
    fehlend = lint_modul.EMAIL_FRONTMATTER_FELDER - dokumentiert
    assert not fehlend, f"vom Linter erlaubt, aber nirgends dokumentiert: {sorted(fehlend)}"


def test_die_doku_erfindet_keine_email_felder():
    zuviel = _dokumentierte_felder(2) - lint_modul.EMAIL_FRONTMATTER_FELDER
    assert not zuviel, f"in der Doku, aber vom Linter abgewiesen: {sorted(zuviel)}"


def test_die_briefliste_ist_auch_rueckwaerts_gedeckt():
    """Der Abgleich in `test_lint.py` prüft nur Doku -> Code. Ein Feld, das der
    Linter neu erlaubt und das niemand dokumentiert, fiele dort nicht auf —
    genau die Alterung, gegen die dieser Abgleich gebaut wurde.
    """
    dokumentiert = _dokumentierte_felder(1)
    assert dokumentiert, "der Doku-Block wurde nicht gefunden — der Test misst nichts"
    fehlend = lint_modul.FRONTMATTER_FELDER - dokumentiert
    assert not fehlend, f"vom Linter erlaubt, aber nirgends dokumentiert: {sorted(fehlend)}"


def test_die_profilfelder_stehen_in_der_doku():
    dokumentiert = _dokumentierte_felder(3)
    assert dokumentiert, "der Doku-Block wurde nicht gefunden — der Test misst nichts"
    assert lint_modul.PROFIL_EMAIL_FELDER - dokumentiert == set()


def test_eine_mail_wird_nicht_als_brief_gesetzt(tmp_path):
    """Die Meldung muss die Ursache nennen, nicht die Folge.

    Vorher meldete der Renderer „Pflichtfelder fehlen: empfaenger, datum“ für
    ein Schreiben, das als E-Mail vollständig ist. Wer daraufhin `empfaenger:`
    ergänzt, bekommt den Ausschluss des Linters — zwei Fehler hintereinander,
    und keiner sagt, was los ist.
    """
    pfad = tmp_path / "nachricht.md"
    pfad.write_text(f"---\n{MAIL}---\nText.\n", encoding="utf-8")
    with pytest.raises(falzmarke.Eingabefehler) as fehler:
        falzmarke.rendere(pfad, tmp_path / "aus.pdf", profil_verzeichnis=PROFILE)
    text = str(fehler.value)
    assert "typ: email" in text
    assert "Pflichtfelder fehlen" not in text, text


def test_der_brief_wird_weiterhin_gesetzt(tmp_path):
    """Kontrollprobe: Der Abbruch darf nur E-Mails treffen."""
    pfad = tmp_path / "brief.md"
    pfad.write_text(f"---\n{BRIEF}---\nText.\n", encoding="utf-8")
    pdf, _ = falzmarke.rendere(pfad, tmp_path / "aus.pdf", profil_verzeichnis=PROFILE)
    assert pdf.exists() and pdf.stat().st_size > 0


# ── Anlagen werden genannt, nicht eingefügt ─────────────────────────────────

def _mit_anlage(tmp_path, text: str):
    (tmp_path / "angebot-2026-0815.pdf").write_bytes(b"%PDF-1.4 x")
    return linte(tmp_path, MAIL + "anlagen_dateien: [angebot-2026-0815.pdf]\n", text)


def test_nicht_genannte_anlage_wird_gemeldet(tmp_path):
    bericht = _mit_anlage(tmp_path, "Hier ist etwas anderes.\n")
    assert "email.anlage" in warnungen(bericht)


def test_genannte_anlage_wird_nicht_gemeldet(tmp_path):
    """Ohne diesen Fall wüsste man nur, dass die Warnung feuert."""
    assert _mit_anlage(tmp_path, "Das Angebot 2026-0815 liegt bei.\n").befunde == []


def test_die_anlage_wird_nicht_von_selbst_erwaehnt(tmp_path):
    """Ein Werkzeug, das ungefragt Sätze in einen Brieftext schreibt, schreibt
    irgendwann den falschen. Gemeldet wird, eingefügt nicht."""
    pfad = tmp_path / "nachricht.md"
    (tmp_path / "angebot-2026-0815.pdf").write_bytes(b"%PDF-1.4 x")
    quelle = f"---\n{MAIL}anlagen_dateien: [angebot-2026-0815.pdf]\n---\nNur dieser Satz.\n"
    pfad.write_text(quelle, encoding="utf-8")
    falzmarke.linte(pfad, profil_verzeichnis=PROFILE)
    assert pfad.read_text(encoding="utf-8") == quelle


def test_die_warnung_haelt_den_lauf_nicht_an(tmp_path):
    assert _mit_anlage(tmp_path, "Hier ist etwas anderes.\n").anzahl_fehler == 0


# ── Vollständigkeit: keine Regel ohne Auslöser ──────────────────────────────
#
# Die Fälle oben stehen einzeln und von Hand. Kommt eine Regel dazu, fällt hier
# auf, dass niemand einen Auslöser dafür geschrieben hat — dasselbe Muster wie
# `test_emitter_kennt_jeden_knoten` in test_emit_html.py. Die Regelmenge kommt
# aus der Regeldatei, nicht aus einer zweiten Liste: Zwei gepflegte Listen
# laufen auseinander, und die falsche fällt niemandem auf.

def _profil_ohne(feld: str, tmp_path) -> Path:
    """Das Beispielprofil, an einer Stelle beschnitten."""
    profil = yaml.safe_load((PROFILE / "example.yaml").read_text(encoding="utf-8"))
    if feld == "email":
        del profil["email"]
    else:
        del profil["email"][feld]
    ziel = tmp_path / "profile"
    ziel.mkdir(exist_ok=True)
    (ziel / "example.yaml").write_text(yaml.safe_dump(profil, allow_unicode=True),
                                       encoding="utf-8")
    return ziel


def _profil_mit(felder: dict, tmp_path) -> Path:
    """Das Beispielprofil, im Abschnitt `email:` um Felder ergänzt.

    Gegenstück zu `_profil_ohne`: Manche Regeln lösen erst aus, wenn etwas DA
    ist — ein Feld mit unbekanntem Wert etwa.
    """
    profil = yaml.safe_load((PROFILE / "example.yaml").read_text(encoding="utf-8"))
    profil.setdefault("email", {}).update(felder)
    ziel = tmp_path / "profile"
    ziel.mkdir(exist_ok=True)
    (ziel / "example.yaml").write_text(yaml.safe_dump(profil, allow_unicode=True),
                                       encoding="utf-8")
    return ziel


def _loese_aus(regel: str, tmp_path):
    """Ein Fall, der genau diese Regel melden muss."""
    if regel == "email.betreff":
        return linte(tmp_path, MAIL.replace("Angebot Nr. 2026-0815", "Angebot " + "sehr lang " * 9))
    if regel == "email.datum":
        return linte(tmp_path, MAIL + "datum: 2026-08-27\n")
    if regel == "infoblock.email":
        # Als **Brief**: Einen Informationsblock gibt es in einer Mail nicht,
        # der Datenvertrag weist ihn dort ab, bevor die Adresse geprüft würde.
        # Die Regel traegt trotzdem das Praefix `email`, weil sie eine
        # E-Mail-Adresse prueft — nicht, weil sie zur E-Mail-Fassung gehoert.
        return linte(tmp_path, BRIEF + "infoblock:\n  email: keine-adresse\n")
    if regel == "email.anlage":
        (tmp_path / "beleg-4711.pdf").write_bytes(b"%PDF-1.4 x")
        return linte(tmp_path, MAIL + "anlagen_dateien: [beleg-4711.pdf]\n",
                     "Kein Wort über den Anhang.\n")
    if regel == "typ":
        # Ein Briefeld in einer Mail: der Datenvertrag trennt die beiden.
        return linte(tmp_path, MAIL + "empfaenger: [Muster GmbH, Musterstraße 1]\n")
    if regel == "an":
        return linte(tmp_path, MAIL.replace("an: erika.muster@example.de",
                                            "an: keine-adresse"))
    if regel == "cc":
        return linte(tmp_path, MAIL + "cc: [auch-keine-adresse]\n")
    if regel == "bcc":
        return linte(tmp_path, MAIL + "bcc: [immer-noch-keine-adresse]\n")
    if regel == "email.adresse_international":
        # Nach RFC 6531 zulaessig, deshalb KEIN Fehler — die Regel liegt auf der
        # Ebene Praxis und warnt nur. Die Form muss stimmen, sonst schlaege
        # `an` zu und nicht diese Regel.
        return linte(tmp_path, MAIL.replace("an: erika.muster@example.de",
                                            "an: müller@münchen.de"))
    if regel == "email.anrede":
        # Ein Wert, den das Feld nicht kennt — eine Aussage über den
        # Datenvertrag, deshalb Fehler und nicht Warnung.
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\nText der Nachricht.\n", encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=_profil_mit(
            {"anrede": "hoeflich"}, tmp_path))
    if regel == "email.anrede_ton":
        # Profil siezt, Text duzt. Geändert wird nichts — nur gemeldet.
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\nHallo Erika, ich schicke dir das Angebot.\n",
                        encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=_profil_mit(
            {"anrede": "sie"}, tmp_path))
    if regel == "email.stil":
        # Ein Wert, den `email.stil.person:` nicht kennt — eine Aussage über den
        # Datenvertrag, deshalb Fehler und nicht Warnung (ADR 0053).
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\nText der Nachricht.\n", encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=_profil_mit(
            {"stil": {"person": "isch"}}, tmp_path))
    if regel == "email.ablage":
        # Leerraum am Rand: `ablage: " Archiv"` zeigt auf einen Ordner, den der
        # Server unter diesem Namen nicht hat. Eine Aussage über den
        # Datenvertrag, deshalb Fehler und nicht Warnung (#431).
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\nText der Nachricht.\n", encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=_profil_mit(
            {"ablage": " Archiv"}, tmp_path))
    if regel in ("email.stil_person", "email.stil_floskel"):
        # Je Regel ein eigener Fall: Stünden beide in einem Text, prüfte jeder
        # Durchgang beide, und ein Ausfall einer der zwei bliebe unsichtbar.
        stil, body = {
            "email.stil_person": ({"person": "ich"},
                                  "Wir schicken das Angebot bis Freitag.\n"),
            "email.stil_floskel": ({"floskeln": ["zeitnah"]},
                                   "Ich melde mich zeitnah mit dem Angebot.\n"),
        }[regel]
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\n{body}", encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=_profil_mit(
            {"stil": stil}, tmp_path))
    if regel == "email.logo_kontrast":
        # Ein Logo, das nur auf hellem Grund traegt: eine Flaeche in der Tinte
        # der Marke. Auf dunklem Grund sind das 1,01:1 — der Wert, mit dem
        # Issue #154 aufgemacht wurde. Gebaut statt gerendert, damit der
        # Ausloeser eine Aussage ueber die MESSUNG ist und nicht ueber ein Bild.
        from PIL import Image

        ziel = _profil_mit({}, tmp_path)
        (ziel / "assets").mkdir(exist_ok=True)
        Image.new("RGBA", (8, 8), (0x12, 0x1E, 0x2F, 255)).save(ziel / "assets" / "dunkel.png")
        profil = yaml.safe_load((ziel / "example.yaml").read_text(encoding="utf-8"))
        profil["email"]["logo"] = "assets/dunkel.png"
        (ziel / "example.yaml").write_text(yaml.safe_dump(profil, allow_unicode=True),
                                           encoding="utf-8")
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\nText der Nachricht.\n", encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=ziel)
    if regel in ("email.linkziel", "email.linktext", "email.linkschema"):
        # Je Regel ein eigener Link. `javascript:` bricht ab (Fehler), die
        # beiden anderen setzen den Brief und melden nur (Warnung) — deshalb
        # steht der Fehlerfall allein und die zwei Warnungen dürfen nicht
        # zusammen in einem Text stehen, sonst prüfte jeder Fall beide.
        text = {
            "email.linkziel": "Bitte [prüfen](javascript:alert(1)).\n",
            "email.linktext": "Die Bedingungen stehen [hier](https://example.de/agb).\n",
            "email.linkschema": "Mehr unter [Bedingungen](http://example.de/agb).\n",
        }[regel]
        return linte(tmp_path, MAIL, text)
    if regel == "brief":
        # `brief:` zeigt auf die Quelle, nicht auf das Ergebnis. Ein PDF im Feld
        # ist der Fall, den jemand wirklich schreibt — er hat das PDF gerade
        # gerendert und trägt seinen Namen ein (Issue #78).
        return linte(tmp_path, MAIL + "brief: kuendigung.pdf\n")
    if regel == "email.floskel":
        return linte(tmp_path, MAIL, "Ich hoffe, es geht Ihnen gut.\n\nAnbei das Angebot.\n")
    if regel == "email.versalien":
        return linte(tmp_path, MAIL, "Das ist WIRKLICH dringend.\n")
    if regel == "erledigt":
        # Ohne `antwort_auf` gibt es keine Ursprungsmail für das Fähnchen (#549).
        return linte(tmp_path, MAIL + "erledigt: ja\n")
    if regel == "antwort_auf":
        # Message-IDs stehen nach RFC 5322 in spitzen Klammern.
        return linte(tmp_path, MAIL + "antwort_auf: ohne-spitze-klammern@example.de\n")
    if regel in ("email.profil", "email.absender", "email.pflichtangaben"):
        feld = {"email.profil": "email", "email.absender": "absender",
                "email.pflichtangaben": "pflichtangaben"}[regel]
        pfad = tmp_path / "nachricht.md"
        pfad.write_text(f"---\n{MAIL}---\nText der Nachricht.\n", encoding="utf-8")
        return falzmarke.linte(pfad, profil_verzeichnis=_profil_ohne(feld, tmp_path))
    if regel == "email.tabelle_spalten":
        # Fünf Spalten — genau an der Grenze aus #104.
        return linte(tmp_path, MAIL,
                     "anbei die Übersicht:\n\n"
                     "| Pos | Artikel | Menge | Preis | Summe |\n"
                     "|---|---|---|---|---|\n"
                     "| 1 | Stuhl | 2 | 40,00 | 80,00 |\n")
    if regel == "email.anlage_groesse":
        # 20 MB Datei, 26,7 MB Nachricht: unter der Gmail-Grenze und trotzdem
        # darüber. Genau der Fall, den die Dateigrößenmessung übersah (#183).
        (tmp_path / "probe.bin").write_bytes(b"\0" * (20 * 1_048_576))
        return linte(tmp_path, MAIL + "anlagen_dateien: [probe.bin]\n",
                     "anbei die Datei probe.bin.\n")
    # Leitwort und Schlusspunkt im Betreff (#296). Ihre Regelnamen legt der
    # Katalog fest, nicht dieser Test — gefunden wird der Auslöser deshalb über
    # den Titel des Eintrags, der seinen Gegenstand nennen muss.
    from falzmarke import regeln as regelsatz
    eintrag = regelsatz.fuer_lint(regel)
    titel = eintrag["titel"].lower() if eintrag else ""
    if "leitwort" in titel:
        return linte(tmp_path, MAIL.replace("betreff: Angebot Nr. 2026-0815",
                                            'betreff: "Betreff: Angebot Nr. 2026-0815"'))
    if "punkt" in titel:
        return linte(tmp_path, MAIL.replace("betreff: Angebot Nr. 2026-0815",
                                            "betreff: Angebot Nr. 2026-0815."))
    raise AssertionError(f"kein Auslöser für {regel} — bitte einen ergänzen")


def _regeln_der_regeldatei() -> set[str]:
    """Die Regeln der E-Mail-Fassung — gefragt wird die Herkunftsdatei.

    Bis v0.8.1 lief der Filter über das ID-Präfix `werkzeug.email`. Das war
    ein Behelf und hat sich an zwei Stellen gerächt: `werkzeug.email_im_infoblock`
    fiel hinein, obwohl es eine **Brief**regel ist (eine E-Mail-Adresse im
    Informationsblock), und `typ`, `an`, `cc` und `antwort_auf` fielen heraus,
    obwohl sie zum Datenvertrag der Mail gehören. Seit ADR 0035 stehen die
    E-Mail-Regeln in einer eigenen Datei, und die ist die genauere Auskunft.
    """
    from falzmarke import regeln as regelsatz
    return {r["lint"] for r in regelsatz.alle()
            if r.get("lint") and r.get("_datei") == "email.yaml"}


def test_die_regelmenge_ist_nicht_leer():
    """Sonst wäre die Parametrisierung unten still leer und damit grün."""
    assert len(_regeln_der_regeldatei()) >= 7, sorted(_regeln_der_regeldatei())


@pytest.mark.parametrize("regel", sorted(_regeln_der_regeldatei()))
def test_zu_jeder_email_regel_gibt_es_einen_ausloeser(regel, tmp_path):
    bericht = _loese_aus(regel, tmp_path)
    assert regel in regeln(bericht), \
        f"{regel} wurde nicht gemeldet, gemeldet wurde: {sorted(regeln(bericht))}"


def test_der_gueltige_fall_loest_keine_einzige_davon_aus(tmp_path):
    """Die Gegenrichtung. Ohne sie könnte jeder Auslöser oben auch ein Linter
    sein, der bei jeder Datei alles meldet."""
    bericht = linte(tmp_path, MAIL)
    assert regeln(bericht) & _regeln_der_regeldatei() == set(), bericht.als_text("nachricht.md")
