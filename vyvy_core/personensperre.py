"""Angaben zu einzelnen Personen außerhalb von Tabellen: spaltenlose Listen und Formularblöcke werden nicht gezeigt (8-GB-Fundstellen-Pfad).

Die Tabellen-Sperre (tabellensperre.py) sieht Spalten. Hier zählt der Wortlaut: ein Name mit einem Wert dahinter, ein sensibles Feld, ein Block aus „Feld: Wert“, eine Liste von Personen.
Ganze Sätze bleiben lesbar; das ist gewollt. Die Sperre ist eine Erkennung, kein Beweis: Eine einzelne Zeile mit unbekanntem Vornamen, ohne Geldbetrag und ohne sensibles Wort, bei der Name und Wert nur durch Doppelpunkt, Komma oder Leerzeichen getrennt sind, geht durch.
"""

from __future__ import annotations

import re

_VORNAMEN = frozenset(
    """aaron achim adam adelheid adrian agnes ahmed albert alberto aleksandar alex alexander alexandra alexandru alfred ali alice alina aline alois amelie amir ana anastasia andre andrea andreas andrej angela angelika anita anja anke anna annalena anne annette annika anton antonia antonio arne arno arthur astrid axel aylin ayse
barbara bastian beate beatrice beatrix beatriz ben benedikt benjamin bernadette bernd bernhard bettina bianca birgit birgitta björn bogdan boris brigitte britta bruno burak burkhard
carina carla carlo carmen carola carolin caroline carsten cathrin cedric celine cem charlotte chiara christa christel christian christiane christina christine christof christoph claudia claus clemens conny constanze cordula corinna cornelia cristina
dagmar damian daniel daniela dario david davide deborah delia denis deniz dennis detlef diana dieter dietmar dirk dominik dominika dominique doris dorothea dragan
eberhard eckhard eda edith eduard eileen ekaterina elena eleni elfriede elias elif elisa elisabeth elke ella ellen elmar elsa emil emilia emily emine emma emre enrico enzo erhard eric erich erik erika erna ernst erwin esra esther eugen eva evelyn
fabian fabio fabienne fatima fatma felix ferdinand filip finn fiona florian frank franz franziska frauke fred frederik freya friedrich fritz
gabi gabriel gabriele gaby georg gerald gerd gerda gerhard gerlinde gernot gertrud gisela gitta giulia giuseppe goran gottfried gregor greta grit gudrun guido gunnar gunter günter günther gustav
hakan halina hanna hannah hannelore hannes hans harald harry hartmut hasan hedwig heide heidi heike heiko heinrich heinz helen helena helga helmut hendrik henning henrik henry herbert hermann hildegard holger horst hubert hugo hülya
ibrahim ida ignaz igor ilka ilona ilse ina ines inga inge ingeborg ingo ingrid irene irina iris irmgard isabel isabella isabelle ivan ivana ivo
jacqueline jakob jan jana jane janin janina janine jannik jannis jasmin jean jelena jennifer jens jeremy jessica jim joachim joan jochen johann johanna johannes john jolanta jonas jonathan jorge josef josephine joshua juan judith julia julian juliane julius jürgen justin jutta
kai kamil kamila karin karina karl karla karlheinz karoline karsten katarina katarzyna katerina katharina kathrin katja katrin kaya kemal kerstin kevin kilian kim kira klara klaus konrad konstantin kornelia kristin kristina krystian krzysztof kurt
lana lara lars laura laurenz lea leah lee lena lenka lennart leo leon leonard leonie leopold levent lias lilian lilli lina linda lino lisa liselotte livia lorenz loretta lothar louis louisa luana luca lucas lucia lucy ludwig luis luisa luise lukas lutz lydia
madeleine magda magdalena maik maike maja malte manfred manuel manuela mara marc marcel marcin marco marcus mareike marek margarete margit margot margret maria mariam marian marianne marie marina mario marion marius mark markus marlene marlies marta martha martin martina marvin mary mateo mathias matteo matthias maurice max maximilian mehmet meike melanie melina melissa merve mia michael michaela michal michelle miguel mihai mike mila milan milena mira miriam mirjam mirko moritz muhammed murat mustafa
nadia nadine nadja natalia natalie natascha nathalie nele nermin nico nicole nicolas niels nikita niklas nikola nikolai nikolaus nils nina nino noah nora norbert
oksana olaf ole oliver olivia olga omar orhan oskar oswald otto
pablo pamela paola pascal patricia patrick patrizia paul paula paulina pavel pawel pedro peer peggy peter petra philip philipp pia pierre piotr
quirin
rafael rainer ralf ralph ramona raphael rebecca regina regine reinhard reinhold renate rene reto ricarda ricardo richard rita robert roberto robin roger roland rolf roman romy ronald ronny rosa rosemarie rosi roswitha rudi rudolf ruth ryan
sabine sabrina sandra sandro sara sarah sascha saskia sebastian selin selina semra sepp serkan sibel sibylle siegfried sieglinde sigrid silke silvia silvio simon simone sina sinan sofia sofie sonja sophia sophie stanislav stefan stefanie steffen stella stephan stephanie steven susan susanne sven svenja svetlana sylvia
tabea tamara tanja tanya tatiana tatjana teresa theo theodor theresa therese thomas thorsten tilo tim timm timo tina tino tobias tom toni torben torsten tristan
udo ueli ulf uli ulla ulrich ulrike urs ursula uta ute uwe
valentin valentina valeria vanessa vera verena veronika victor viktor viktoria vincent viola vittorio vladimir volker
walter waltraud wanda wendelin werner wiebke wilfried wilhelm willi winfried wojciech wolf wolfgang wolfram
xaver xenia
yannick yasemin yasmin yusuf yvonne
zehra zeynep zoe
abdullah ahmet aisha alessandro aleksandra amina amira andrzej arda baran bartosz berat beyza büşra carlos ceren damla dariusz derya dilara dragana ebru efe enes erdem esma feyza francesca furkan giovanni gizem grzegorz hamza hatice hüseyin ilayda ismail javier joanna kadir kerem khaled layla leyla łukasz maciej mahmoud małgorzata melek michał milica miran nenad ömer özge paweł salih samir serhat sevda şeyma snežana tarik tolga tomasz tuğba umut yunus zainab zbigniew zeliha zoran""".split()
)
# Wörter, mit denen eine Zeile beginnt, ohne dass ein Name folgt
_KEIN_ANFANG = frozenset("der die das den dem des ein eine einen einem einer eines kein keine mit ohne für von vom zu zum zur bei im am in an auf aus ab bis seit nach vor über unter um und oder sehr liebe lieber viele beste freundliche herzliche wir sie ich er es ihr ihre ihren unser unsere unsere dieser diese dieses alle jede jeder jedes bitte betreff datum ort neue neuer neues".split())
# Allgemeine Geschäftswörter: als Teil eines „Namens“ ist es keiner
_SACHWORT = re.compile(r"(?i)(?:miete|kosten|preis|betrag|summe|gesamt|netto|brutto|rechnung|angebot|position|artikel|pauschale|gebühr|zuschlag|rabatt|skonto|rate|stunde|satz|anfahrt|material|arbeit|lieferung|menge|stück|zahlung|konto|steuer|frist|termin|zeit|datum|nummer|platz|fläche|raum|verein|amt|verwaltung|firma|bank|versicherung|straße|strasse|gasse|allee|dienst|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember)$|^(?:GmbH|AG|KG|OHG|GbR|eG|Firma|Stadt|Gemeinde|Marktgemeinde|Landkreis|Kreis|Bezirk|Kanton|Magistrat)$")
_KLEIN = r"(?:[a-zß-öø-ÿ’'■\ufffd]|(?![A-Za-zß-öø-ÿ])[^\W\d_])"  # auch „ć“, „ž“ und Zeichen, die die Schrift der Datei nicht hergibt. Die beiden Zweige überschneiden sich nicht, sonst rechnet ein langes Wort exponentiell
_GROSS = rf"(?:[A-ZÀ-ÖØ-ÞĆČĐŁŚŠŻŽ]{_KLEIN}+(?:-[A-ZÀ-ÖØ-ÞĆČĐŁŚŠŻŽ]{_KLEIN}+)*|[A-ZÄÖÜ]{{3,}}(?![a-zäöü]))"
_ANREDE = r"(?:(?:Herrn?|Frau|Fr\.|Hr\.|Dr\.|Prof\.|Mag\.|Dipl\.-Ing\.)\s+)"
_NAME = rf"(?P<anrede>{_ANREDE}+)?(?P<name>{_GROSS},\s+{_GROSS}|(?:[A-ZÄÖÜ]\.\s*)?{_GROSS}(?:\s+(?:von|van|de|zu|der)(?=\s+[A-ZÄÖÜ]))?(?:\s+{_GROSS}){{0,2}})"
_ANFANG = re.compile(rf"^{_NAME}(?P<rest>.*)$")
_ENDE = re.compile(rf"(?P<vor>.*?)(?:\s[-–—=~]{1,3}\s|:\s*|\s*\|\s*|;\s*|,\s*){_NAME}\s*$")
_GELD = re.compile(r"(?:€|EUR|CHF|Fr\.)\s?\d|\d(?:[\d.' ]*\d)?(?:,\d{2}|\.\d{2}|,[-–])?\s?(?:€|EUR\b|CHF\b|Fr\.)|(?<![\d.,])\d{1,3}(?:[.' ]\d{3})*,\d{2}(?![\d.])")
_SENSIBEL = re.compile(r"(?i)(?:gehalt|\blohn|löhne|bezüge|monatsentgelt|pfändung|diagnos|befund|krank|attest|behinder|schwanger|therapie|konfession|religion|gewerkschaft|geburtsdat|geburtstag|steuer-?id|steueridentifikation|sozialversicher|versichertennummer|abmahnung|kündigungsgrund|vorstrafe|schulden|insolvenz)")
_IDENTITAET = re.compile(r"(?i)^(?:vor|nach|familien)?name|^(?:mitarbeiter|arbeitnehmer|patient|versicherte|mieter|schüler|bewohner|klient)(?:in|r)?\b|^personal(?:-|\s)?nummer|^geboren|^geburtsdat")
_VERB = re.compile(r"(?i)\b(?:ist|sind|war|waren|wird|werden|wurde|wurden|hat|haben|hatte|hatten|kann|können|muss|müssen|soll|sollen|darf|dürfen|möchte|möchten|bitte|bitten|erhält|erhalten|beträgt|betragen|kommt|kommen|gilt|gelten|findet|finden|liegt|liegen|zahlt|zahlen|steht|stehen|übernimmt|übernehmen|bekommt|bekommen|bleibt|bleiben|gibt|geben|folgt|folgen|teilen|senden|bringen|brauchen|benötigen|prüfen|melden)\b")
_FELD = re.compile(r"^(?P<feld>[A-ZÄÖÜ][^:]{0,40}?)\s*:\s*(?P<wert>\S.*)$")
_VORSATZ = re.compile(r"^(?:\s*(?:[-–—•·*▪►‣]|\d{1,3}[.)])\s+|(?:Kopfzeile|Fußzeile|Fußnote):\s*)+")
_TRENNT = re.compile(r"^\s*(?:(?P<strich>[-–—=~]*[–—][-–—=~]*|[-=~]+(?=\s))|(?P<doppel>:)|(?P<balken>\|)|(?P<strichpunkt>;)|(?P<komma>,))\s*")


def _satz(t: str) -> bool:
    return bool(_VERB.search(t)) or (t.rstrip().endswith((".", "!", "?")) and len(t.split()) >= 8)


def _art_des_namens(m: re.Match) -> str:
    """„stark“ (Anrede oder bekannter Vorname), „schwach“ (zwei großgeschriebene Wörter) oder leer."""
    name = m["name"]
    woerter = [w for w in re.split(r"[\s,]+", name) if w]
    if woerter[0].casefold() in _KEIN_ANFANG:
        return ""
    vorname = woerter[-1] if "," in name else woerter[0]  # „Weber, Anna“
    if m["anrede"] or (len(woerter) >= 2 and vorname.casefold() in _VORNAMEN):
        return "stark"
    if any(_SACHWORT.search(w) for w in woerter):
        return ""
    return "schwach" if len([w for w in woerter if len(w) > 2]) >= 2 else ""


def _eintrag(t: str) -> tuple[bool, str]:
    """(diese Zeile allein sperren, Trennzeichen, wenn sie wie ein Listeneintrag „Person – Wert“ aussieht)."""
    m = _ANFANG.match(t)
    if m and (art := _art_des_namens(m)):
        rest = m["rest"]
        trenner = _TRENNT.match(rest)
        wert = rest[trenner.end():].strip() if trenner else rest.strip()
        direkt = not trenner and bool(_GELD.match(wert)) and len(wert.split()) <= 4  # „Anna Weber 3.217,00 €“
        if wert and (trenner or direkt):
            heikel = bool(_GELD.search(wert) or _SENSIBEL.search(wert))
            zeichen = trenner.lastgroup if trenner else "leer"
            if heikel or (art == "stark" and zeichen in ("strich", "doppel", "balken", "strichpunkt")) or (art == "schwach" and zeichen in ("strich", "balken", "strichpunkt") and len(wert.split()) <= 3):
                return True, zeichen
            return False, zeichen if zeichen != "komma" else ""
    e = _ENDE.match(t)  # „3.217,00 € – Anna Weber“
    if e and _art_des_namens(e) and (_GELD.search(e["vor"]) or _SENSIBEL.search(e["vor"])):
        return True, ""
    return False, ""


def _nennt_person(t: str) -> bool:
    """Irgendwo in der Zeile: eine Anrede oder ein bekannter Vorname, dahinter ein großgeschriebenes Wort."""
    return any(m[1] or m[2].casefold() in _VORNAMEN for m in re.finditer(rf"(?=({_ANREDE})?\b({_GROSS})\s+{_GROSS})", t))


def zeilen(texte: list[str]) -> set[int]:
    """Nummern (ab 0) der Zeilen, die Angaben zu einzelnen Personen tragen und nicht gezeigt werden."""
    rein = [_VORSATZ.sub("", t).strip() for t in texte]
    saetze = [_satz(t) for t in rein]
    aus: set[int] = set()
    listen: list[str] = []  # je Zeile das Trennzeichen eines Listeneintrags, sonst leer
    for i, t in enumerate(rein):
        if saetze[i]:
            listen.append("")
            continue
        sperren, zeichen = _eintrag(t)
        feld = _FELD.match(t)
        # Ein sensibles Wort zählt als Name eines Feldes („Befund: …“) oder neben einer Person; „Physiotherapie“ in einer Anschrift nicht
        if sperren or (feld and _SENSIBEL.search(feld["feld"])) or (_SENSIBEL.search(t) and _nennt_person(t)):
            aus.add(i)
        listen.append(zeichen)

    def laeufe(gehoert) -> list[list[int]]:
        alle, lauf = [], []
        for i in range(len(rein)):
            if gehoert(i) and (not lauf or gehoert(i, lauf[-1])):
                lauf.append(i)
            else:
                alle.append(lauf)
                lauf = [i] if gehoert(i) else []
        return [x for x in [*alle, lauf] if len(x) >= 2]

    # Mehrere Personen untereinander: auch mit Werten, die kein Wort verrät (eine Diagnose, ein Vermerk)
    for lauf in laeufe(lambda i, davor=None: bool(listen[i]) and (davor is None or listen[davor] == listen[i])):
        aus.update(lauf)

    # Formularblock: „Feld: Wert“ untereinander, sobald ein Feld eine Person benennt oder eines schon gesperrt ist
    felder = [None if saetze[i] else _FELD.match(t) for i, t in enumerate(rein)]
    for lauf in laeufe(lambda i, davor=None: felder[i] is not None and len(felder[i]["feld"].split()) <= 4 and len(felder[i]["wert"].split()) <= 8):
        if any(_IDENTITAET.search(felder[i]["feld"]) or i in aus for i in lauf):
            aus.update(lauf)

    # Ein umbrochener Wert: der kurze Rest in der nächsten Zeile gehört dazu
    for i in sorted(aus):
        if i + 1 < len(rein) and not rein[i].endswith((".", "!", "?")) and not saetze[i + 1] and 0 < len(rein[i + 1].split()) <= 3 and rein[i + 1][:1].islower():
            aus.add(i + 1)
    return aus
